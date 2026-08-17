import os
from ckanapi import RemoteCKAN
import time

CKAN_LOCAL_PATH = os.environ["CKAN_URL"]
API_KEY = os.environ["CKAN_API_TOKEN"]

CKAN_TEST_URL = os.environ["CKAN_URL"]
API_KEY_TEST_SERVER = os.environ["CKAN_API_TOKEN"]


def reindex_molecule_datasets():
    ckan = RemoteCKAN(CKAN_TEST_URL, apikey=API_KEY_TEST_SERVER)

    start = 0
    rows = 1000
    total = 1  # placeholder
    updated_count = 0

    try:
        while start < total:
            result = ckan.action.package_search(
                fq='type:molecule',
                start=start,
                rows=rows
            )

            total = result['count']
            datasets = result['results']

            for ds in datasets:
                print(f"Reindexing dataset: {ds['name']}")
                # Trick to trigger reindexing: PATCH with same data
                ckan.action.package_patch(id=ds['id'])
                updated_count += 1
                time.sleep(0.1)  # Optional: throttle to avoid overloading

            start += rows
    except Exception as e:
        print(f'Exception Occured: {e}')
        pass

    print(f" Reindexed {updated_count} 'molecule' datasets.")

if __name__ == '__main__':
    reindex_molecule_datasets()

