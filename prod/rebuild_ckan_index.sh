#!/bin/bash

while true; do
    echo "Rebuilding CKAN search index..."
    ckan -c /etc/ckan/default/ckan.ini search-index rebuild -o
    if [ $? -ne 0 ]; then
        echo "CKAN index rebuild failed, stopping."
        break
    fi
    echo "CKAN index rebuild completed successfully."
    # Optionally, add a sleep timer if you want to delay between reruns
    
done
