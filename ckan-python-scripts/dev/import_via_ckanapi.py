import os
import ckanapi
import time

# Configuration 
ckan_url = os.environ["CKAN_URL"]
api_key = os.environ["CKAN_API_TOKEN"]
organization_id = '79044973-7aa6-4627-b852-29bea3feabd8'
datapackage_path = 'MassBank_2024_11_updated.json'

# Initialize CKAN API
ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

start_time = time.time()
print("Started importing...")
# Create package from datapackage
with open(datapackage_path, 'rb') as datapackage_file:
    try:
        response = ckan.action.package_create_from_datapackage(
            owner_org=organization_id,
            upload=datapackage_file
        )
        print("Package created:", response)
    except ckanapi.errors.CKANAPIError as e:
        print("Error creating package:", e)

print("Time taken:", time.time() - start_time)
