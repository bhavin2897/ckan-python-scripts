import ckanapi

ckan_url = 'http://ckanchem11.test.service.tib.eu/'

api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJ6bUlEVnViUGpSRlZVb3IzV09zU2ZnR0p6Wkh3dEN5UkVNd3N0ZFRzSkRxeWk0dnFVT1VTUkd4bm1wdnJtMmMtN2dGc2xUb3NoT3l2WnFYZiIsImlhdCI6MTcwNDI4MDQwMX0.9u0WItMulugMm1gm2oZYka1o7GKz0PR7g_wy7k0dCNA'
ckan = ckanapi.RemoteCKAN(ckan_url, apikey= api_key)

ckan.action.purge_dataset_foreignkeys(id = 'msbnk-athens_univ-au239560')

print('done delete all ')
