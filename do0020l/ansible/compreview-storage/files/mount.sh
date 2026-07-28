#!/bin/bash
# Mount the pre-populated PVC device persistently
mkdir -p /var/www/html
mount /dev/vda /var/www/html
echo "Mounted /dev/vda to /var/www/html"

# Get UUID for persistent mounting
UUID=$(lsblk -o UUID --nodeps --noheadings --raw /dev/vda)
if [ -n "$UUID" ]; then
    # Add to fstab if not already present
    if ! grep -q "$UUID" /etc/fstab; then
        echo "UUID=$UUID /var/www/html ext4 defaults 0 2" >> /etc/fstab
        echo "Added mount to /etc/fstab"
    fi
    # Reload systemd daemon
    systemctl daemon-reload
    echo "Systemd daemon reloaded"
fi
