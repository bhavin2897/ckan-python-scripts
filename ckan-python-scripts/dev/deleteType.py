import ckanapi

def delete_packages_of_type(ckan_url, api_key, package_type):
    # Create a CKAN API connection
    ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

    # Search for packages of the specified type
    try:
        packages = ckan.action.package_search(fq=f'state:{package_type}', rows = 1000)
        package_ids = [pkg['id'] for pkg in packages['results']]

        if not package_ids:
            print(f"No packages of type '{package_type}' found.")
            return

        # Delete each package
        for pkg_id in package_ids:
            ckan.action.purge_dataset_foreignkeys(id=pkg_id)
            print(f"Deleted package with ID: {pkg_id}")

    except Exception as e:
        print(f"An error occurred: {e}")

# Example usage
ckan_url = 'http://ckanchem11.test.service.tib.eu/'
api_key =  'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJwb0Y2OGp5T0NWR1ZrRWlTV25BZkRZN0o1a2ZtZTlleXNfb2M4QlNDZEQ2dUtnSDh0VFd0UzQxXzl6aWpfRFJnc1Bwb3k2WFlldDQtMW94VyIsImlhdCI6MTcwNDI4NTkzMH0.WUscyHM6XAYj3vYEfK58KgVu9Q3YEjrsyt6jBB4zl7c'
package_type = "draft"

delete_packages_of_type(ckan_url, api_key, package_type)

