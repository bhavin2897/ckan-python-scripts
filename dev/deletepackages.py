import ckanapi
import json


# Replace with your CKAN instance URL and the target organization name
ckan_url = 'http://ckanchem11.test.service.tib.eu'
organization_name = 'radarchem'
package_ids = []
# Create a CKAN object to interact with the API
ckan = ckanapi.RemoteCKAN(ckan_url)

# Fetch organization details
organization_count = ckan.action.organization_show(id=organization_name, include_datasets=True, include_datasets_count = True)
package_count = organization_count['package_count']
print(package_count)
organization = ckan.action.package_search(fq= {'organization': organization_name}, facet = False, rows = 10)
results = organization['results']

# # Extract package IDs
for result in results:
    package_ids.append(result['id'])


file_path = 'package_ids_radar.json'

with open(file_path, 'w') as file:
        json.dump(package_ids, file)

#print(f"Package IDs for organization '{organization_name}': {package_ids}")

