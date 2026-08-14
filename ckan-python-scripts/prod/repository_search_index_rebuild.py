from ckanapi import RemoteCKAN
import subprocess

CKAN_URL = "https://search.nfdi4chem.de"
ORG_ID = "9a7d2a53-21f6-412a-afb9-a15122df0640"
INI = "/etc/ckan/default/ckan.ini"

ckan = RemoteCKAN(CKAN_URL)

datasets = ckan.action.package_search(q=f"owner_org:{ORG_ID}", rows=100000)['results']

print(len(datasets))

for ds in datasets:
    name = ds['name']
    subprocess.run(["ckan", "-c", INI, "search-index", "rebuild", name])
