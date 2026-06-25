import dash_ag_grid as dag
import dash_design_kit as ddk
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, Input, Output, State, ctx, dcc, html, no_update
from arraylake import Client
import numpy as np
import xarray as xr
import cf_xarray
import zarr
import os
import re
import json
import os

app = Dash(__name__,)
server = app.server

ARRAYLAKE_API_KEY = os.getenv("ARRAYLAKE_TOKEN")
client = Client(token=ARRAYLAKE_API_KEY)
client.login()
org = 'NOAA-PMEL'

# category_df = pd.read_csv("cefi_vars.csv")

# category_dict = dict(zip(category_df['cefi_variable'], category_df['Category']))

display_block = {'display': 'block'}
display_none = {'display': 'none'}

# ==========================================
# 1. TIME CHUNK DETECTION LOGIC
# ==========================================

def is_time_chunk(folder_name: str) -> bool:
    """
    Returns True if the folder name matches known Earth/Climate science 
    time-chunking conventions (years, months, seasons, ranges).
    """
    if re.match(r'^i?\d{4,6}$', folder_name):
        return True
    if re.match(r'^i?\d{4}[_.-]?[A-Za-z]{3,4}$', folder_name):
        return True
    if re.match(r'^i?\d{4}[_-]\d{4}$', folder_name):
        return True
    if folder_name.upper() in ['DJF', 'MAM', 'JJA', 'SON', 'ANN']:
        return True
    return False


# ==========================================
# 2. MAIN CATALOG HARVESTER ROUTINE
# ==========================================

def build_earthmover_catalog(client, org: str):
    catalog_entries = []

    print(f"🔍 Fetching repositories for organization: {org}...")
    repos = client.list_repos(org)
    
    for repo in repos:
        if 'cefi' not in repo.name:
            continue
            
        print(f"\n📦 Processing Repository: {repo.name}")
        repo_obj = client.get_repo(f"{org}/{repo.name}")
        
        try:
            session = repo_obj.readonly_session(branch="main")
            root_group = zarr.open_group(session.store, mode="r")
            all_members = list(root_group.members(max_depth=None))
            
            # Map dataset roots to their found chunks (or None if unified)
            # Structure: { "regrid": {"i196501", "i196601"}, "raw": {None} }
            dataset_registry = {}
            
            for path, obj in all_members:
                if isinstance(obj, zarr.Array):
                    parts = path.split('/')
                    
                    dataset_root = None
                    time_chunk = None
                    
                    # 1. Look for an explicit time-chunk folder boundary
                    for i, part in enumerate(parts):
                        if is_time_chunk(part):
                            dataset_root = "/".join(parts[:i])
                            time_chunk = part
                            break
                    
                    # 2. 🚀 FALLBACK: If no time folder is found, the parent directory 
                    # of the array is the true dataset root (Unified Dataset structure)
                    if dataset_root is None:
                        dataset_root = os.path.dirname(path)
                        time_chunk = None  # Signifies a continuous/unified dataset
                    
                    if dataset_root not in dataset_registry:
                        dataset_registry[dataset_root] = set()
                    
                    dataset_registry[dataset_root].add(time_chunk)
            
            print(f"  🔗 Discovered {len(dataset_registry)} unique dataset configuration root(s).")
            
            # Process each unique logical dataset root configuration
            for dataset_root, chunks in dataset_registry.items():
                
                # Check if this root contains actual directory chunks or is unified
                has_time_folders = any(c is not None for c in chunks)
                
                if has_time_folders:
                    actual_chunks = sorted([c for c in chunks if c is not None])
                    time_range = f"{actual_chunks[0]} to {actual_chunks[-1]}"
                    rep_chunk = actual_chunks[0]
                    # Target the chunk directory to let Xarray find the variables
                    sample_path = f"{dataset_root}/{rep_chunk}" if dataset_root else rep_chunk
                    total_chunks = len(actual_chunks)
                else:
                    actual_chunks = []
                    time_range = "Unified / Continuous Dataset"
                    # Target the root directory directly since arrays live right inside it
                    sample_path = dataset_root
                    total_chunks = 1
                
                print(f"    📂 Dataset Config Root: {dataset_root if dataset_root else '[Root]'}")
                print(f"       🕒 Time Info: {time_range} ({total_chunks} chunk folder(s))")
                
                try:
                    # Open the correct Zarr group level via Xarray
                    ds = xr.open_zarr(session.store, group=sample_path if sample_path else None)
                    
                    for var_name in ds.data_vars:
                        long_name = ds[var_name].attrs.get('long_name', var_name)
                        units = ds[var_name].attrs.get('units', "n/a")
                        

                        # Parse directory keys to build search facets for your UI
                        path_facets = dataset_root.split('/') if dataset_root else []
                        # grid_type = path_facets[0] if len(path_facets) > 0 else "unknown"
                        # model_type = path_facets[1] if len(path_facets) > 1 else "unknown"
                        # level = path_facets[2] if len(path_facets) > 2 else "unknown"
                        if has_time_folders:
                            date_range =  f"{actual_chunks[0]}-{actual_chunks[-1]}"
                        else:
                            date_range = ds.attrs.get("cefi_date_range", "unknown")

                        coord_shapes = {name: coord.shape for name, coord in ds[var_name].coords.items()}
                        
                        entry = {
                            "long_name": long_name,
                            "short_name": var_name,
                            "units": units,
                            "repository": repo.name,
                            "dataset_root": dataset_root,
                            "category": category_dict.get(var_name, "unknown"),
                            "region: ": ds.attrs.get("cefi_region", "unknown"),
                            "sub_domain": ds.attrs.get("cefi_subdomain", "unknown"),
                            "experiment_type": ds.attrs.get("cefi_experiment_type", "unknown"),
                            "experiment_name": ds.attrs.get("cefi_experiment_name", "unknown"), 
                            "release": ds.attrs.get("cefi_release", "unknown"),
                            "output_frequency": ds.attrs.get("cefi_output_frequency", "unknown"),
                            # "ori_category": ds.attrs.get("cefi_ori_category", "unknown"), Not valid for aggregated data sets, Kelly's category should be right
                            "grid_type": ds.attrs.get("cefi_grid_type", "unknown"),
                            "date_range": date_range,
                            "coordinates": str(coord_shapes)
                        }
                        catalog_entries.append(entry)
                        print(f"        🔹 Variable Cataloged: '{long_name}' ({var_name})")
                        
                except Exception as xr_err:
                    print(f"        ❌ Error parsing metadata via Xarray at '{sample_path}': {xr_err}")
                    
        except Exception as repo_err:
            print(f"  ❌ Failed to read repository structure: {repo_err}")

    return catalog_entries

# catalog = build_earthmover_catalog(client, org)

# df = pd.DataFrame(catalog)
# df['long_name'] = df['long_name'].str.strip()
# df['short_name'] = df['short_name'].str.strip()

# df.to_csv("cefi_earthmover_catalog.csv", index=False)

df = pd.read_csv("cefi_earthmover_catalog.csv")


blank_map = go.Figure(go.Scattermap())
blank_map.update_layout(
        legend_title='GFS',
        legend_orientation="v",
        legend_x=1.,
        height=1250,
        margin={"r": 0, "t": 0, "l": 0, "b": 0},
        map_style="white-bg",
        map_uirevision="x999",
        map_zoom=2,
        map_center={"lat": 0, "lon": 0},
        map_layers=[
            {
                "below": 'traces',
                "sourcetype": "raster",
                "sourceattribution": "&nbsp;GEBCO &amp; NCEI&nbsp;",
                "source": [
                    'https://tiles.arcgis.com/tiles/C8EMgrsFcRFL6LrL/arcgis/rest/services/GEBCO_basemap_NCEI/MapServer/tile/{z}/{y}/{x}'
                ]
            }
        ],
    )

months = [
    {'label': 'Jan', 'value': '01'},
    {'label': 'Feb', 'value': '02'},
    {'label': 'Mar', 'value': '03'},
    {'label': 'Apr', 'value': '04'},
    {'label': 'May', 'value': '05'},
    {'label': 'Jun', 'value': '06'},
    {'label': 'Jul', 'value': '07'},
    {'label': 'Aug', 'value': '08'},
    {'label': 'Sep', 'value': '09'},
    {'label': 'Oct', 'value': '10'},
    {'label': 'Nov', 'value': '11'},
    {'label': 'Dec', 'value': '12'},
]

repos = df['repository'].unique().tolist()
repo_options = []
for repo in repos:
    repo_options.append({'label': repo, 'value': repo})


# 1. Define explicit layout boundaries
core_rows = ['long_name', 'short_name', 'units'] 
core_cols = ['region', 'experiment_type', 'output_frequency', 'grid_type']
core_all = core_rows + core_cols

# 2. Dynamically audit columns
varying_cols = [col for col in df.columns if df[col].nunique() > 1]
constants = [col for col in df.columns if df[col].nunique() == 1]
hidden_dimensions = [col for col in varying_cols if col not in core_all]

# Global list to capture background metadata variations for reporting
metadata_alerts = []

# 3. Groupby and Log variations quietly
def process_group(group):
    # If there are hidden dimensions, check them for variations
    if hidden_dimensions:
        sub_df = group[hidden_dimensions].drop_duplicates()
        if len(sub_df) > 1:
            # FIX: zip core_all with group.name tuple instead of reading group columns
            group_identifiers = dict(zip(core_all, group.name))
            variations = {}
            
            for col in hidden_dimensions:
                unique_vals = group[col].dropna().unique()
                if len(unique_vals) > 1:
                    variations[col] = list(unique_vals)
            
            metadata_alerts.append({
                'location': group_identifiers,
                'variations': variations
            })
            
    return 'Y' # Always return a clean 'Y' for the table cell

# Run the aggregation
aggregated_series = df.groupby(core_all).apply(process_group, include_groups=False)
aggregated_df = aggregated_series.reset_index(name='exists')

# 4. Pivot to build the clean matrix
pivoted_df = aggregated_df.pivot(
    index=core_rows,
    columns=core_cols,
    values='exists'
)

# 5. Build the complete expected grid architecture
full_column_index = pd.MultiIndex.from_product(
    [df[col].unique() for col in core_cols],
    names=['Region', 'Model', 'Time step', 'Grid']
)

# Reindex and fill empty spaces with 'N'
final_table = pivoted_df.reindex(columns=full_column_index).fillna('N')

# Clean up columns where everything is 'N'
final_table = final_table.loc[:, (final_table != 'N').any(axis=0)]

# --- 6. PRINT THE SEPARATE REPORTS ---

print("="*60)
print("FINAL AVAILABILITY TABLE (CLEAN)")
print("="*60)
print(final_table)
print("\n")

print("="*60)
print("HIDDEN METADATA VARIATION REPORT")
print("="*60)
if not metadata_alerts:
    print("Success: All underlying data is perfectly uniform!")
else:
    print(f"Found {len(metadata_alerts)} grid intersections with internal metadata variations:\n")
    for idx, alert in enumerate(metadata_alerts, 1):
        loc = alert['location']
        print(f"[{idx}] For {loc['short_name']} in {loc['region']} ({loc['experiment_type']} | {loc['output_frequency']} | {loc['grid_type']}):")
        for col, values in alert['variations'].items():
            print(f"    -> Column '{col}' contains multiple values: {values}")
        print("-" * 50)


def build_column_defs(columns, style_dict=None):
    style_dict = style_dict or {}

    def recurse(tuple_list, level=0, current_style=None):
        if not tuple_list:
            return []
        
        # Leaf level reached
        if level == len(tuple_list[0]) - 1:
            leaf_defs = []
            for t in tuple_list:
                node = {
                    "headerName": t[level], 
                    "field": "::".join(map(str, t)),
                    "cellClassRules": {
                        "rag-green": {"function": "params.value && params.value.startsWith('[Y]')"},
                        "rag-red": {"function": "params.value === 'N'"},
                    },
                    "cellRenderer": "markdown",
                    "linkTarget": "_blank",
                }
                if current_style:
                    node["headerClass"] = current_style
                leaf_defs.append(node)
            return leaf_defs
        
        groups = {}
        for t in tuple_list:
            groups.setdefault(t[level], []).append(t)
        
        result = []
        for header_name, sub_tuples in groups.items():
            display_name = "" if "Unnamed:" in str(header_name) else header_name
            node_style = style_dict.get(header_name) if level == 0 else current_style
            
            group_node = {
                "headerName": display_name,
                "children": recurse(sub_tuples, level + 1, current_style=node_style),
            }
            if node_style:
                group_node["headerClass"] = node_style
                
            result.append(group_node)
            
        return result

    return recurse(list(columns))


header_style_classes = {
    "nep": "nep-header-style",
    "nwa": "nwa-header-style"
}

# 1. GENERATE DATA COLUMNS (HIERARCHICAL)
compact_column_defs = build_column_defs(final_table.columns, style_dict=header_style_classes)


simple_col_defs = [
    {"headerName": "Long Name", "field": "long_name", "pinned": "left", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Short Name", "field": "short_name", "pinned": "left", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Units", "field": "units", "pinned": "left"}
]

final_column_defs = simple_col_defs + compact_column_defs

# 2. CLEANLY CONSTRUCT METADATA COLUMNS (Replaces the broken trailing loop)
metadata_col_defs = [
    {"headerName": "Long Name", "field": "long_name", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Repository", "field": "repository", "cellRenderer": "markdown", "linkTarget": "_blank",},
    {"headerName": "Preview Map", "field": "map", "cellRenderer": "myButtonCellRenderer"},
    {"headerName": "Short Name", "field": "short_name", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Units", "field": "units"}
]

# This is the master list of column definitions your AG Grid instance should consume
column_defs = metadata_col_defs

for column in df.columns:
    header_name = column.replace("_", " ")
    header_name = header_name.title()
    if column not in ["long_name", "repository", "map", "short_name", "units"]:
        if column != 'sub_domain' and column != 'dataset_root':
            column_defs.append({"headerName": header_name, "field": column})


# 3. FLATTEN AND SETUP METADATA ROWS
df_flat = final_table.copy()
data_columns = ["::".join(map(str, col)) for col in final_table.columns]
df_flat.columns = data_columns

df_flat.index.names = ["long_name", "short_name", "units"]
df_flat = df_flat.reset_index()


# 4. COORDINATE LOOKUP: Map full coordinates to repo details safely
df_lookup_source = df.reset_index() if hasattr(df.index, 'levels') else df
known_meta = {'long_name', 'short_name', 'units', 'repository', 'dataset_root'}

sample_col = final_table.columns[0]
num_levels = len(sample_col) if isinstance(sample_col, tuple) else 1

col_dims_in_df = []
for i in range(num_levels):
    level_values = set(tup[i] if isinstance(tup, tuple) else tup for tup in final_table.columns)
    for col in df_lookup_source.columns:
        if str(col).lower() not in known_meta and df_lookup_source[col].isin(level_values).any():
            col_dims_in_df.append(col)
            break

source_cols_map = {str(col).lower(): str(col) for col in df_lookup_source.columns}
long_col = source_cols_map.get('long_name', 'long_name')
short_col = source_cols_map.get('short_name', 'short_name')
units_col = source_cols_map.get('units', 'units')
repo_col = source_cols_map.get('repository', 'repository')
root_col = source_cols_map.get('dataset_root', 'dataset_root')

# Safe fallback row-level mapping for the standalone "Repository" metadata column
fallback_repo_map = df_lookup_source.drop_duplicates(subset=[long_col, short_col, units_col]).set_index([long_col, short_col, units_col])[repo_col].to_dict()
df_flat['repository'] = df_flat.set_index(['long_name', 'short_name', 'units']).index.map(fallback_repo_map)

link_lookup = {}
for _, row in df_lookup_source.iterrows():
    row_key = (row[long_col], row[short_col], row[units_col])
    col_key = tuple(row[col] for col in col_dims_in_df)
    if len(col_key) == 1:
        col_key = col_key[0]
        
    link_lookup[(row_key, col_key)] = (row[repo_col], row[root_col])


# 5. BAKE LINKS IN CELLS: Cross-reference row + column signatures 
for col_tuple in final_table.columns:
    col_str = "::".join(map(str, col_tuple)) if isinstance(col_tuple, tuple) else str(col_tuple)
    
    for idx, row in df_flat.iterrows():
        if row[col_str] == "Y":
            row_key = (row['long_name'], row['short_name'], row['units'])
            
            repo_info = link_lookup.get((row_key, col_tuple))
            if repo_info:
                repo, dataset_root = repo_info
                link_string = f"[Y](https://app.earthmover.io/NOAA-PMEL/{repo}/tree/main/{dataset_root})"
                df_flat.at[idx, col_str] = link_string


# 6. GENERATE FINAL ROW RECORDS
compact_row_data = df_flat.to_dict("records")
            
df["repository"] = "[" + df["repository"] + "](https://app.earthmover.io/NOAA-PMEL/" + df["repository"] + "/tree/main/" + df["dataset_root"] + ")"

app.layout = ddk.App(
    [
        ddk.Header(
            [
                ddk.Logo(src=app.get_asset_url("noaa-logo-rgb-2022.png")),
                ddk.Title("CEFI Earthmover Search"),
            ], background_color='grey'
        ),
        dcc.Store(id='variable-store'),
        dcc.Tabs(children=[
            dcc.Tab(id='compact-tab', label='Availabilty', children=[
                ddk.Card(
                    [
                    dag.AgGrid(
                            id="compact-grid",
                            columnDefs=final_column_defs,
                            rowData=compact_row_data,
                            defaultColDef={"filter": "agTextColumnFilter"},
                            dashGridOptions={
                                "rowSelection": "multiple",
                                "pagination": True,
                                "paginationAutoPageSize": True
                                # "paginationPageSize": 45,
                            },
                            columnSize="sizeToFit",
                            cellRendererData=dict(),
                            # className="ag-theme-balham",
                            style={"height": "calc(100vh - 150px)"},
                        )
                    ]
                ),
            ]),
            dcc.Tab(id='grid-tab', label='Search Grid', children=[
                ddk.Card(
                    [
                    dag.AgGrid(
                            id="info-grid",
                            columnDefs=column_defs,
                            rowData=df.to_dict("records"),
                            defaultColDef={"filter": "agTextColumnFilter"},
                            dashGridOptions={
                                "rowSelection": "multiple",
                                "pagination": True,
                                "paginationAutoPageSize": True
                                # "paginationPageSize": 45,
                            },
                            columnSize="sizeToFit",
                            cellRendererData=dict(),
                            # className="ag-theme-balham",
                            style={"height": "calc(100vh - 150px)"},
                        )
                    ]
                ),
            ]),
            dcc.Tab(id='map-tab', label='Preview Map', children=[
                ddk.Card(children=[
                    ddk.CardHeader("Preview Map"),
                    ddk.Row([
                        ddk.ControlCard(
                            [
                                ddk.ControlItem(label='Repository', children=[
                                    dcc.Dropdown(id="repo", options=repo_options)
                                ]),
                                ddk.ControlItem(label="Grid", children=[
                                    dcc.Dropdown(id="grid", options=[
                                        {'label': 'raw', 'value': 'raw'},
                                        {'label': 'regrid', 'value': 'regrid'}
                                    ])
                                ]),
                                ddk.ControlItem(
                                    dcc.Dropdown(
                                        clearable=False,
                                        id="variable",
                                    ),
                                    label="Variable",
                                ),
                                dcc.Loading([
                                    ddk.ControlItem(
                                        id='daily-date-card', 
                                        children=[
                                            dcc.DatePickerSingle(id='date'),
                                        ],
                                        label="Date", style=display_none
                                    ),
                                ]),
                                ddk.ControlItem(
                                    id='monthly-date-card', 
                                    children=[
                                        dcc.Dropdown(id='monthly-date-month'),
                                        dcc.Dropdown(id='monthly-date-year')
                                    ], 
                                    label="Year and Month", style=display_none
                                ),
                                ddk.ControlItem(
                                    id='yearly-date-card', 
                                    children=[
                                        dcc.Dropdown(id='yearly-date-year') 
                                    ],
                                    label="Year", style=display_none
                                ),
                            ],
                            width=20,
                        ),
                        ddk.Block(
                            [
                                dcc.Graph(id="map-graph", figure=blank_map)
                            ],
                            width=80,
                        ),
                    ]),
                ]),
            ])
        ]),
    ],
)


@app.callback(
    [
        Output('variable', 'options'),
        Output('variable', 'value')
    ],
    [
        Input('repo', 'value'),
        Input('grid', 'value')
    ],
    [
        State('variable-store',  'data')
    ]
)
def set_variables(in_repo, in_grid, in_variable_store):

    if not in_repo or not in_grid:
        return no_update

    # 1. Filter the DataFrame
    filtered_df = df.loc[
        df['repository'].str.contains(in_repo, na=False) & 
        (df['grid_type'] == in_grid)
    ]

    print(filtered_df[['short_name', 'dataset_root', 'output_frequency']])

    # 2. Extract and zip into a list of tuples (e.g., [(label, value), (label2, value2)])
    variable_options = [
        {
            "value": json.dumps({'name': short, 'dataset_root': root, 'freq': freq}), 
            "label": long
        } 
        for short, root, freq, long in zip(
            filtered_df['short_name'], 
            filtered_df['dataset_root'], 
            filtered_df['output_frequency'], 
            filtered_df['long_name']
        )
    ]

    
    return [variable_options, in_variable_store]


@app.callback(
    [
        Output('date', 'min_date_allowed'), 
        Output('date', 'max_date_allowed'),
        Output('daily-date-card', 'style'),
        Output('monthly-date-month', 'options'),
        Output('monthly-date-year', 'options'),
        Output('monthly-date-card', 'style'),
        Output('yearly-date-year', 'options'),
        Output('yearly-date-card', 'style'),
    ],
    [
        Input('variable', 'value'),
        Input('grid', 'value')
    ],
    [
        State('repo', 'value')
    ]
)
def set_date_range_and_map_url(in_variable_json, in_grid, in_repo):
    if not in_variable_json or not in_repo or not in_grid:
        return no_update

    in_variable_dict = json.loads(in_variable_json)
    in_variable = in_variable_dict['name']
    freq = in_variable_dict['freq']
    dataset_root = in_variable_dict['dataset_root']

    # if this is a forecast, they are not aggregated, so decend to the first group
    repo = client.get_repo(f"NOAA-PMEL/{in_repo}")
    session = repo.readonly_session("main")
    ds = xr.open_zarr(session.store, zarr_format=3, group=f"{dataset_root}")

    # Extract the time coordinate
    time_coord = ds[in_variable].cf['time']

    # Convert to pandas DatetimeIndex for easy min/max extraction
    t0 = time_coord.to_index().min().strftime('%Y-%m-%d')
    tN = time_coord.to_index().max().strftime('%Y-%m-%d')

    # Convert the ISO strings to pandas datetime objects
    start_year = pd.to_datetime(t0).year
    end_year = pd.to_datetime(tN).year

    # Create a list of years inclusive of both the start and end year
    year_vals = list(range(start_year, end_year + 1))
    years = [{'label': year, 'value': year} for year in year_vals]
    
    children = []
    if freq == 'monthly':
        return [no_update, no_update, display_none, months, years, display_block, [], display_none]
    elif freq == 'yearly':
        return [no_update, no_update, display_none, [], [], display_none, years, display_block]
    else:
        return [t0, tN, display_block, [], [], display_none, [], display_none]
    

@app.callback (
    [
        Output('map-graph', 'figure')
    ],
    [
        Input('date', 'date'),
        Input('monthly-date-month', 'value'),
        Input('monthly-date-year', 'value'),
        Input('yearly-date-year', 'value'),
        Input('repo', 'value'),
        Input('grid', 'value'),
        Input('variable', 'value')
    ]
)
def update_map(in_daily_date, in_monthly_month, in_monthly_year, in_yearly_year, in_repo, in_grid, in_variable_json):

    print('updating map URL')

    if not in_repo or not in_grid or not in_variable_json:
        print(f'no update repo, grid, variable: repo {in_repo} grid {in_grid} variable {in_variable_json}')
        return no_update

    in_variable_dict = json.loads(in_variable_json)
    dataset_root = in_variable_dict['dataset_root']
    freq = in_variable_dict['freq']
    in_variable = in_variable_dict['name']
    
    trigger = ctx.triggered_id

    print(f"using {trigger}")

    in_date = None

    if trigger == 'date':
        in_date = in_daily_date
    if in_monthly_month and in_monthly_year:
        in_date = f"{in_monthly_year}-{in_monthly_month}-16"
    if in_yearly_year:
        in_date = f"{in_yearly_year}-01-16"

    if not in_date:
        print(f'no update date {in_date}')
        return no_update

        
    repo = client.get_repo(f"NOAA-PMEL/{in_repo}")
    session = repo.readonly_session("main")
    ds = xr.open_zarr(session.store, zarr_format=3, group=f"{dataset_root}")

    print(f'Attempting to slice data set using {in_date} on {in_repo} for {dataset_root}')
    # Some data sets apparently were aggregated in such a way to introduce duplicate time steps. 

    ds_unique = ds.sel(time=~ds.indexes['time'].duplicated(keep='first'))

    slice = ds_unique.sel(time=f'{in_date}', method='nearest')
    vmin = slice[in_variable].min().values
    vmax = slice[in_variable].max().values
    iso_array = slice.time.dt.strftime("%Y-%m-%dT%H:%M:%S")
    time_req = iso_array.values
    print(iso_array.values)

    print(f'ploting {in_variable} on {vmin}, {vmax}')
    tile_url = f"https://compute.earthmover.io/v1/services/tiles/NOAA-PMEL/{in_repo}/main/{dataset_root}" + "/tiles/WebMercatorQuad/{z}/{y}/{x}?"
    tile_extras = f"variables={in_variable}&style=raster/default&width=256&height=256&f=png&render_errors=false&colorscalerange={vmin},{vmax}&belowmincolor=%23ffffffff&abovemaxcolor=%23000000ff&time={time_req}"    
    legend = f"https://compute.earthmover.io/v1/services/tiles/NOAA-PMEL/{in_repo}/main/{dataset_root}/tiles/legend?variables={in_variable}&style=raster/default&colorscalerange={vmin},{vmax}"
    
    map_layers = [
        {
            "below": 'traces',
            "sourcetype": "raster",
            "sourceattribution": "&nbsp;GEBCO &amp; NCEI&nbsp;",
            "source": [
                'https://tiles.arcgis.com/tiles/C8EMgrsFcRFL6LrL/arcgis/rest/services/GEBCO_basemap_NCEI/MapServer/tile/{z}/{y}/{x}'
            ]
        },
        {
            "below": 'traces',
            "sourcetype": "raster",
            "sourceattribution": "GFS from dynamical.org",
            "source": [tile_url + tile_extras]
        }
    ]

    print(f'loading map from: {tile_url}{tile_extras} with {legend}')

    # Use a dummy point so the map isn't 'empty'
    # Empty maps often force an auto-zoom reset
    fig = go.Figure(go.Scattermap(lat=[0], lon=[0], marker=dict(opacity=0)))

    fig.update_layout(
        uirevision="constant-value", # Top-level uirevision
        map_uirevision="constant-value", # Double-down for MapLibre
        map_style="white-bg",
        map_layers=map_layers,
        map_zoom=2,                     # Include the defaults here too
        map_center={"lat": 0, "lon": 0}, # Include the defaults here too
        height=1250,
        margin={"r": 0, "t": 0, "l": 0, "b": 0},
        legend_orientation="v",
        legend_x=1.,
    )

    fig.add_layout_image(
        dict(
            source=legend,
            xref="paper", yref="paper",
            x=0.05, y=0.85,
            sizex=0.2, sizey=0.2,
            xanchor="center", yanchor="middle",
            layer="above"
        )
    )
    
    return [fig] # Return the object directly
        

@app.callback(
    [
        Output('repo', 'value'),
        Output('grid', 'value'),
        Output('variable-store', 'data')
    ],
    [
        Input("info-grid", "cellClicked"), # Listens to the click event
    ],
    [
        State('info-grid', 'rowData')
    ], prevent_initial_call=True
)
def display_cell_click(cell_data, row_data):

    if not cell_data:
        print('return no_update no celldata')
        return no_update
    print('the click')
    print(cell_data)
    col_id = cell_data.get("colId")
    if col_id == "map":
        row_idx = cell_data.get("rowIndex")
        full_row = row_data[row_idx]
        print("full row info:")
        print(full_row)
        repo_link = full_row['repository']
        match = re.search(r'\[(.*?)\]', repo_link)
        if match:
            repo = match.group(1)
        else:
            repo = None
        grid = full_row['grid_type']
        short = full_row['short_name']
        root = full_row['dataset_root']
        freq = full_row['output_frequency']
        v_value = json.dumps({'name': short, 'dataset_root': root, 'freq': freq})
        print(f"setting for map from grid click repo {repo}, grid {grid}, variable {v_value}")
        return [repo, grid, v_value]
    print(f"returning on {col_id} != map")
    return no_update


if __name__ == "__main__":
    app.run(debug=True,port = 8050)
