import os
import ckanapi
import time

ckan_url = os.environ["CKAN_URL"]
# organization_name = 'chemotion-repository'
api_key = os.environ["CKAN_API_TOKEN"]
dataset_id = "betulic-acid-hsqc_tocsy"

ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

start_time = time.time()

try:
    # optional: verify dataset exists
    dataset = ckan.action.package_show(id=dataset_id)
    print(f"Found dataset: {dataset['name']}")

    # purge foreign key relations (required by harvester extensions)
    ckan.action.purge_dataset_foreignkeys(id=dataset_id)
    print("Foreign keys purged")

    # purge dataset permanently
    ckan.action.dataset_purge(id=dataset_id)
    print(f"Dataset purged: {dataset_id}")

except Exception as e:
    print(f"Error: {e}")

print("Time taken:", time.time() - start_time)
