from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from do0028l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpvirt.operator import (
    wait_for_bootsource_step,
)

from do0028l.prefunctions import prestart, prestart_virt, prefinish


class ReplicatingCreate(GuidedExercise):
    __LAB__ = "replicating-create"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel9-mariadb")
        wait_for_bootsource_step("rhel9-helloworld")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
