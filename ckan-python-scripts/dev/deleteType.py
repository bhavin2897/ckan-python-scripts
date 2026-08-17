import os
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
ckan_url = os.environ["CKAN_URL"]
api_key =  os.environ["CKAN_API_TOKEN"]
package_type = "draft"

delete_packages_of_type(ckan_url, api_key, package_type)

