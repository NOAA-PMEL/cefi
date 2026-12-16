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

report_df = verify_earthmover_data(client, "NOAA-CEFI", "cefi_earthmover_catalog.csv", sample_vars=2)
#with pd.option_context("display.max_columns", None, "display.max_colwidth", None, "display.width", 1000):
with pd.option_context("display.max_columns", None):
    print(report_df[report_df["status"] != "MATCH"])
