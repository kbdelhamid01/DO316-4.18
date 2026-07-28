"""
DO0022L common.py

Imported from DO316-4.16
"""

# FIXME: C0302: Too many lines in module (.../1000) (too-many-lines)

# FIXME: UserWarning: pkg_resources is deprecated as an API.
# See https://setuptools.pypa.io/en/latest/pkg_resources.html
# The pkg_resources package is slated for removal as early as 2025-11-30.
# Refrain from using this package or pin to setuptools<81
# https://importlib-resources.readthedocs.io/en/latest/migration.html

# FIXME: ImportError: cannot import name 'labconfig' from 'labs'

# import importlib
import logging
import os

# import pkg_resources

# from .common import git_funcs

# from requests.models import Response
# from urllib3.exceptions import InsecureRequestWarning
# from urllib3 import disable_warnings

# from labs import labconfig
# from labs.lab import LabError

# from ocp import api
from labs.ui import Step

# from openshift.dynamic import DynamicClient


# SKU = labconfig.get_course_sku().upper()
SKU = "DO0022L"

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


###############################################################################
# NOTE:
# - The unused Python functions were commented, and then removed after
#   verifying that we no longer use them.
# - These tasks are deprecated or replaced with equivalent in the
#   'rht-labs-ocpcli' library and won't be ported

# Resource tasks
# - resource_get(oc_client, api_version, kind, name, namespace)
# - resource_exists(oc_client, api_version, kind, name, namespace)
#
# Start tasks
# - start_ping_api(item):
# - start_check_api(item):
# - start_check_cluster_ready(item):


###############################################################################
# Misc tasks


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
    # FIXME: Catching too general exception Exception W0718:broad-exception-caught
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
