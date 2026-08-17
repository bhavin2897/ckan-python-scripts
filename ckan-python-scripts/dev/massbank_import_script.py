import os
import requests
import time

start_time = time.time()


r = requests.post(os.environ["CKAN_URL"].rstrip('/') +
                  '/api/action/package_create_from_datapackage',
                  headers={'Authorization': os.environ["CKAN_API_TOKEN"],
                           'owner_org':'6f618079-ab32-43dc-b998-c2dfa28f4b90'},
                  files=[('upload', open('MassBank_middle.json', 'rb'))])
end_time = time.time()

total_time = end_time - start_time

print(f'total time taken for the ingest:{total_time}')
