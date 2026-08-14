import ckanapi


"""
Delete datasets & rows from molecule_rel_data table (DB Table which stores Molecule-Package relation).
API Logic created at ckanext.datapackager.logic.action.delete.py
"""


ckan_url = 'https://search.nfdi4chem.de/'
organization_name = 'chemotion-repository'
api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJUZHJOU1h0ODBjT1lpaUh5SnJIUUtoeUhnNzI4d3c4SmhqWW1sUnFVWVd4d0t2SHowQW50WkYweWlGcno5VElrZTRkaHZjNWVQeEZCX25UUyIsImlhdCI6MTcwNDcyMjQ0OX0.LKe-c_uBJlIoTHNIiWKdBZ1Ox3EmaajSgD3BRd0DAw8'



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
        print(packageId['id'])
        ckan.action.purge_dataset_foreignkeys(id=packageId['id'])


print(f'Finished purging all datasets from the organization: {organization_name}')

