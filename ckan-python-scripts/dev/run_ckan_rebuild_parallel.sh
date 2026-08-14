#!/bin/bash

num_parallel_processes=20  # Number of parallel instances to run

for i in $(seq 1 $num_parallel_processes); do
    echo "Starting CKAN search-index rebuild... (Instance $i)"
    (
        while true; do
            echo "Instance $i: Starting CKAN search-index rebuild..."
            ckan -c /etc/ckan/default/ckan.ini search-index rebuild
            if [ $? -eq 0 ]; then
                echo "Instance $i: CKAN search-index rebuild completed successfully."
            else
                echo "Instance $i: CKAN search-index rebuild failed. Restarting in 10 seconds..."
            fi
            sleep 5
        done
    ) &
done

wait  # Wait for all background processes to complete
