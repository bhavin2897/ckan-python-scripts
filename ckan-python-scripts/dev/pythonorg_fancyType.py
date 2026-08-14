import ckanapi

# Configuration
ckan_url = "http://ckanchem11.test.service.tib.eu"  # Replace with your CKAN instance URL
api_key = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJkMmxlMFRTcGJKYThmMkR2S3dDejhwR0tuaUdvMHpXczBjdGJ1eU1vNThEYnVfUWs5RzRRUnN0TkVqc3Y0b1kwY3U4OGNxTV8zckN3WHFMOSIsImlhdCI6MTcwNDI4Njc5N30.PqyC9Ko6Lb4o--ZILZhZfDtTB-8ge9fFnl9X51jWOog"  # Replace with your API key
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

