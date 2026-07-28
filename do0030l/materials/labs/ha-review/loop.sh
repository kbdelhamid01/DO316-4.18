#!/bin/bash

while :
do
    curl -sI http://web-ha-review.apps.ocp4.example.com | grep "x-server-name"
    sleep 1
done
