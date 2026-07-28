import pathlib
import textwrap

import gitlab
import requests
import logging

from labs.ui import Step
import time


CLASSROOM_GITLAB_HOST = "git.ocp4.example.com"
CLASSROOM_GITLAB_USER = "developer"
CLASSROOM_GITLAB_PASSWORD = "d3v3lop3r"
CLASSROOM_GITLAB_VERIFY = "/etc/ssl/certs/idm-ca.pem"


def configure_git_step(
    gitlab_host=CLASSROOM_GITLAB_HOST,
    gitlab_user=CLASSROOM_GITLAB_USER,
    gitlab_password=CLASSROOM_GITLAB_PASSWORD,
):
    with Step("Configuring GitLab for the developer user"):
        (pathlib.Path.home() / ".gitconfig").write_text(
            textwrap.dedent(
                """
                [user]
                    name = developer
                    email = developer@example.com
                [credential]
                    helper = store
                """
            ).lstrip()
        )

        (pathlib.Path.home() / ".git-credentials").write_text(
            textwrap.dedent(
                f"""
                https://{gitlab_user}:{gitlab_password}@{gitlab_host}
                """
            ).lstrip()
        )


class GitLab:
    def __init__(
        self,
        gitlab_host=CLASSROOM_GITLAB_HOST,
        gitlab_user=CLASSROOM_GITLAB_USER,
        gitlab_password=CLASSROOM_GITLAB_PASSWORD,
        verify=CLASSROOM_GITLAB_VERIFY,
    ):
        self.gitlab_host = gitlab_host
        self.gitlab_user = gitlab_user
        self.gitlab_password = gitlab_password
        self.verify = verify

    def get_gitlab_token(self):
        data = {
            "grant_type": "password",
            "username": self.gitlab_user,
            "password": self.gitlab_password,
        }

        return requests.post(
            f"https://{self.gitlab_host}/oauth/token",
            data=data,
            verify=self.verify,
        ).json()["access_token"]

    def delete_gitlab_repo_step(self, project):
        with Step(f"Removing the {project} GitLab repository"):
            self.delete_gitlab_repo(project)
            time.sleep(5)

    def delete_gitlab_repo(self, project):
        gitlab_token = self.get_gitlab_token()

        client = gitlab.Gitlab(
            f"https://{self.gitlab_host}",
            oauth_token=gitlab_token,
            ssl_verify=self.verify,
        )
        client.auth()

        for retry in range(3):
            try:
                projects = [p.path_with_namespace for p in client.projects.list()]

                if project not in projects:
                    return

                project = client.projects.get(project)
                client.projects.delete(project.id)
            except gitlab.exceptions.GitlabHttpError as e:
                logging.debug(f"Gitlab error: {e}")
                logging.debug(f"retrying ({retry})...")
                time.sleep(2)
                pass
            finally:
                break

    def create_gitlab_repo_step(self, project_name):
        with Step(f"Creating the {self.gitlab_user}/{project_name} GitLab repository"):
            self.create_gitlab_repo(project_name)

    def create_gitlab_repo(self, project_name):
        gitlab_token = self.get_gitlab_token()

        client = gitlab.Gitlab(
            f"https://{self.gitlab_host}",
            oauth_token=gitlab_token,
            ssl_verify=self.verify,
        )
        client.auth()

        for retry in range(3):
            try:
                projects = [p.path_with_namespace for p in client.projects.list()]
                project = f"{self.gitlab_user}/{project_name}"

                if project in projects:
                    return

                client.projects.create(
                    {
                        "name": project_name,
                        "visibility": "public",
                    }
                )
            except gitlab.exceptions.GitlabHttpError as e:
                logging.debug(f"Gitlab error: {e}")
                logging.debug(f"retrying ({retry})...")
                time.sleep(2)
                pass
            finally:
                break

    def create_gitlab_user_step(self, username, password):
        with Step(f"Creating {username} GitLab user"):
            self.create_gitlab_user(username, password)

    def create_gitlab_user(self, username, password):
        gitlab_token = self.get_gitlab_token()

        client = gitlab.Gitlab(
            f"https://{self.gitlab_host}",
            oauth_token=gitlab_token,
            ssl_verify=self.verify,
        )
        client.auth()

        users = client.users.list(search=username)
        if not users:
            user_data = {
                "email": f"{username}@example.com",
                "username": username,
                "name": username,
                "password": password,
            }
            client.users.create(user_data)
