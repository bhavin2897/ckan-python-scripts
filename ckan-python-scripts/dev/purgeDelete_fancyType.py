import os

import ckanapi

"""
Delete datasets & rows from molecule_rel_data table (DB Table which stores Molecule-Package relation).
API Logic created at ckanext.datapackager.logic.action.delete.py
"""

# Replace with your CKAN instance URL and the target organization name
ckan_url = os.environ["CKAN_URL"]
organization_name = 'dae19c58-96c9-4c20-b923-8aebd62369ea'
api_key = os.environ["CKAN_API_TOKEN"]


# Create a CKAN object to interact with the API
ckan = ckanapi.RemoteCKAN(ckan_url, apikey= api_key)

# Fetch organization details
organization_count = ckan.action.organization_show(id=organization_name, include_datasets_count = True)
package_count = organization_count['package_count']
print(package_count)

# while loop through organization packages, until all package-count are reached.
while package_count >= 0:
    organization_show = ckan.action.organization_show(id=organization_name, include_datasets=True)
    package_ids = organization_show['packages']
    for packageId in package_ids:
        if package['type'] == 'fancy_type':
         print(packageId['id'])
         ckan.action.purge_dataset_foreignkeys(id=packageId['id'])


print(f'Finished purging all datasets from the organization: {organization_name}')


