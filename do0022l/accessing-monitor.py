# Copyright (c) 2025 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
# * Aug 27 2025 Andres Hernandez <andres.hernandez@redhat.com>
#   - Original code

"""
Grading module for DO0022L accessing-monitor guided exercise.
This module implements start and finish for the guided exercise.
"""

from labs.activities import GuidedExercise

# from labs.lab import LabError
from labs.ui.steps.ansible import run_playbook_step

from rht_labs_ocpcli.projects import create_project_step, delete_project_step
from rht_labs_ocpcli.auth import as_user

from .common import functions
from .prefunctions import prestart, prestart_virt, prefinish

# Course SKU
# SKU = labconfig.get_course_sku().upper()
SKU = "DO0022L"

# Name of the current lab
LAB = "accessing-monitor"

# Default namespace for the resources
NAMESPACE = LAB


class AccessingMonitor(GuidedExercise):
    """
    accessing-monitor GE script for DO0022L
    """

    __LAB__ = "accessing-monitor"

    def start(self):
        """
        Prepare the system for starting the lab
        """
        # Lab readiness checks
        functions.step_init_file(
            {
                "label": "Initialize logging",
                "fatal": True,
            }
        )
        run_playbook_step(
            self,
            step_message="Initialize 'known_hosts' file",
            playbook="playbooks/clean_known_hosts.yml",
            extra_vars={"ns": NAMESPACE},
        )

        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        # Update boot sources and wait until they are ready
        prestart_virt()

        delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)

        run_playbook_step(
            self,
            step_message="Creating exercise resources",
            playbook="playbooks/resource-create.yml",
            extra_vars={
                "resource_file": f"../{self.__LAB__}/files/resources.yaml",
            },
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_project_step(self.__LAB__)
