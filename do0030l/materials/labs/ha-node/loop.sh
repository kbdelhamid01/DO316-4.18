#!/bin/bash

while :
do
    curl -sI http://www-web-ha-node.apps.ocp4.example.com | grep "x-server-name"
    sleep 1
done
