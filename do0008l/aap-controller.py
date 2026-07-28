#
# Copyright (c) 2025 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
#   * Mon Jun 02 2025 Antonio Mari <amarirom@redhat.com>
#   - Fix finish script when student does not rename credential
#   * Mon Apr 07 2025 Ed Parenti <eparenti@redhat.com>
#   - code ready


from urllib3 import disable_warnings
from urllib3.exceptions import InsecureRequestWarning

# Import all the functions defined in the common.py module
from do0008l.common import functions
from do0008l.common.steps import delete_materials_step
from do0008l.common.config import MATERIALS_PATH, WORKDIR
# from do0008l.common.ocp import ocp_funcs

from labs import labconfig
from labs.activities import GuidedExercise
# from labs.common import labtools, userinterface
from labs.common.steps import copy_materials_step
# from labs.ui import Step, run_step

# from ocpcli.projects import create_project_step
from ocpcli.projects import delete_project_step
from ocpcli.health import wait_cluster_step

from labs.ui.steps.ansible import run_playbook_step

# Course SKU
SKU = labconfig.get_course_sku().upper()

# List of hosts involved in that module. Before doing anything,
# the module checks that they can be reached on the network
_targets = ["workstation"]

# Default namespace for the resources
NAMESPACE = "aap"

# List of operators used in the course
OPERATORS = functions.OPERATORS

# Disable certificate validation
disable_warnings(InsecureRequestWarning)

################################################################################


class AapController(GuidedExercise):
    __LAB__ = "aap-controller"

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
        copy_materials_step(MATERIALS_PATH, self.__LAB__, WORKDIR)
        run_playbook_step(
            self,
            step_message="Remove the AAP instance",
            playbook="openshift-aap/delete-openshift-aap-controller.yml",
        )
        run_playbook_step(
            self,
            step_message="Remove the AAP operator",
            playbook="openshift-aap/delete-openshift-aap.yml",
        )
        delete_project_step(NAMESPACE, True)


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
        run_playbook_step(
            self,
            step_message="Ensure that the AAP operator is installed",
            playbook="openshift-aap/install-openshift-aap.yaml",
        )
        run_playbook_step(
            self,
            step_message="Recreating an instance of AAP controller - it might take around 30 minutes",
            playbook="openshift-aap/create-openshift-aap-controller.yml",
        )
        run_playbook_step(
            self,
            step_message="Recreating controller resources created during the exercise",
            playbook="aap-controller/reset_controller_resources.yml",
        )
        delete_materials_step(WORKDIR, self.__LAB__)
