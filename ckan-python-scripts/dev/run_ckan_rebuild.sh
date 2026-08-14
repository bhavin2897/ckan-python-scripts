#!/bin/bash
while true; do
    echo "Starting CKAN search-index rebuild..."
    ckan -c /etc/ckan/default/ckan.ini search-index rebuild -o
    if [ $? -eq 0 ]; then
        echo "CKAN search-index rebuild completed successfully."
    else
        echo "CKAN search-index rebuild failed. Restarting in 10 seconds..."
    fi
    sleep 5
done
