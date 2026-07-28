#!/bin/bash
useradd -G wheel developer
echo developer | passwd --stdin developer
curl -o /root/dbmove.sh http://utility.lab.example.com:8080/dbmove.sh
chgrp wheel /root/dbmove.sh
chmod 770 /root/dbmove.sh
systemctl stop mariadb
mkfs.xfs /dev/vdc
mount /dev/vdc /mnt
chown mysql:mysql /mnt
cp -a /var/lib/mysql/* /mnt
umount /mnt
rm -rf /var/lib/mysql/*
UUID=$(lsblk -o UUID --nodeps --noheadings --raw "/dev/vdc")
echo "UUID=${UUID} /var/lib/mysql xfs defaults 0 2" >> /etc/fstab
mount /var/lib/mysql
restorecon -rF /var/lib/mysql
systemctl start mariadb
