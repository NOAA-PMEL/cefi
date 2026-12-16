import os
from arraylake import Client
from test_utilities import verify_earthmover_data
from dotenv import load_dotenv
import pandas as pd

# N.B. I am logging into the catalog while it is still private. When it is public, the login code
# will look a bit different.
#
# Load environment variables from the .env file
load_dotenv()
ARRAYLAKE_TOKEN = os.getenv("ARRAYLAKE_TOKEN")
client = Client(token=ARRAYLAKE_TOKEN)

# To check everything is the catalog, do not include a repos_to_check list or pass None
# To check all of the grids and frequencies in a repo, pass just the repo name, e.g. check=["nep10k-hindcast"]
# To check specific combinations of repo and grid/ferquency pass them separated by an "_" (underscore)

combined = [
    "hic6k-hindcast_native/daily",
    "nep10k-hindcast_native/daily",
    "nep10k-hindcast_native/monthly",
    "nep10k-hindcast_regrid/daily",
    "nep10k-hindcast_regrid/daily",
    "nwa12-decadal-forecast_native/yearly",
    "nwa12-decadal-forecast_native/yearly",
    "nwa12-decadal-forecast_regrid/yearly",
    "nwa12-decadal-forecast_regrid/yearly",
    "nwa12-seasonal-forecast_native/monthly",
    "nwa12-seasonal-forecast_native/monthly",
    "nwa12-seasonal-forecast_regrid/monthly",
    "nwa12-seasonal-forecast_regrid/monthly",
    "nwa12-seasonal-reforecast_native/monthly",
    "nwa12-seasonal-reforecast_native/monthly",
]

# repos_to_check is optional. Leave it off or set it to None to check all repos in the catalog

report_df = verify_earthmover_data(client, "NOAA-CEFI", "cefi_earthmover_catalog.csv", sample_vars=2, repos_to_check=combined)
#with pd.option_context("display.max_columns", None, "display.max_colwidth", None, "display.width", 1000):
with pd.option_context("display.max_columns", None):
    if not report_df.empty:
        print(report_df[report_df["status"] != "MATCH"])
