#!/bin/bash

while :
do
    curl -sI https://hello-ha-loadbalance.apps.ocp4.example.com | grep "x-server-name"
    sleep 1
done
