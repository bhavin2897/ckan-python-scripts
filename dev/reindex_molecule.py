from ckanapi import RemoteCKAN
import time

CKAN_LOCAL_PATH = "http://localhost:5000/"
API_KEY = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJKUGZYMjRyNTZUOHZuUURFZEFtay1nZmd4dnl3NjRaNG9Qb1dPNVRSS1ZfeUt3RmtXSUFyQ0tDYWdIVWwtdUpHX2MxMUI4NXZlb2s5dWFFZSIsImlhdCI6MTczMTY1ODEyOX0.ANX-F5CBmoTf2V4_7nhoki3W__MT1F3rIjdhV3i0ZqQ"

CKAN_TEST_URL = "http://ckanchem11.test.service.tib.eu"
API_KEY_TEST_SERVER = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJiclZuTUtaSkJxODFXX19fbnVEazIzX25qYTVUbXpyb0dYcGwxNy1JUFZpM21rSnE0NENTZmdSa1V6NzdwQkpiamlOVEV6RG1pR2s2SEtLZCIsImlhdCI6MTczMTk0MTg1OX0.E_TCXmH5syNOsgxkqO6MYLLiQAi54QZY3_0A1oQhp0E"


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

