
import ckanapi

"""
Delete datasets & rows from molecule_rel_data table (DB Table which stores Molecule-Package relation).
API Logic created at ckanext.datapackager.logic.action.delete.py
"""

# Replace with your CKAN instance URL and the target organization name
ckan_url = 'http://ckanchem11.test.service.tib.eu/'
organization_name = 'dae19c58-96c9-4c20-b923-8aebd62369ea'
api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJkMmxlMFRTcGJKYThmMkR2S3dDejhwR0tuaUdvMHpXczBjdGJ1eU1vNThEYnVfUWs5RzRRUnN0TkVqc3Y0b1kwY3U4OGNxTV8zckN3WHFMOSIsImlhdCI6MTcwNDI4Njc5N30.PqyC9Ko6Lb4o--ZILZhZfDtTB-8ge9fFnl9X51jWOog'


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


