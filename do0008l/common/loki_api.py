#!/bin/env python3

import requests
from do0008l.common.ocp.ocp_funcs import _verify_ssl
import time


class loki_api(object):
    def __init__(self, loki_endpoint: str, auth_token: str) -> None:
        """
        :param loki_endpoint: Loki endpoint hostname, without URL scheme. ex.: loki.example.com
        :param auth_token: Authentication token.
        """
        self.endpoint = f"https://{loki_endpoint}/api/logs/v1"
        self.sess = requests.Session()
        self.sess.headers.update(
            {
                "Authorization": None,
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )
        self.sess.verify = _verify_ssl()
        self.set_token(auth_token)

    def set_token(self, token):
        self.sess.headers["Authorization"] = f"Bearer {token}"

    def query(self, log_type: str, logql: str, limit: int = 5, since: int = None):
        """
        Query Loki with LogQL.
        :param log_type: Log type to query. Can be "application", "infrastructure" or "audit".
        :param logql: LogQL query. Must contains "| json" to be formatted in json.
        :param limit: Limit the results. Default to 5.
        :param since: Limit logs to the last x seconds.
        """

        if since:
            return self.query_range(
                log_type, logql, start=time.time() - since, limit=limit
            )

        api_url = f"{self.endpoint}/{log_type}/loki/api/v1/query"
        params = {
            "query": logql,
            "limit": limit,
            "direction": "BACKWARD",  # most recent log is first
        }

        resp = self.sess.get(url=api_url, params=params)
        if resp.status_code == 200:
            return resp.json()
        else:
            return False

    def query_range(
        self, log_type: str, logql: str, start: int, end: int = None, limit: int = 5
    ):
        api_url = f"{self.endpoint}/{log_type}/loki/api/v1/query_range"
        params = {
            "query": logql,
            "limit": limit,
            "direction": "BACKWARD",  # most recent log is first
            "start": start,
        }
        if end:
            params["end"] = end

        resp = self.sess.get(url=api_url, params=params)
        if resp.status_code == 200:
            return resp.json()
        else:
            return False
