"""
DO336 common.py
"""

# FIXME: C0302: Too many lines in module (.../1000) (too-many-lines)

# import importlib
import json
import logging
import os
import pkg_resources
# import requests
import subprocess
# import sys
import time
import shutil
# from do0008l.common import git_funcs
from git import Repo

# from requests.models import Response
# from urllib3.exceptions import InsecureRequestWarning
# from urllib3 import disable_warnings

from labs import labconfig
from labs.lab import LabError
from labs.common import labtools
# from labs.common import userinterface
from labs.ui import Step
# from labs.ui import run_step

# from ocp import api, utils
# from ocp.utils import OpenShift

# from openshift.dynamic import DynamicClient
# from openshift.dynamic.exceptions import (
#     NotFoundError,
#     ResourceNotFoundError,
#     ForbiddenError,
#     InternalServerError,
# )
# from kubernetes.client.exceptions import ApiException


SKU = labconfig.get_course_sku().upper()

STUDENT_HOME_DIR = os.getenv("HOME", "/home/student")

ANSIBLE_LOG = "/tmp/log/labs/.ansible.log"

REQUEST_TIMEOUT = 10

# Get the OCP host and port from environment variables
OCP_API = {
    "user": os.environ.get("OCP_USER", "admin"),
    "password": os.environ.get("OCP_PASSWORD", "redhatocp"),
    "host": os.environ.get("OCP_HOST", "api.ocp4.example.com"),
    "port": os.environ.get("OCP_PORT", "6443"),
}

MARKETPLACE_NAMESPACE = "openshift-marketplace"
CATALOGSOURCE_NAME = "gls-catalog-cs"

# List of operators used in the course
OPERATORS = {
    "virt": {
        "name": "OpenShift Virtualization",
        "namespace": "openshift-cnv",
        "directory": "openshift-virtualization",
    },
    "mtv": {
        "name": "Migration Toolkit for Virtualization",
        "namespace": "openshift-mtv",
        "directory": "openshift-mtv",
    },
    "nmstate": {
        "name": "NMstate",
        "namespace": "openshift-nmstate",
        "directory": "openshift-nmstate",
    },
    "aap": {
        "name": "Ansible Automation Platform",
        "namespace": "aap",
        "directory": "openshift-aap",
    },
}

# NOTE: Get this list again if operators change and comment the 2nd item if any
# "foo": "bar",  # "baz",
# 	oc get packagemanifests -o jsonpath='{range .items[*]}"{.metadata.name}": \
#   {range .status.channels[*]}"{.currentCSV}",{"\t"}{end}{"\n"}{end}' | sort

OPERATOR_CSV = {
    "ansible-automation-platform-operator": "aap-operator.v2.6.0-0.1768951413",
    "kubernetes-nmstate-operator": "kubernetes-nmstate-operator.4.18.0-202504021503",
    "kubevirt-hyperconverged": "kubevirt-hyperconverged-operator.v4.18.11",
    "metallb-operator": "metallb-operator.v4.18.0-202601302238",
    "mtv-operator": "mtv-operator.v2.9.3",
}


def step_init_file(item: dict) -> Step:
    """
    Step wrapper for init_file()
    """
    with Step(item.get("label"), fatal=True) as step:
        if not init_file(item.get("file", ANSIBLE_LOG)):
            step.add_error("Could not initialize file")
    return step


def init_file(path: str = ANSIBLE_LOG) -> bool:
    """
    Truncate a file
    """
    ret = None
    try:
        with open(path, "w", encoding="utf-8") as file:
            file.truncate(0)
            file.close()
        ret = True
    except Exception as e:
        exception_name = e.__class__.__name__
        logging.debug(
            {
                "name": exception_name,
                "message": str(e),
            }
        )
        ret = False
        # raise LabError(msg)
    return ret


def step_check_home_dir(item: dict) -> Step:
    """
    Step wrapper for check_home_dir()
    """
    with Step(item.get("label"), fatal=True) as step:
        item = check_home_dir(item)
        if item["failed"]:
            messages = []
            for msg in item["msgs"]:
                messages.append(msg["text"])
            step.add_errors(messages)
    return step


def check_home_dir(item: dict) -> dict:
    """
    Check if the lab script is running from the HOME directory or not
    """
    logging.debug("check_home_dir()")
    current_dir = os.getcwd()
    desired_dir = STUDENT_HOME_DIR
    item["failed"] = None
    item["msgs"] = []
    logging.debug("CWD: {%s}", current_dir)
    logging.debug("DIR: {%s}", desired_dir)
    if current_dir == desired_dir:
        msg = "Lab script is running from the HOME directory"
        logging.info(["PASS", msg])
        item["failed"] = False
    else:
        msg = "Lab script is NOT running from the HOME directory"
        logging.info(["FAIL", f"{msg} ({current_dir})"])
        item["failed"] = True
        item["msgs"].append({"text": str(msg)})
        msg = "Please change to the HOME directory before executing the lab command"
        item["msgs"].append({"text": str(msg)})
        logging.debug(str(item["msgs"]))
        # raise LabError(msg)
    return item


def step_run_playbook(item: dict) -> Step:
    """
    Step wrapper for run_playbook()
    """
    with Step(item.get("label"), fatal=True) as step:
        item = run_playbook(item)
        if item["failed"]:
            messages = []
            for msg in item["msgs"]:
                messages.append(msg["text"])
            step.add_errors(messages)
    return step


def run_playbook(item: dict) -> bool:
    """
    Run an ansible playbook via a shell script
    """
    logging.debug("run_playbook()")

    playbook = item.get("playbook", None)
    extra_vars = item.get("vars", {})

    # We use a ".." dir because common.py was moved to common/functions,py
    # abspath() / realpath() is used to resolve the path and remove ".."
    playbook_path = os.path.realpath(
        os.path.join(
            pkg_resources.resource_filename(__name__, os.path.join("..", playbook))
        )
    )
    ansible_dir = os.path.realpath(
        pkg_resources.resource_filename(__name__, os.path.join("..", "ansible"))
    )
    command = os.path.realpath(
        os.path.join(
            pkg_resources.resource_filename(__name__, os.path.join("..", "scripts")),
            "run_playbook.sh",
        )
    )

    logging.debug([f"playbook: '{playbook}'"])
    logging.debug([f"playbook_path: '{playbook_path}'"])
    logging.debug([f"command: '{command}'"])

    cwd = ansible_dir
    env = os.environ.copy()
    env["PAGER"] = "cat"
    env["TERM"] = "linux"
    env["NO_COLOR"] = "1"
    env["NO_PROMPT"] = "1"

    try:
        if playbook is None:
            raise LabError("Playbook is 'None'")
        if not os.path.isfile(playbook_path):
            raise LabError("Playbook does not exist")

        logging.info([f"Run the playbook via subprocess: '{playbook}'"])
        logging.info([f"CWD: '{cwd}'"])
        time.sleep(1)
        subprocess_args = [
            command,
            playbook_path,
        ]

        if isinstance(extra_vars, dict):
            # Convert to minified JSON and pass as extra argument
            extra_vars = json.dumps(extra_vars, indent=None, separators=(",", ":"))
            subprocess_args.append(extra_vars)
            logging.info([f"extra-vars: '{extra_vars}'"])

        result = subprocess.run(
            subprocess_args,
            shell=False,
            cwd=cwd,
            env=env,
            capture_output=True,
            input=None,
            stdin=subprocess.DEVNULL,
            # stdout=subprocess.PIPE,
            # stderr=subprocess.PIPE,
            timeout=3600,
            check=True,
            encoding=None,
            errors=None,
            text=True,
        )
        logging.info([f"RETURN: '{result.returncode}'"])
        logging.debug([f"STDOUT: '{result.stdout}'"])
        logging.debug([f"STDERR: '{result.stderr}'"])
        if result.returncode == 0:
            item["failed"] = False
        else:
            item["failed"] = True
    except subprocess.CalledProcessError as cpe:
        item["failed"] = True
        logging.info([f"RETURN: '{cpe.returncode}'"])
        logging.debug([f"STDOUT: '{cpe.stdout}'"])
        logging.debug([f"STDERR: '{cpe.stderr}'"])
        item["msgs"] = [{"text": "The ansible playbook failed execution"}]
    except Exception as e:
        exception_name = e.__class__.__name__
        item["failed"] = True
        item["msgs"] = [{"text": "Exception raised while running script"}]
        item["exception"] = {
            "name": exception_name,
            "message": str(e),
        }
        logging.debug(str(item["msgs"]))
        logging.debug(str(item["exception"]))
        # raise LabError(msg)
    return item


def step_copy_lab_files(lab_name: str) -> Step:
    """
    Step wrapper for labtools.copy_lab_files()
    """
    with Step("Copying exercise content", fatal=True) as step:
        result = lab_name
        logging.debug(str(result))
        if result["failed"]:
            step.add_error("Could not copy lab files")
    return step


def step_delete_workdir(lab_name: str) -> Step:
    """
    Step wrapper for labtools.delete_workdir()
    """
    with Step("Remove exercise files", fatal=True) as step:
        result = labtools.delete_workdir(lab_name)
        logging.debug(str(result))
        if result["failed"]:
            step.add_error("Could not delete materials directories")
    return step


def step_initialize_git_repo(lab_name: str, gitlab_project: str) -> Step:
    """
    Add files to a GitLab repository
    """
    logging.debug("step_initialize_git_repo()")
    msg = f"Add files to the '{gitlab_project}' GitLab repository from '{lab_name}'"
    with Step(msg) as step:
        # We use a ".." dir because common.py was moved to common/functions,py
        # abspath() / realpath() is used to resolve the path and remove ".."
        resources_dir = os.path.realpath(
            pkg_resources.resource_filename(__name__, os.path.join("..", "resources"))
        )
        command = os.path.realpath(
            os.path.join(
                pkg_resources.resource_filename(
                    __name__, os.path.join("..", "scripts")
                ),
                "git-repo.sh",
            )
        )

        logging.debug([f"command: '{command}'"])

        cwd = resources_dir
        env = os.environ.copy()
        env["PAGER"] = "cat"
        env["TERM"] = "linux"
        env["NO_COLOR"] = "1"
        env["NO_PROMPT"] = "1"

        try:
            if not lab_name:
                raise LabError("lab_name is 'None'")
            if not gitlab_project:
                raise LabError("gitlab_project is 'None'")

            logging.info([msg])
            logging.info([f"CWD: '{cwd}'"])
            time.sleep(1)
            subprocess_args = [
                command,
                lab_name,
                gitlab_project,
            ]

            result = subprocess.run(
                subprocess_args,
                shell=False,
                cwd=cwd,
                env=env,
                capture_output=True,
                input=None,
                stdin=subprocess.DEVNULL,
                # stdout=subprocess.PIPE,
                # stderr=subprocess.PIPE,
                timeout=3600,
                check=True,
                encoding=None,
                errors=None,
                text=True,
            )
            logging.info([f"RETURN: '{result.returncode}'"])
            logging.debug([f"STDOUT: '{result.stdout}'"])
            logging.debug([f"STDERR: '{result.stderr}'"])
            if result.returncode == 0:
                step.success()
            else:
                step.fail()
        except subprocess.CalledProcessError as cpe:
            logging.info([f"RETURN: '{cpe.returncode}'"])
            logging.debug([f"STDOUT: '{cpe.stdout}'"])
            logging.debug([f"STDERR: '{cpe.stderr}'"])
            msgs = [{"text": "The ansible playbook failed execution"}]
            step.add_errors(msgs)
            step.fail()
        except Exception as e:
            exception_name = e.__class__.__name__
            msgs = [{"text": "Exception raised while running script"}]
            exception = {
                "name": exception_name,
                "message": str(e),
            }
            for item in [msgs, exception]:
                logging.debug(str(item))
                step.add_errors(item)
            step.fail()
            # raise LabError(msgs)
        return step


def add_files_repo_step(
    gitlab_project: str, gitlab_username: str, gitlab_host: str, lab_name: str
) -> Step:
    """
    Add files to a GitLab repository
    """
    # FIXME: CDEV-8818 migrate-rhv
    #   This function grabs files from 'do0008l/materials/resources/LAB_NAME/GITLAB_PROJECT'
    #   The correct directory 'do0008l/resources/LAB_NAME/GITLAB_PROJECT'
    #   The 'materials/labs' and 'materials/solutions' directories are copied to '~/SKU/labs' and '~/SKU/solutions'
    #   and the 'resources/LAB_NAME' are kept "hidden" in the VENV
    #   This currently affects the 'migrate-rhv' GE only
    with Step(f"Add files to the {gitlab_project} GitLab repository") as step:
        GITLAB_NAMESPACE = gitlab_username
        GITLAB_NAMESPACE_PROJECT = f"{GITLAB_NAMESPACE}/{gitlab_project}"
        GITLAB_REMOTE_PROJECT = f"https://{gitlab_host}/{GITLAB_NAMESPACE_PROJECT}.git"
        HOME = os.environ.get("HOME", "/home/student")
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
