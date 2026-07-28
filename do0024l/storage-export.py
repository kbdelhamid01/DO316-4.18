# Assisted by Cursor AI


from labs.activities import GuidedExercise


from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource, delete_all_vms_step
from labs.ui.step import Step

import openshift as oc

from do0024l.prefunctions import prestart, prestart_virt, prefinish


class StorageExport(GuidedExercise):
    __LAB__ = "storage-export"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        # copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel10-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("backup-vm"):
            delete_project_step("backup-vm")

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            with Step("Create the httpd-server vm"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="httpd-server",
                        namespace=self.__LAB__,
                        datasource="rhel10-helloworld",
                        user="developer",
                        password="developer",
                    )
                )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)
        delete_project_step("backup-vm")

        # Delete the workdir
        # delete_workdir_step_simplified(self.__LAB__)
