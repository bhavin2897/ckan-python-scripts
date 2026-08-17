import os
import ckanapi

ckan_url = os.environ["CKAN_URL"]

api_key = os.environ["CKAN_API_TOKEN"]
ckan = ckanapi.RemoteCKAN(ckan_url, apikey= api_key)

ckan.action.purge_dataset_foreignkeys(id = 'msbnk-athens_univ-au239560')

print('done delete all ')
