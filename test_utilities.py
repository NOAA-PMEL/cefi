import numpy as np
import pandas as pd
import s3fs
import xarray as xr
import os
from earthmover_utilities import get_catalog_df
import re
from urllib.parse import urlparse

# Maps catalog region names to S3 folder names
REGION_TO_S3 = {
    "nep10k": "northeast_pacific",
    "nwa12": "northwest_atlantic",
    "hic6k": "pacific_islands",
}

# Optional manual overrides when a repo doesn't follow standard S3 folder naming
REPO_PREFIX_OVERRIDES = {
    # "repo_name": "noaa-oar-cefi-regional-mom6-pds/northeast_pacific/full_domain/hindcast/monthly/regrid/r20260701",
}

def get_s3_uri_from_icechunk(session, dataset_root: str, var: str) -> str | None:
    try:
        all_refs = session.all_virtual_chunk_locations()
        # Require the S3 path to match 'regrid' vs 'raw' (and sub-grid if present)
        is_regrid = "regrid" in dataset_root.lower()
        for loc in all_refs:
            filename = loc.rsplit("/", 1)[-1]
            if not (filename.startswith(f"{var}.") and filename.endswith(".nc")):
                continue
            if is_regrid and "/regrid/" not in loc:
                continue
            if not is_regrid and "/regrid/" in loc:
                continue
            return loc.replace("s3://", "")
    except Exception:
        pass
    return None


def get_s3_prefix(row: pd.Series, bucket: str = "noaa-oar-cefi-regional-mom6-pds") -> str:
    if row["repository"] in REPO_PREFIX_OVERRIDES:
        return REPO_PREFIX_OVERRIDES[row["repository"]].strip("/")

    region = REGION_TO_S3.get(row["region"], row["region"])
    grid = "regrid" if "regrid" in str(row["grid_type"]) else "raw"
    sub_domain = "full_domain" if row['sub_domain'] == "full" else row["sub_domain"]

    return (
        f"{bucket}/{region}/{sub_domain}/"
        f"{row['experiment_type']}/{row['output_frequency']}/{grid}/{row['release']}"
    )


def verify_earthmover_data(
    client,
    org: str,
    catalog_path: str = "cefi_earthmover_catalog.csv",
    sample_vars: int = 2,
    repos_to_check: list[str] | None = None,
    grid_freq: list[str] | None = None
) -> pd.DataFrame:
    df = get_catalog_df(client, org, catalog_path)
    fs = s3fs.S3FileSystem(anon=True)
    results = []

    # Process one (repository, dataset_root) group at a time
    for (repo_name, dataset_root), group_df in df.groupby(["repository", "dataset_root"]):
        both = f'{repo_name}_{dataset_root}'
        if ( (repos_to_check is None) or (both in repos_to_check) or (repo_name in repos_to_check)):
            print(f'Testing a sample for {repo_name} and {dataset_root} with these variables:')
            sample_rows = group_df.sample(n=min(sample_vars, len(group_df)), random_state=42)
            for index, row in sample_rows.iterrows():
                print(f"\tRow {index}: {row['short_name']}")

            try:
                session = client.get_repo(f"{org}/{repo_name}").readonly_session(branch="main")
                em_ds = xr.open_zarr(session.store, group=dataset_root or None)
            except Exception as e:
                print(f'Recording an exception: {e}')
                results.append({"repository": repo_name, "dataset_root": dataset_root, "status": f"REPO_ERROR: {e}"})
                continue


            for _, row in sample_rows.iterrows():
                var = row["short_name"]
                prefix = get_s3_prefix(row)

                try:
                    # 1. Try getting the exact S3 file directly from Icechunk virtual chunk refs
                    direct_key = get_s3_uri_from_icechunk(session, dataset_root, var)

                    if direct_key:
                        s3_files = [direct_key]
                    else:
                        # 2. Fallback to S3 globbing (check both raw and native grid folders)
                        alt_prefix = prefix.replace("/raw/", "/native/") if "/raw/" in prefix else prefix
                        s3_files = sorted(
                            fs.glob(f"{prefix}/{var}.*.nc")
                            or fs.glob(f"{prefix}/**/{var}.*.nc")
                            or fs.glob(f"{alt_prefix}/{var}.*.nc")
                            or fs.glob(f"{alt_prefix}/**/{var}.*.nc")
                        )

                    if not s3_files:
                        # Log the parent folder listing if it exists so you can immediately see the real S3 structure
                        region_root = "/".join(prefix.split("/")[:2])
                        available_dirs = fs.ls(region_root) if fs.exists(region_root) else []
                        results.append({
                            "repository": repo_name,
                            "dataset_root": dataset_root,
                            "variable": var,
                            "status": "NO_S3_FILE",
                            "s3_prefix": prefix,
                            "s3_region_contents": available_dirs,
                        })
                        continue


                    with fs.open(s3_files[0], "rb") as f, xr.open_dataset(f, engine="h5netcdf") as s3_ds:
                        s3_da = s3_ds[var]
                        em_da = em_ds[var]

                        # Spatial dims to keep intact (everything else gets sliced to index 0)
                        spatial_dims = {"xh", "yh", "xq", "yq", "lat", "lon", "x", "y"}

                        # Slice all non-spatial dims on the S3 file to index 0
                        s3_isel = {d: 0 for d in s3_da.dims if d not in spatial_dims}

                        s3_sample = s3_da.isel(s3_isel)

                        # For Earthmover, match by coordinate value if the dim name exists in both,
                        # otherwise slice index 0 on every non-spatial dim in em_da
                        em_sel = {}
                        em_isel = {}
                        for d in em_da.dims:
                            if d in spatial_dims:
                                continue
                            if d in s3_da.coords and d in em_da.coords:
                                em_sel[d] = s3_da[d].isel({d: 0})
                            else:
                                em_isel[d] = 0

                        em_sample = em_da.sel(em_sel).isel(em_isel)

                        
                        s3_val = np.squeeze(s3_sample.values)
                        em_val = np.squeeze(em_sample.values)
                        if s3_val.shape != em_val.shape:
                            results.append({
                                "repository": repo_name,
                                "dataset_root": dataset_root,
                                "variable": var,
                                "status": f"SHAPE_MISMATCH: em={em_val.shape} vs s3={s3_val.shape}",
                                "s3_file": s3_files[0],
                            })
                            continue

                        matched = np.allclose(em_val, s3_val, equal_nan=True)
                        results.append({
                            "repository": repo_name,
                            "dataset_root": dataset_root,
                            "variable": var,
                            "status": "MATCH" if matched else "MISMATCH",
                            "s3_file": s3_files[0],
                        })

                except Exception as e:
                    print(f'Recording an exception: {e}')
                    results.append({
                        "repository": repo_name,
                        "dataset_root": dataset_root,
                        "variable": var,
                        "status": f"ERROR: {e}",
                        "s3_prefix": prefix,
                    })

    return pd.DataFrame(results)
