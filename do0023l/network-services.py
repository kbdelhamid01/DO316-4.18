# Assisted by Cursor AI


from labs.activities import GuidedExercise

from do0023l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource
from labs.ui.step import Step

from do0023l.prefunctions import prestart, prestart_virt, prefinish

import openshift as oc


class NetworkServices(GuidedExercise):
    __LAB__ = "network-services"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-helloworld")
        wait_for_bootsource_step("rhel9-mariadb")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("test"):
            delete_project_step("test")

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            with Step("Create the mariadb-server VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="mariadb-server",
                        namespace=self.__LAB__,
                        datasource="rhel9-mariadb",
                        user="developer",
                        password="developer",
                    )
                )
            with Step("Create the mariadb-client VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="mariadb-client",
                        namespace=self.__LAB__,
                        datasource="rhel9-helloworld",
                        user="developer",
                        password="developer",
                    )
                )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("test"):
            delete_project_step("test")
