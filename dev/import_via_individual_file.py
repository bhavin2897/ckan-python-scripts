import ckanapi
import time
import os 
import json 


# Configuration 
ckan_url = 'http://ckanchem11.test.service.tib.eu'
api_key = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJkMmxlMFRTcGJKYThmMkR2S3dDejhwR0tuaUdvMHpXczBjdGJ1eU1vNThEYnVfUWs5RzRRUnN0TkVqc3Y0b1kwY3U4OGNxTV8zckN3WHFMOSIsImlhdCI6MTcwNDI4Njc5N30.PqyC9Ko6Lb4o--ZILZhZfDtTB-8ge9fFnl9X51jWOog'
organization_id = '79044973-7aa6-4627-b852-29bea3feabd8'
datapackage_path = 'MassBank_2024_11_updated_latest.json'


# Initialize CKAN API
ckan = ckanapi.RemoteCKAN(ckan_url, apikey=api_key)

start_time = time.time()
print("Started importing...")

# Read datapackage file and upload each JSON entry as a separate package
with open(datapackage_path, 'r') as datapackage_file:
    try:
        datapackage_list = json.load(datapackage_file)

        for i, entry in enumerate(datapackage_list):
            # Create a temporary file for each entry
            temp_file_path = f'/tmp/temp_entry_{i}.json'
            with open(temp_file_path, 'w') as temp_file:
                json.dump([entry], temp_file)

            try:
                # Upload the temporary file as a package
                response = ckan.action.package_create_from_datapackage(
                    owner_org=organization_id,
                    upload=open(temp_file_path, 'rb')
                )
                print(f"Package created. Entry Number {i} ")

            except ckanapi.errors.CKANAPIError as e:
                print("Error creating package:", e)

            finally:
                # Clean up the temporary file
                os.remove(temp_file_path)


    except json.JSONDecodeError as e:
        print("Error decoding JSON:", e)

print("Time taken:", time.time() - start_time)

