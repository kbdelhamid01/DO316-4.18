#!/bin/bash

while :
do
    curl -sI https://www-ha-probe.apps.ocp4.example.com | grep "x-server-name"
    sleep 1
done
