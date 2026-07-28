#!/bin/bash
> /tmp/cookie-jar
while :
do
    curl -b /tmp/cookie-jar -c /tmp/cookie-jar -sI https://hello-ha-loadbalance.apps.ocp4.example.com | grep "x-server-name"
    sleep 1
done
