import json
import time
from ckanapi import RemoteCKAN, NotFound, CKANAPIError
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Configuration
ckan_service_url = 'https://search.nfdi4chem.de'
ckan_service_api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJ3aW9zMVAxaUl6VDlubGdSczZJTnB3NXpiRGxVcktTSE5OQllLWVk3Z1dMVHNUemNPc2s2WFlMMzJxd2lzbXp2MzlKU2psN3BkWEFlazVRNyIsImlhdCI6MTczODc3Mjg4MH0.FBVe-TqvdP9rAZceHPrnTbdsjdRK1g2eV02kcqE-aoo'
json_input_file = 'MassBank_2024_11_updated_latest.json'

# Thread safety lock
ckan_lock = Lock()

# Create CKAN client
ckan = RemoteCKAN(ckan_service_url, apikey=ckan_service_api_key)

def update_dataset(index, entry):
    identifier = entry.get('identifier')
    new_title = entry.get('name')

    if not identifier or not new_title:
        return f"[{index}] ⏭️ Skipped (missing identifier or title)"

    dataset_name = identifier.lower()

    try:
        with ckan_lock:
            existing_dataset = ckan.action.package_show(id=dataset_name)

        existing_dataset['title'] = new_title
        existing_dataset['extras'] = []

        with ckan_lock:
            ckan.action.package_update(**existing_dataset)

        return f"[{index}] ✅ Updated: {dataset_name} → '{new_title}'"

    except NotFound:
        return f"[{index}] ❌ Not found: {dataset_name}"
    except CKANAPIError as e:
        return f"[{index}] ❌ CKAN error: {dataset_name} | {e}"
    except Exception as e:
        return f"[{index}] ❌ Unknown error: {dataset_name} | {e}"

# Main execution
if __name__ == "__main__":
    start_time = time.time()
    start_index = 85350
    print(f"🚀 Starting parallel update from index {start_index}...")

    with open(json_input_file, 'r') as file:
        datasets = json.load(file)

    # Only process from index 5600 onward

    datasets_to_process = datasets[start_index:]

    # Number of threads
    max_workers = 10

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(update_dataset, i + start_index, entry) for i, entry in enumerate(datasets_to_process)]

        for future in as_completed(futures):
            print(future.result())

    end_time = time.time()
    print(f"\n✅ All done in {end_time - start_time:.2f} seconds.")
