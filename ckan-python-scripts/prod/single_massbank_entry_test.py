import os
import time

import ckanapi

ckan_url = os.environ["CKAN_URL"]
api_key = os.environ["CKAN_API_TOKEN"]
datapackage_path = "/tmp/massbank_one_pair_test.json"
organization_id = "massbank"

ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

start_time = time.time()

with open(datapackage_path, "rb") as upload:
    response = ckan.action.package_create_from_datapackage(
        owner_org=organization_id,
        upload=upload,
    )

print("Import completed.")
print("Response:", response)
print("Time taken:", time.time() - start_time)