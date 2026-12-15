import zarr
import xarray as xr
import os
import pandas as pd

# Variable category lookup
category_dict = {}
if os.path.exists("cefi_vars.csv"):
    category_df = pd.read_csv("cefi_vars.csv")
    category_dict = dict(zip(category_df['cefi_variable'], category_df['Category']))

def get_catalog_df(client, CATALOG_ORG, catalog_path):
    # Load or build catalog
    
    if os.path.exists(catalog_path):
        df = pd.read_csv(catalog_path)
    else:
        catalog = build_earthmover_catalog(client, CATALOG_ORG)
        df = pd.DataFrame(catalog)
        df.to_csv(catalog_path, index=False)
    return df

# ==========================================
# 1. CATALOG HARVESTER ROUTINE
# ==========================================
def resolve_grid_type(group_path: str, ds_attrs: dict, parent_attrs: dict = None) -> str:
    """
    Normalizes grid_type to the top-level grid family ('native', 'regrid')
    so that main, u_grid, and v_grid sub-groups fold into a single column.
    """
    parent_attrs = parent_attrs or {}
    
    # 1. Check child or parent dataset attributes
    raw_attr = ds_attrs.get("cefi_grid_type") or parent_attrs.get("cefi_grid_type")

    if raw_attr:
        clean_attr = str(raw_attr).strip().lower()
        if clean_attr.startswith("raw"):
            return "native"
        if clean_attr.startswith("regrid"):
            return "regrid"
        return clean_attr.split('/')[0]

    # 2. Derive from folder path (e.g. 'raw/main', 'raw/u_grid' -> 'raw')
    clean_path = group_path.strip("/").lower()
    if clean_path:
        top_folder = clean_path.split('/')[0]
        if "regrid" in top_folder:
            return "regrid"
        if "raw" in top_folder:
            return "raw"
        return top_folder

    return "raw"

def build_earthmover_catalog(client, org: str):
    catalog_entries = []
    print(f"🔍 Fetching repositories for organization: {org}...")
    repos = client.list_repos(org)
    
    for repo in repos:
            
        print(f"\n📦 Processing Repository: {repo.name}")
        try:
            repo_obj = client.get_repo(f"{org}/{repo.name}")
            session = repo_obj.readonly_session(branch="main")
            root_group = zarr.open_group(session.store, mode="r")
            root_attrs = dict(root_group.attrs)
            
            # Discover all unique groups containing arrays
            groups_with_arrays = set()
            for path, member in root_group.members(max_depth=None):
                if isinstance(member, zarr.Array):
                    parent_group = os.path.dirname(path)
                    groups_with_arrays.add(parent_group)

            print(f"   📂 Discovered dataset group(s): {sorted(groups_with_arrays)}")

            for group_path in sorted(groups_with_arrays):
                group_arg = group_path if group_path else None
                if group_arg is None or 'static' in group_arg:
                    continue
                try:
                    ds = xr.open_zarr(session.store, group=group_arg)
                    
                    # Cascade attributes: group attrs > parent group attrs > root attrs
                    parent_path = os.path.dirname(group_path)
                    parent_attrs = dict(root_group[parent_path].attrs) if parent_path and parent_path in root_group else {}
                    merged_attrs = {**root_attrs, **parent_attrs, **dict(ds.attrs)}

                    grid_type = resolve_grid_type(group_path, ds.attrs, parent_attrs)

                    if 'time' in ds.coords and ds.sizes.get('time', 0) > 0:
                        t0 = str(ds.time.values[0])[:10]
                        tN = str(ds.time.values[-1])[:10]
                        date_range = f"{t0} to {tN}"
                    else:
                        date_range = merged_attrs.get("cefi_date_range", "unknown")

                    for var_name in ds.data_vars:
                        da = ds[var_name]
                        long_name = da.attrs.get('long_name', var_name)
                        units = da.attrs.get('units', "n/a")
                        cefi_region = merged_attrs.get("cefi_region", "empty")
                        if cefi_region.startswith('nwa'):
                            cefi_region = 'nwa12'
                        elif cefi_region.startswith('nep'):
                            cefi_region = 'nep10k'
                        elif cefi_region.startswith('pci'):
                            cefi_region = 'hic6k'
                        catalog_entries.append({
                            "long_name": long_name.strip() if isinstance(long_name, str) else long_name,
                            "short_name": var_name.strip() if isinstance(var_name, str) else var_name,
                            "units": units,
                            "repository": repo.name,
                            "dataset_root": group_path,  # Keeps 'raw/main' or 'raw/u_grid' for tiling
                            "category": category_dict.get(var_name, "unknown"),
                            "region": cefi_region,
                            "sub_domain": merged_attrs.get("cefi_subdomain", "unknown"),
                            "experiment_type": merged_attrs.get("cefi_experiment_type", "unknown"),
                            "experiment_name": merged_attrs.get("cefi_experiment_name", "unknown"), 
                            "release": merged_attrs.get("cefi_release", "unknown"),
                            "output_frequency": merged_attrs.get("cefi_output_frequency", "unknown"),
                            "grid_type": grid_type,      # Consolidated to 'raw'
                            "date_range": date_range,
                            "coordinates": str({name: coord.shape for name, coord in da.coords.items()})
                        })

                        print(f"      🔹 Cataloged: '{long_name}' ({var_name}) -> [{grid_type}] from '{group_path}'")

                except Exception as grp_err:
                    print(f"      ❌ Error opening group '{group_path}': {grp_err}")
                    
        except Exception as repo_err:
            print(f"  ❌ Failed to read repository structure: {repo_err}")

    return catalog_entries