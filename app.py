import json
import os
from arraylake import Client
import cf_xarray
import dash_ag_grid as dag
import dash_design_kit as ddk
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, Input, Output, State, ctx, dcc, no_update, html, get_asset_url
import xarray as xr
import zarr
from dash_embedded import Embeddable
from flask_cors import CORS 

host_origin = "https://noaaroland.github.io"

app = Dash(__name__, plugins=[Embeddable(origins=["host_origin"])],)
server = app.server

CORS(server, resources={r"/*": {"origins": host_origin}})

ARRAYLAKE_API_KEY = os.getenv("ARRAYLAKE_TOKEN")
client = Client(token=ARRAYLAKE_API_KEY)
CATALOG_ORG = os.getenv("ARRAYLAKE_ORG", "NOAA-CEFI")
SERVICE_ORG = os.getenv("SERVICE_ORG", "NOAA-PMEL")

# Variable category lookup
category_dict = {}
if os.path.exists("cefi_vars.csv"):
    category_df = pd.read_csv("cefi_vars.csv")
    category_dict = dict(zip(category_df['cefi_variable'], category_df['Category']))

display_block = {'display': 'block'}
display_none = {'display': 'none'}

help_dialog = html.Div(
    id="help-modal",
    style={
        "position": "fixed",
        "top": 0,
        "left": 0,
        "width": "100vw",
        "height": "100vh",
        "backgroundColor": "rgba(0, 0, 0, 0.65)",
        "zIndex": 9999,
        "display": "none",  # Hidden by default
        "alignItems": "center",
        "justifyContent": "center",
    },
    children=[
        html.Div(
            style={
                "backgroundColor": "#ffffff",
                "width": "85%",
                "maxWidth": "950px",
                "maxHeight": "85vh",
                "borderRadius": "8px",
                "boxShadow": "0 10px 30px rgba(0, 0, 0, 0.3)",
                "display": "flex",
                "flexDirection": "column",
                "overflow": "hidden",
            },
            children=[
                # Modal Header
                html.Div(
                    style={
                        "display": "flex",
                        "justifyContent": "space-between",
                        "alignItems": "center",
                        "padding": "16px 24px",
                        "borderBottom": "1px solid #dee2e6",
                        "backgroundColor": "#f8f9fa",
                    },
                    children=[
                        html.H3(
                            "🌊 CEFI Earthmover Catalog: User Guide & Grid Controls",
                            style={"margin": 0, "fontSize": "1.25rem", "color": "#333"},
                        ),
                        html.Button(
                            "✕",
                            id="close-help-btn",
                            n_clicks=0,
                            style={
                                "background": "none",
                                "border": "none",
                                "fontSize": "1.5rem",
                                "lineHeight": "1",
                                "cursor": "pointer",
                                "color": "#6c757d",
                            },
                        ),
                    ],
                ),
                # Modal Body (Scrollable)
                html.Div(
                    style={"padding": "24px", "overflowY": "auto", "lineHeight": "1.6"},
                    children=[
                        dcc.Markdown("""
### 🧭 Quick Start Guide

The NOAA CEFI Earthmover Catalog provides direct access to high-resolution regional ocean model simulations (MOM6, ROMS) stored as cloud-native virtual Zarr stores. This interface lets you audit data availability.

---

### 1. Navigating the Availability Matrix

The grid organizes model outputs hierarchically by **Region** (NEP, NWA, CPI), **Experiment** (hindcast, forecast, etc.), **Time Step** (monthly, daily, etc), and **Grid** (raw, regrid).

* **Folding / Collapsing Regions:** Click the less than chevron (`[<]`) on any top-level **Region** header to collapse all of its sub-columns into a single **Overview** badge.
  * `✓ (N)` : The variable is present across *N* active model/frequency configurations in that region.
  * `o`     : The variable is not available in that region.
* **Expanding Regions:** Click the greater than chevron (`[>]`) on the region header to unfold the full breakdown of all the experiments and time steps.
* **Pinned Variables:** The first three columns (**Long Name**, **Short Name**, and **Units**) stay pinned to the left edge of your screen while you scroll across model runs and regions.
* **Horizontal Scrolling:** The catalog extends off-screen to support multiple model grids. Scroll horizontally using your **trackpad (two-finger swipe)**, **Shift + Mouse Wheel**, or the horizontal scrollbar.
* **Column Resizing:** Hover over the boundary between any two column headers until the cursor changes to a resize icon (`⟷`), then click and drag.

---

### 2. Filtering & Sorting

* **Searching Variables:** Click the filter icon next **Long Name** or **Short Name** and type terms like `temperature`, `salinity`, `zeta`, or `velocity` to instantly filter rows.
* **Filtering by Dimension/Units:** Enter `degC`, `m/s`, or `psu` into the **Units** filter box to find parameters by physical unit.
* **Filtering by Availability:** Type `Y` into any grid column filter to hide all rows with missing data (`N`), showing only populated variables.
* **Sorting:** Click any column header text once to sort ascending (A–Z), click a second time to sort descending (Z–A), and a third time to reset. Hold `Shift` while clicking to apply multi-column sorting.

---

### 3. Accessing Data

* **Opening Zarr Stores:** Every green cell link containing **`[Y]`** opens Earthmover (`https://app.earthmover.io/...`) in a new tab directly at that specific Zarr group.  From there you can use the "Data Access" in the upper right to see how to read the data.
"""),
                    ],
                ),
                # Modal Footer
                html.Div(
                    style={
                        "padding": "12px 24px",
                        "borderTop": "1px solid #dee2e6",
                        "display": "flex",
                        "justifyContent": "flex-end",
                        "backgroundColor": "#f8f9fa",
                    },
                    children=[
                        html.Button(
                            "Close",
                            id="close-help-footer-btn",
                            n_clicks=0,
                            style={
                                "padding": "6px 16px",
                                "borderRadius": "4px",
                                "border": "1px solid #ced4da",
                                "backgroundColor": "#e9ecef",
                                "cursor": "pointer",
                                "fontWeight": "bold",
                            },
                        )
                    ],
                ),
            ],
        )
    ],
)
# ==========================================
# 1. CATALOG HARVESTER ROUTINE
# ==========================================
def resolve_grid_type(group_path: str, ds_attrs: dict, parent_attrs: dict = None) -> str:
    """
    Normalizes grid_type to the top-level grid family ('raw', 'regrid')
    so that main, u_grid, and v_grid sub-groups fold into a single column.
    """
    parent_attrs = parent_attrs or {}
    
    # 1. Check child or parent dataset attributes
    raw_attr = ds_attrs.get("cefi_grid_type") or parent_attrs.get("cefi_grid_type")
    if raw_attr:
        clean_attr = str(raw_attr).strip().lower()
        if clean_attr.startswith("raw"):
            return "raw"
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
        if 'cefi' not in repo.name:
            continue
            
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

                        catalog_entries.append({
                            "long_name": long_name.strip() if isinstance(long_name, str) else long_name,
                            "short_name": var_name.strip() if isinstance(var_name, str) else var_name,
                            "units": units,
                            "repository": repo.name,
                            "dataset_root": group_path,  # Keeps 'raw/main' or 'raw/u_grid' for tiling
                            "category": category_dict.get(var_name, "unknown"),
                            "region": merged_attrs.get("cefi_region", "unknown"),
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


# Load or build catalog
catalog_path = "cefi_earthmover_catalog.csv"
if os.path.exists(catalog_path):
    df = pd.read_csv(catalog_path)
else:
    catalog = build_earthmover_catalog(client, CATALOG_ORG)
    df = pd.DataFrame(catalog)
    df.to_csv(catalog_path, index=False)

df['long_name'] = df['long_name'].fillna('').astype(str).str.strip()
df['short_name'] = df['short_name'].fillna('').astype(str).str.strip()
df['dataset_root'] = df['dataset_root'].fillna('').astype(str)

# Pre-format repository display link for the Search Grid
df['repository_link'] = df.apply(
    lambda r: f"[{r['repository']}](https://app.earthmover.io/{SERVICE_ORG}/{r['repository']}/tree/main/{r['dataset_root']})"
    if r['dataset_root'] else f"[{r['repository']}](https://app.earthmover.io/{SERVICE_ORG}/{r['repository']}/tree/main)",
    axis=1
)


# ==========================================
# 2. AVAILABILITY MATRIX & GRID BUILDER
# ==========================================

core_rows = ['long_name', 'short_name', 'units'] 
core_cols = ['region', 'experiment_type', 'output_frequency', 'grid_type']

# Generate direct cell markdown links
def make_cell_link(r):
    path_suffix = f"/{r['dataset_root']}" if r['dataset_root'] else ""
    return f"[Y](https://app.earthmover.io/{CATALOG_ORG}/{r['repository']}/tree/main{path_suffix})"

df['cell_link'] = df.apply(make_cell_link, axis=1)

# Pivot matrix directly
pivoted_df = df.pivot_table(
    index=core_rows,
    columns=core_cols,
    values='cell_link',
    aggfunc='first'
).fillna('N')

# Drop all-'N' columns
final_table = pivoted_df.loc[:, (pivoted_df != 'N').any(axis=0)]

def build_column_defs(columns, style_dict=None, open_by_default=True):
    style_dict = style_dict or {}

    def recurse(tuple_list, level=0, current_style=None):
        if not tuple_list:
            return []
        
        # Leaf level reached (individual grid_type columns)
        if level == len(tuple_list[0]) - 1:
            leaf_defs = []
            for t in tuple_list:
                node = {
                    "headerName": t[level], 
                    "field": "::".join(map(str, t)),
                    "cellClassRules": {
                        "rag-green": {"function": "params.value && (params.value.startsWith('[Y]') || params.value.startsWith('Y'))"},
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
            node_style = style_dict.get(str(header_name).lower()) if level == 0 else current_style
            
            child_nodes = recurse(sub_tuples, level + 1, current_style=node_style)
            
            group_node = {
                "headerName": display_name,
            }
            if node_style:
                group_node["headerClass"] = node_style
                
            # --- TOP-LEVEL REGION ACCORDION MAGIC ---
            if level == 0:
                region = str(header_name)
                group_node["groupId"] = f"group_{region}"
                group_node["openByDefault"] = open_by_default
                group_node["marryChildren"] = True
                
                # Detailed children only show when the region group is EXPANDED
                for child in child_nodes:
                    child["columnGroupShow"] = "open"
                
                # Single summary indicator column that shows ONLY when the region is FOLDED
                summary_leaf = {
                    "headerName": "Overview",
                    "field": f"{region}::__summary__",
                    "columnGroupShow": "closed",
                    "width": 115,
                    "cellRenderer": "markdown",
                    "cellClassRules": {
                        "rag-green": {"function": "params.value && params.value.includes('✓')"},
                        "rag-red": {"function": "params.value === '-'"},
                    },
                }
                if node_style:
                    summary_leaf["headerClass"] = node_style
                    
                group_node["children"] = [summary_leaf] + child_nodes
            else:
                group_node["children"] = child_nodes
                
            result.append(group_node)
            
        return result

    return recurse(list(columns))


header_style_classes = {"nep": "nep-header-style", "nwa": "nwa-header-style", "pci": "pci-header-style"}
compact_column_defs = build_column_defs(final_table.columns, style_dict=header_style_classes)

simple_col_defs = [
    {"headerName": "Long Name", "field": "long_name", "pinned": "left", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Short Name", "field": "short_name", "pinned": "left", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Units", "field": "units", "pinned": "left"}
]
final_column_defs = simple_col_defs + compact_column_defs

# Flatten multi-index columns for AG Grid records
df_flat = final_table.copy()
df_flat.columns = ["::".join(map(str, col)) if isinstance(col, tuple) else str(col) for col in final_table.columns]
df_flat = df_flat.reset_index()

# 2. Add summary overview columns for each region
all_regions = sorted(df['region'].dropna().unique())
for reg in all_regions:
    reg_cols = [c for c in df_flat.columns if c.startswith(f"{reg}::")]
    if reg_cols:
        def get_summary(row, cols=reg_cols):
            count = sum(1 for c in cols if str(row[c]).startswith(('[Y]', 'Y')))
            return f"✓ ({count})" if count > 0 else "-"
        df_flat[f"{reg}::__summary__"] = df_flat.apply(get_summary, axis=1)

compact_row_data = df_flat.to_dict("records")

# Search grid metadata definitions
column_defs = [
    {"headerName": "Long Name", "field": "long_name", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Repository", "field": "repository_link", "cellRenderer": "markdown", "linkTarget": "_blank"},
    {"headerName": "Preview Map", "field": "map", "cellRenderer": "myButtonCellRenderer"},
    {"headerName": "Short Name", "field": "short_name", "cellStyle": {"fontWeight": "bold"}},
    {"headerName": "Units", "field": "units"}
]

for col in df.columns:
    if col not in ["long_name", "repository", "repository_link", "map", "short_name", "units", "sub_domain", "dataset_root", "cell_link"]:
        column_defs.append({"headerName": col.replace("_", " ").title(), "field": col})


# ==========================================
# 3. LAYOUT & UI COMPONENTS
# ==========================================

blank_map = go.Figure(go.Scattermap(lat=[0], lon=[0], marker=dict(opacity=0)))
blank_map.update_layout(
    height=1250,
    margin={"r": 0, "t": 0, "l": 0, "b": 0},
    map_style="white-bg",
    map_zoom=2,
    map_center={"lat": 0, "lon": 0},
    map_layers=[{
        "below": 'traces',
        "sourcetype": "raster",
        "sourceattribution": "&nbsp;GEBCO &amp; NCEI&nbsp;",
        "source": ['https://tiles.arcgis.com/tiles/C8EMgrsFcRFL6LrL/arcgis/rest/services/GEBCO_basemap_NCEI/MapServer/tile/{z}/{y}/{x}']
    }]
)

months = [{'label': m, 'value': f"{i:02d}"} for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)]
repo_options = [{'label': r, 'value': r} for r in sorted(df['repository'].unique())]
grid_options = [{'label': g, 'value': g} for g in sorted(df['grid_type'].dropna().unique())]

app.layout = ddk.App([
        ddk.Header(id='head',background_color="white", font_color="#003087", children=[
            ddk.Logo(src=get_asset_url("noaa-logo-rgb-2022.png")),
            ddk.Title("CEFI Earthmover Data Availability Matrix"),
            html.Button(
                "Help & Guide ❓",
                id="open-help-btn",
                n_clicks=0,
                style={
                    "marginLeft": "auto",
                    "marginRight": "15px",
                    "padding": "6px 14px",
                    "borderRadius": "4px",
                    "border": "none",
                    "backgroundColor": "#0070ba",
                    "color": "#ffffff",
                    "fontWeight": "bold",
                    "cursor": "pointer",
                    "boxShadow": "0 2px 4px rgba(0,0,0,0.15)",
                },
            ),
        ]),
        help_dialog,
        dag.AgGrid(
            id="compact-grid",
            columnDefs=final_column_defs,
            rowData=compact_row_data,
            defaultColDef={"filter": "agTextColumnFilter"},
            dashGridOptions={"rowSelection": "multiple", "pagination": True, "paginationAutoPageSize": True, "suppressColumnVirtualisation": True,},
            columnSize="autoSize",
            columnSizeOptions={
                "skipHeader": False,  # Ensures it accounts for header text length when calculation sizing
            },
            style={"height": "calc(100vh - 100px)"},
        ),
        ddk.Footer(background_color="white", font_color="#003087", children=[                    
            html.Hr(),
            ddk.Block(children=[
                ddk.Block(width=.1,children=[
                    html.Img(
                        src=app.get_asset_url('noaa-logo-rgb-2022.png'), 
                        style={'height': '90px'}
                    )
                ]),
                ddk.Block(width=.9, children=[
                    html.Div(children=[
                        dcc.Link('National Oceanic and Atmospheric Administration',
                                href='https://www.noaa.gov/', style={'font-size': '.8em'}),
                    ]),
                    html.Div(children=[
                        dcc.Link('Pacific Marine Environmental Laboratory',
                                href='https://www.pmel.noaa.gov/',style={'font-size': '.8em'}),
                    ]),
                    html.Div(children=[
                        dcc.Link('oar.pmel.webmaster@noaa.gov', href='mailto:oar.pmel.webmaster@noaa.gov', style={'font-size': '.8em'})
                    ]),
                    dcc.Link('DOC |', href='https://www.commerce.gov/', style={'font-size': '.8em'}),
                    dcc.Link(' NOAA |', href='https://www.noaa.gov/', style={'font-size': '.8em'}),
                    dcc.Link(' OAR |', href='https://www.research.noaa.gov/', style={'font-size': '.8em'}),
                    dcc.Link(' PMEL |', href='https://www.pmel.noaa.gov/', style={'font-size': '.8em'}),
                    dcc.Link(' Privacy Policy |', href='https://www.noaa.gov/disclaimer', style={'font-size': '.8em'}),
                    dcc.Link(' Disclaimer |', href='https://www.noaa.gov/disclaimer',style={'font-size': '.8em'}),
                    dcc.Link(' Accessibility', href='https://www.pmel.noaa.gov/accessibility',style={'font-size': '.8em'})
                ]),   
            ])
        ])
])


@app.callback(
    Output("help-modal", "style"),
    [
        Input("open-help-btn", "n_clicks"),
        Input("close-help-btn", "n_clicks"),
        Input("close-help-footer-btn", "n_clicks"),
    ],
    State("help-modal", "style"),
    prevent_initial_call=True,
)
def toggle_help_modal(open_clicks, close_clicks, footer_clicks, current_style):
    current_style = current_style or {}
    trigger = ctx.triggered_id

    if trigger == "open-help-btn":
        current_style["display"] = "flex"
    elif trigger in ["close-help-btn", "close-help-footer-btn"]:
        current_style["display"] = "none"

    return current_style
    

if __name__ == "__main__":
    app.run(debug=True, port=8050)