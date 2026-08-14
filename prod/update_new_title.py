import json
import time
from ckanapi import RemoteCKAN, NotFound, CKANAPIError
from pydantic import ValidationError

# Configuration for Test Server
ckan_test_url = 'http://ckanchem11.test.service.tib.eu'  # CKAN instance URL
ckan_test_api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJMVHl4V3FkRVc5LU00cHNtTy1lUlpZUk9EVnZfeHViSGhuOVRaRmh4VGlLRDFIa1J5Sk11SDB1VTJ2VFVZUmJkVnA1VU1JUmRJVjFmZGlJOSIsImlhdCI6MTczODc2ODczMH0.s49oTazXEBnKS-nQZizNvI--9SKlp05yslwZrfBerPc'
test_organization_id = '156e8074-ae7b-4094-83cb-afb3529824c4'  # Replace with the appropriate organization ID

# Configuration for Service Server
ckan_service_url = 'https://search.nfdi4chem.de'  # CKAN instance URL
ckan_service_api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJ3aW9zMVAxaUl6VDlubGdSczZJTnB3NXpiRGxVcktTSE5OQllLWVk3Z1dMVHNUemNPc2s2WFlMMzJxd2lzbXp2MzlKU2psN3BkWEFlazVRNyIsImlhdCI6MTczODc3Mjg4MH0.FBVe-TqvdP9rAZceHPrnTbdsjdRK1g2eV02kcqE-aoo'
service_organization_id = '156e8074-ae7b-4094-83cb-afb3529824c4'  # Replace with the appropriate organization ID of Massbank

json_input_file = 'MassBank_2024_11_updated_latest.json'


# Connect to CKAN
ckan = RemoteCKAN(ckan_service_url, apikey=ckan_service_api_key)

start_time = time.time()
print("Started updating titles...")

with open(json_input_file, 'r') as file:
    datasets = json.load(file)

    for i, entry in enumerate(datasets):
        identifier = entry.get('identifier')
        new_title = entry.get('name')

        if not identifier or not new_title:
            print(f"[{i}] Skipping entry (missing identifier or name)")
            continue

        dataset_name = identifier.lower()  # CKAN name field is lowercased

        try:
            existing_dataset = ckan.action.package_show(id=dataset_name)

            # Clean out extras entirely
            existing_dataset["title"] = new_title
            existing_dataset["extras"] = []  # <--- FIX: remove all conflicting extras

            # Update using full object (no extras to cause validation errors)
            ckan.action.package_update(**existing_dataset)

            print(f"[{i}] ✅ Updated (via update): {dataset_name} → '{new_title}'")


        except NotFound:
            print(f"[{i}] ❌ Not found: {dataset_name}")
        except CKANAPIError as e:
            print(f"[{i}] ❌ CKAN error: {e}")

end_time = time.time()
print(f"\n✅ Completed in {end_time - start_time:.2f} seconds.")
