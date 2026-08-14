import json
import time
from ckanapi import RemoteCKAN, NotFound, CKANAPIError

# Configuration
ckan_url = 'http://ckanchem11.test.service.tib.eu'  # Replace with your CKAN server
ckan_api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJMVHl4V3FkRVc5LU00cHNtTy1lUlpZUk9EVnZfeHViSGhuOVRaRmh4VGlLRDFIa1J5Sk11SDB1VTJ2VFVZUmJkVnA1VU1JUmRJVjFmZGlJOSIsImlhdCI6MTczODc2ODczMH0.s49oTazXEBnKS-nQZizNvI--9SKlp05yslwZrfBerPc'           # Replace with your API key
organization_id = 'massbank-upload'              # CKAN organization ID to filter on
json_input_file = 'MassBank_2024_11_updated_latest.json'  # JSON input file

# Initialize CKAN connection
ckan = RemoteCKAN(ckan_url, apikey=ckan_api_key)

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

    # Clean up extras: keep only unique keys
    clean_extras = []
    seen_keys = set()
    for extra in existing_dataset.get('extras', []):
        key = extra.get('key')
        if key and key not in seen_keys:
            seen_keys.add(key)
            clean_extras.append(extra)

    # Only patch the title
    ckan.action.package_patch(
        id=dataset_name,
        title=new_title,
        extras=clean_extras  # send cleaned extras to avoid ValidationError
    )

    print(f"[{i}] ✅ Updated: {dataset_name} → '{new_title}'")

except ValidationError as ve:
    print(f"[{i}] ⚠️ Skipped (validation error): {dataset_name} → {ve}")
except NotFound:
    print(f"[{i}] ❌ Not found: {dataset_name}")
	except CKANAPIError as e:
    print(f"[{i}] ❌ CKAN error: {e}")


end_time = time.time()
print(f"\n✅ Completed in {end_time - start_time:.2f} seconds.")
