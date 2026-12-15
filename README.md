# 🌊 CEFI Earthmover Data Availability Matrix

The NOAA CEFI Earthmover Catalog provides direct access to high-resolution regional ocean model simulations (MOM6, ROMS) stored as cloud-native virtual Zarr stores. This Dash web application lets you audit variable and data availability across regions, experiments, frequencies, and grid types.

## 🧭 User Guide & Grid Controls

### 1. Navigating the Availability Matrix

The grid organizes model outputs hierarchically by **Regional Model** (NEP10k, NWA12, HIC6K), **Experiment** (hindcast, forecast, etc.), **Time Step** (monthly, daily, etc.), and **Grid** (native, regrid).

* **Folding / Collapsing Regional Models:** Click the less-than chevron (`[<]`) on any top-level **Regional Model** header to collapse all of its sub-columns into a single **Overview** badge:
  * `✓ (N)` : The variable is present across *N* active model/frequency configurations in that regional model.
  * `-` (or `o`) : The variable is not available in that regional model.
* **Expanding Regions:** Click the greater-than chevron (`[>]`) on the regional model header to unfold the full breakdown of all experiments and time steps.
* **Pinned Variables:** The first three columns (**Long Name**, **Short Name**, and **Units**) stay pinned to the left edge of your screen while you scroll across model runs and regions.
* **Horizontal Scrolling:** The catalog extends off-screen to support multiple model grids. Scroll horizontally using your **trackpad (two-finger swipe)**, **Shift + Mouse Wheel**, or the horizontal scrollbar.
* **Column Resizing:** Hover over the boundary between any two column headers until the cursor changes to a resize icon (`⟷`), then click and drag.

### 2. Filtering & Sorting

* **Searching Variables:** Click the filter icon next to **Long Name** or **Short Name** and type terms like `temperature`, `salinity`, `zeta`, or `velocity` to instantly filter rows.
* **Filtering by Dimension/Units:** Enter `degC`, `m/s`, or `psu` into the **Units** filter box to find parameters by physical unit.
* **Filtering by Availability:** Type `Y` into any grid column filter to hide all rows with missing data (`N`), showing only populated variables.
* **Sorting:** Click any column header text once to sort ascending (A–Z), click a second time to sort descending (Z–A), and a third time to reset. Hold `Shift` while clicking to apply multi-column sorting.

### 3. Accessing Data

* **Opening Zarr Stores:** Every green cell link containing **`[Y]`** opens [Earthmover](https://app.earthmover.io/) in a new tab directly at that specific Zarr group. From there, you can use the **Data Access** button in the upper right to see how to read the data programmatically.

## 🚀 Running Locally

### Installation

1. **Clone the repository:**

   ```bash
   git clone <repository-url>
   cd <repository-directory>
   ```

2. **Create and activate a virtual environment (recommended):**

   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows use: venv\Scripts\activate
   ```

3. **Install dependencies using `pip`:**

   ```bash
   pip install -r requirements.txt
   ```

   > **Note:** `requirements.txt` includes a custom package index (`--extra-index-url https://dash-temp.pmel.noaa.gov/packages`) for NOAA PMEL Dash Enterprise packages (`dash-design-kit`, `dash-enterprise-libraries`) alongside scientific Python libraries (`xarray`, `icechunk`, `arraylake`, etc.). Because the project is actively evolving, periodically re-run `pip install -r requirements.txt` after pulling updates.

### Configuration

Set the following environment variables before running the application:

```bash
export ARRAYLAKE_TOKEN="your_arraylake_api_token"
export ARRAYLAKE_ORG="NOAA-CEFI"   # Optional, defaults to NOAA-CEFI
export SERVICE_ORG="NOAA-PMEL"     # Optional, defaults to NOAA-PMEL
```

### Start the Server

Run the application locally:

```bash
python app.py
```

The application will be available at `http://localhost:8050`.