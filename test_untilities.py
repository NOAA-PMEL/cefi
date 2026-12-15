import numpy as np
import pandas as pd
import s3fs
import xarray as xr
from earthmover_utilities import get_catalog_df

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
) -> pd.DataFrame:
    df = get_catalog_df(client, org, catalog_path)
    fs = s3fs.S3FileSystem(anon=True)
    results = []

    # Process one (repository, dataset_root) group at a time
    for (repo_name, dataset_root), group_df in df.groupby(["repository", "dataset_root"]):
        sample_rows = group_df.sample(n=min(sample_vars, len(group_df)), random_state=42)

        try:
            session = client.get_repo(f"{org}/{repo_name}").readonly_session(branch="main")
            em_ds = xr.open_zarr(session.store, group=dataset_root or None)
        except Exception as e:
            results.append({"repository": repo_name, "dataset_root": dataset_root, "status": f"REPO_ERROR: {e}"})
            continue

        for _, row in sample_rows.iterrows():
            var = row["short_name"]
            prefix = get_s3_prefix(row)

            try:
                # Find matching NetCDF file(s) on S3 (handles both single monthly and sharded daily files)
                glob_string1 = f"{prefix}/{var}.*.nc"
                glob_string2 = f"{prefix}/**/{var}.*.nc"
                print(f'Glob strings {glob_string1} and {glob_string2}')
                s3_files = sorted(fs.glob(glob_string1) or fs.glob(glob_string2))
                if not s3_files:
                    results.append({
                        "repository": repo_name,
                        "dataset_root": dataset_root,
                        "variable": var,
                        "status": "NO_S3_FILE",
                        "s3_prefix": prefix,
                    })
                    continue

                with fs.open(s3_files[0], "rb") as f, xr.open_dataset(f, engine="h5netcdf") as s3_ds:
                    s3_da = s3_ds[var]
                    em_da = em_ds[var]

                    # Compare the first timestamp from the S3 file against the same timestamp in Earthmover
                    if "time" in s3_da.dims and s3_da.sizes["time"] > 0:
                        t0 = s3_da.time.isel(time=0)
                        s3_val = s3_da.sel(time=t0).values
                        em_val = em_da.sel(time=t0).values
                    else:
                        s3_val = s3_da.values
                        em_val = em_da.values

                    matched = np.allclose(em_val, s3_val, equal_nan=True)
                    results.append({
                        "repository": repo_name,
                        "dataset_root": dataset_root,
                        "variable": var,
                        "status": "MATCH" if matched else "MISMATCH",
                        "s3_file": s3_files[0],
                    })

            except Exception as e:
                results.append({
                    "repository": repo_name,
                    "dataset_root": dataset_root,
                    "variable": var,
                    "status": f"ERROR: {e}",
                    "s3_prefix": prefix,
                })

    return pd.DataFrame(results)