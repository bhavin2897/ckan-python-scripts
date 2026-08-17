import os
import ckanapi

# Configuration
ckan_url = os.environ["CKAN_URL"]  # Replace with your CKAN instance URL
api_key = os.environ["CKAN_API_TOKEN"]  # Replace with your API key
organization_id = "cabinet-office"

# Initialize CKAN API
ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

# Function to get packages for an organization
def get_organization_packages(org_id):
    try:
        org_data = ckan.action.organization_show(id=org_id, include_datasets=True)
        return [pkg for pkg in org_data['packages'] if pkg['type'] == 'fancy_type']
    except ckanapi.errors.CKANAPIError as e:
        print(f"Error fetching organization packages: {e}")
        return []

# Function to delete a package
def delete_package(package_id):
    try:
        ckan.action.package_delete(id=package_id)
        print(f"Deleted package {package_id}")
    except ckanapi.errors.CKANAPIError as e:
        print(f"Error deleting package {package_id}: {e}")

# Main script
if __name__ == "__main__":
    packages = get_organization_packages(organization_id)
    for pkg in packages:
        delete_package(pkg['id'])

