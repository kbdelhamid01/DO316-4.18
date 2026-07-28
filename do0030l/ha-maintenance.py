# Copyright (c) 2024 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
# * Dec 12 2024 Antonio Mari Romero <amari.romero@redhat.com>
#   - Refactor: Replace Ansible with rht-labs-ocpcli and rht-labs-ocpvirt
#   - New Exercise: Updated for OpenShift Virtualization 4.18

"""
Grading module for DO0030L ha-maintenance guided exercise.
This module either does start or finish for the ha-maintenance exercise.
"""

from labs.activities import GuidedExercise
import openshift as oc
from labs.ui.step import Step
from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
)
from rht_labs_ocpvirt.operator import (
    wait_for_bootsource_step,
)

from do0030l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from do0030l.prefunctions import prestart, prestart_virt, prefinish


class HaMaintenance(GuidedExercise):
    """
    Node Maintenance Guided Exercise for DO0030L
    This exercise demonstrates node maintenance operations for virtual machines
    in OpenShift Virtualization 4.18
    """

    __LAB__ = "ha-maintenance"

    def start(self):
        """
        Prepare the system for starting the lab
        """
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel9-helloworld")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create the vm1 virtual machine with eviction strategy
        with Step("Create the web servers VMs"):
            vm1 = create_vm_object_from_datasource(
                vmname="vm1",
                namespace=self.__LAB__,
                datasource="rhel9-helloworld",
            )
            oc.apply(vm1)

    def finish(self):
        """
        Perform post-lab cleanup
        """
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
