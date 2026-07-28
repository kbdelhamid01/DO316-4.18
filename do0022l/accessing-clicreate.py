# Assisted by Cursor AI


from labs.activities import GuidedExercise

from do0022l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpcli.projects import create_project_step, delete_project_step
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step

from do0022l.prefunctions import prestart, prestart_virt, prefinish


class AccessingClicreate(GuidedExercise):
    __LAB__ = "accessing-clicreate"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-mariadb")

        delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        delete_project_step(self.__LAB__)
