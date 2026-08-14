#!/bin/bash

# Set the threshold percentage (e.g., 60%)
THRESHOLD=80
EMAIL="bhavin.katabathuni@tib.eu"
PARTITION="/dev/sda2"
#WARNING_SIGN=

# Check current disk usage percentage
USAGE=$(df -h | grep $PARTITION | awk '{print $5}' | sed 's/%//g')

# If usage exceeds threshold, send an alert email
if [ "$USAGE" -gt "$THRESHOLD" ]; then
  echo "Disk space on $PARTITION is critically low. Usage is at ${USAGE}%." | mail -s "Disk Space Alert Prod Server: CKAN4Chem21" $EMAIL
fi
