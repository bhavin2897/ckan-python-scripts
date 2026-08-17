"""Create, run, and monitor one configured CKAN harvest job."""

import os
import subprocess
import sys
import time

from ckanapi import RemoteCKAN


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import ckan_api_config  # noqa: E402


def main():
    config = ckan_api_config(require_source_id=True)
    ckan = RemoteCKAN(
        config["CKAN_URL"],
        apikey=config["CKAN_API_TOKEN"],
    )
    source_id = config["CKAN_SOURCE_ID"]

    job = ckan.action.harvest_job_create(source_id=source_id)
    job_id = job["id"]
    print("Created harvest job {}".format(job_id))

    ckan.action.harvest_jobs_run(source_id=source_id)
    print("Triggered remote harvester run.")

    # This local worker command is intentionally retained from the original
    # server-side workflow. check=True makes failures visible to automation.
    subprocess.run([
        "/usr/lib/ckan/default/bin/ckan",
        "-c", "/etc/ckan/default/ckan.ini",
        "harvester", "run",
    ], check=True)

    while True:
        info = ckan.action.harvest_job_show(id=job_id)
        status = info["status"]
        print("Harvest status: {}".format(status))
        if status in {"Finished", "FinishedWithErrors", "Errored", "Aborted"}:
            print("Harvest completed: {}".format(status))
            return 0 if status == "Finished" else 1
        time.sleep(30)


if __name__ == "__main__":
    sys.exit(main())
