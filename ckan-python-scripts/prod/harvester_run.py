# Local / PyCharm-safe version
from ckanapi import RemoteCKAN
import time

CKAN_URL = "https://search.nfdi4chem.de"
CKAN_TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiI0ZGFCWG52LXp5TGJkNHVKWHdWcDVwajZfZ1ZwV25icE5KMXdQLTB3RHMwQTE5NmtjbVJCQ2piQUhZRW5LMU9kSV9SUU9ULXl0cUlNVlFyOCIsImlhdCI6MTc2MTA1MjM5MX0.dLntFZm4f2G_df0Abzesy-E6FOUuZHgxbWpwxoZ96yU"  # CKAN-issued admin API key
SOURCE_ID = "a80a470f-c9df-49da-84c6-3e6a7a84fecb"

ckan = RemoteCKAN(CKAN_URL, apikey=CKAN_TOKEN)

# create job
job = ckan.action.harvest_job_create(source_id=SOURCE_ID)
job_id = job["id"]
print(f"🆕 Created job {job_id}")

# trigger remotely on server
try:
    result = ckan.action.harvest_jobs_run(source_id=SOURCE_ID)
    print("▶️  Triggered remote harvester run.")
    import subprocess
    subprocess.run([
        "/usr/lib/ckan/default/bin/ckan",
        "-c", "/etc/ckan/default/ckan.ini",
        "harvester", "run"
    ])
except:
    print("{e} Error harvesting")

# monitor
while True:
    info = ckan.action.harvest_job_show(id=job_id)
    print(f"⏳ {info['status']}")
    if info["status"] in {"Finished","FinishedWithErrors","Errored","Aborted"}:
        print("✅ Completed", info["status"])
        break
    time.sleep(30)
