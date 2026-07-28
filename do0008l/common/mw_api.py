#!/bin/env python3

import requests
from do0008l.common.ocp.ocp_funcs import _verify_ssl


class mw_api(object):
    def __init__(self, api_url, user=None, password=None) -> None:
        self.mw_api = api_url
        self.user = user
        self.password = password
        self.sess = requests.Session()
        if self.user is not None:
            self.login()

    def get(self, params):
        resp = self.sess.get(url=self.mw_api, params=params, verify=_verify_ssl())
        return resp.json()

    def post(self, params, files=None):
        resp = self.sess.post(
            url=self.mw_api, data=params, files=files, verify=_verify_ssl()
        )
        return resp.json()

    def get_csrf(self):
        data = self.get(
            {"action": "query", "meta": "tokens", "type": "csrf", "format": "json"}
        )
        csrf = data["query"]["tokens"]["csrftoken"]

        data = self.post(
            {"action": "checktoken", "type": "csrf", "format": "json", "token": csrf}
        )

        if data["checktoken"]["result"] == "valid":
            return csrf
        else:
            return False

    def login(self):
        data = self.get(
            {"action": "query", "meta": "tokens", "type": "login", "format": "json"}
        )
        token = data["query"]["tokens"]["logintoken"]

        # Authent
        data = self.post(
            {
                "action": "clientlogin",
                "username": self.user,
                "password": self.password,
                "loginreturnurl": self.mw_api,
                "logintoken": token,
                "format": "json",
            }
        )

        if data["clientlogin"]["status"] != "PASS":
            raise Exception("Login failure")
