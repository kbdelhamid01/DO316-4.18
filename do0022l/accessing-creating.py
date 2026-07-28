# Copyright (c) 2025 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
# * Aug 07 2025 Andres Hernandez <andres.hernandez@redhat.com>
#   - Original code

"""
Grading module for DO0022L accessing-creating guided exercise.
This module implements start and finish for the guided exercise.
"""

from labs.activities import GuidedExercise

from do0022l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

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
LAB = "accessing-creating"

# Default namespace for the resources
NAMESPACE = LAB


class AccessingCreating(GuidedExercise):
    """
    accessing-creating GE script for DO0022L
    """

    __LAB__ = "accessing-creating"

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

        # # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

    def finish(self):
        # try:
        # Call the pre-finish function for the lab
        prefinish()

        delete_project_step(self.__LAB__)

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)
