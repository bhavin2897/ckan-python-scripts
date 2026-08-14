import requests
import time

start_time = time.time()


r = requests.post('http://ckanchem11.test.service.tib.eu/api/action/package_create_from_datapackage',
                  headers={'Authorization': 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJUdzFiTzBscm5QSUtTTmh1bFd2RWxBN05BNE01bTdUNHhTSTAwWUQ3cWpEWE1ETEo1Mm1uMFcwWXUxRFB0MnpVRENyZkFLNmFDeVhyckkxYSIsImlhdCI6MTcwMjg5MDg3Mn0.OTJ6uGmDqOJ6sgIA40mt_565UQBjLe_H48HP7c7Jtic',
                           'owner_org':'6f618079-ab32-43dc-b998-c2dfa28f4b90'},
                  files=[('upload', open('MassBank_middle.json', 'rb'))])
end_time = time.time()

total_time = end_time - start_time

print(f'total time taken for the ingest:{total_time}')
