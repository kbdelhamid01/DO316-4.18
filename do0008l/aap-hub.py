#
# Copyright (c) 2024 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
#   * Tue Mar 11 2025 Antonio Mari <amarirom@redhat.com>
#   - start code


from urllib3 import disable_warnings
from urllib3.exceptions import InsecureRequestWarning

# Import all the functions defined in the common.py module
from do0008l.common import functions
from do0008l.common.steps import delete_materials_step
from do0008l.common import git_funcs

import os
import shutil
import pkg_resources
import logging
import subprocess
from git import Repo

from .common.config import MATERIALS_PATH, WORKDIR

from labs import labconfig
from labs.activities import GuidedExercise
# from labs.common import labtools, userinterface
from labs.common.steps import copy_materials_step
from labs.ui import Step
# from labs.ui import run_step

# from ocpcli.projects import create_project_step
from ocpcli.projects import delete_project_step
from ocpcli.health import wait_cluster_step

from labs.ui.steps.ansible import run_playbook_step

# Course SKU
SKU = labconfig.get_course_sku().upper()

# List of hosts involved in that module. Before doing anything,
# the module checks that they can be reached on the network
_targets = ["utility"]

# Default namespace for the resources
NAMESPACE = "aap-hub"

# List of operators used in the course
OPERATORS = functions.OPERATORS

# Disable certificate validation
disable_warnings(InsecureRequestWarning)

# Variables needed for Gitlab functions
gitlab_classroom_host = "git.ocp4.example.com"
gitlab_dev_user = "developer"
gitlab_dev_password = "d3v3lop3r"
gitlab_dev_project = "hello-world"
gitlab_root_user = "root"
gitlab_root_pass = "R3dH0tGitl0b"
lab_name = "aap-hub"

################################################################################


class MigrateRhv(GuidedExercise):
    __LAB__ = "aap-hub"

    def start(self):
        functions.step_check_home_dir(
            {
                "label": "Checking working directory",
                "fatal": True,
            }
        )
        functions.step_init_file(
            {
                "label": "Initialize logging",
                "fatal": True,
            }
        )
        run_playbook_step(
            self,
            step_message="Initialize 'known_hosts' file",
            playbook="playbooks/clean_known_hosts.yaml",
        )
        wait_cluster_step()
        run_playbook_step(
            self,
            step_message="Checking CatalogSource",
            playbook="playbooks/check-catalog-source.yaml",
        )
        run_playbook_step(
            self,
            step_message="Configuring storage class settings",
            playbook="playbooks/set-default-sc.yml",
        )
        for operator in ["aap"]:
            run_playbook_step(
                self,
                step_message=f"Installing the '{OPERATORS[operator]['name']}' operator",
                playbook=f"{OPERATORS[operator]['directory']}/install-openshift-{operator}.yaml",
            )
        # Create GitLab Repo
        copy_materials_step(MATERIALS_PATH, self.__LAB__, WORKDIR)
        git_funcs.configure_git_step()
        git_funcs.GitLab().delete_gitlab_repo_step(
            f"{gitlab_dev_user}/{gitlab_dev_project}"
        )
        git_funcs.GitLab().create_gitlab_repo_step(gitlab_dev_project)
        add_files_repo_step(gitlab_dev_project, gitlab_dev_user, gitlab_classroom_host)
        run_playbook_step(
            self,
            step_message="Download the ovirt collection and the automation execution environment",
            playbook="aap-hub/download_remove_hub_resources.yml",
            extra_vars={"mode": "add"},
        )
        run_playbook_step(
            self,
            step_message="Recreating an instance of AAP controller - it might take around 30 minutes",
            playbook="openshift-aap/create-openshift-aap-controller.yml",
        )
        run_playbook_step(
            self,
            step_message="Creating AAP resources needed for the exercise",
            playbook="aap-hub/start.yml",
        )
        delete_project_step(NAMESPACE, True)
        copy_materials_step(MATERIALS_PATH, self.__LAB__, WORKDIR)

    def finish(self):
        functions.step_check_home_dir(
            {
                "label": "Checking working directory",
                "fatal": True,
            }
        )
        run_playbook_step(
            self,
            step_message="Initialize 'known_hosts' file",
            playbook="playbooks/clean_known_hosts.yaml",
        )
        wait_cluster_step()
        delete_project_step(NAMESPACE, True)
        git_funcs.GitLab().delete_gitlab_repo_step(
            f"{gitlab_dev_user}/{gitlab_dev_project}"
        )
        run_playbook_step(
            self,
            step_message="Removing AAP resources created during the exercise",
            playbook="aap-hub/finish.yml",
        )
        run_playbook_step(
            self,
            step_message="Remove the controller resources created by the student",
            playbook="aap-hub/remove_controller_resources.yml",
            extra_vars={"mode": "remove"},
        )
        run_playbook_step(
            self,
            step_message="Remove the downloaded files from the workstation",
            playbook="aap-hub/download_remove_hub_resources.yml",
            extra_vars={"mode": "remove"},
        )
        remove_podman_images_step()
        delete_project_step(NAMESPACE, True)
        delete_materials_step(WORKDIR, self.__LAB__)


def remove_podman_images_step():
    hub_registry = "aap-hub-aap.apps.ocp4.example.com"
    image_name = "ansible-automation-platform-26/ee-supported-rhel9"
    images = [
        f"registry.redhat.io/{image_name}",
        f"{hub_registry}/{image_name}",
    ]
    with Step("Remove podman images from workstation") as step:
        for image in images:
            try:
                result = subprocess.run(
                    ["podman", "rmi", "--force", image],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=False,
                    universal_newlines=True,
                )
                logging.debug(
                    f"podman rmi {image!r} exited with code {result.returncode}"
                )
            except Exception as e:
                return step.add_error(str(e.__class__.__name__))


def add_files_repo_step(gitlab_project, gitlab_username, gitlab_host):
    with Step(f"Add files to the {gitlab_project} GitLab repository") as step:
        GITLAB_NAMESPACE = gitlab_username
        GITLAB_NAMESPACE_PROJECT = f"{GITLAB_NAMESPACE}/{gitlab_project}"
        GITLAB_REMOTE_PROJECT = f"https://{gitlab_host}/{GITLAB_NAMESPACE_PROJECT}.git"
        HOME = os.environ.get("HOME", "/home/student")
        SKU = labconfig.get_course_sku().upper()
        lab_dir = os.path.join(HOME, SKU, "labs", lab_name, gitlab_project)
        if os.path.isdir(lab_dir):
            shutil.rmtree(lab_dir)
        repo = Repo.clone_from(GITLAB_REMOTE_PROJECT, lab_dir)

        specified_dir = "resources"
        files_dir = os.path.join(
            pkg_resources.resource_filename(__name__, "materials"),
            specified_dir,
            lab_name,
            gitlab_project,
        )
        destination_dir = os.path.join(HOME, SKU, "labs", lab_name)
        commands = [
            # Copy the Git repository files
            [
                "cp",
                "-rv",
                os.path.join(files_dir),
                os.path.join(destination_dir),
            ],
        ]

        try:
            for command in commands:
                logging.debug(str(command))
                subprocess.run(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    shell=False,
                    check=True,
                    universal_newlines=True,
                )
        except Exception as e:
            exception_name = e.__class__.__name__
            return step.add_error(str(exception_name))

        repo.git.add(all=True)
        repo.index.commit("First commit")
        repo.git.push("--set-upstream", repo.remote().name, "main")
