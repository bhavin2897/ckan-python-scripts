import ckanapi
import time

ckan_url = 'https://search.nfdi4chem.de/'
# organization_name = 'chemotion-repository'
api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJUZHJOU1h0ODBjT1lpaUh5SnJIUUtoeUhnNzI4d3c4SmhqWW1sUnFVWVd4d0t2SHowQW50WkYweWlGcno5VElrZTRkaHZjNWVQeEZCX25UUyIsImlhdCI6MTcwNDcyMjQ0OX0.LKe-c_uBJlIoTHNIiWKdBZ1Ox3EmaajSgD3BRd0DAw8'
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
