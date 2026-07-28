# Assisted by Cursor AI


from labs.activities import GuidedExercise


from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import delete_all_vms_step
# from labs.ui.step import Step

# import openshift as oc

from labs.ui.steps.ansible import run_playbook_step

from do0024l.prefunctions import prestart, prestart_virt, prefinish


class StorageMultiple(GuidedExercise):
    __LAB__ = "storage-multiple"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        # copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-mariadb")

        run_playbook_step(
            self,
            step_message="Prepare the 'utility' machine for the exercise",
            playbook="storage-multiple/start_cloudinit_script.yml",
        )

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
        run_playbook_step(
            self,
            step_message="Create the mariadb-server vm",
            playbook="storage-multiple/mariadb-server.yml",
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

        run_playbook_step(
            self,
            step_message="Clean up the 'utility' machine",
            playbook="storage-multiple/finish_cloudinit_script.yml",
        )

        # Delete the workdir
        # delete_workdir_step_simplified(self.__LAB__)
