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


class NetworkExternal(GuidedExercise):
    __LAB__ = "network-external"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            with Step("Create the hello-web VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="hello-web",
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
