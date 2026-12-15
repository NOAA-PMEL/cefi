import os
from arraylake import Client
from test_untilities import verify_earthmover_data

client = Client(token=os.getenv("ARRAYLAKE_TOKEN"))
report_df = verify_earthmover_data(client, "NOAA-CEFI", "cefi_earthmover_catalog.csv", sample_vars=2)
print(report_df[report_df["status"] != "MATCH"])