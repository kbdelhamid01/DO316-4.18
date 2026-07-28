from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

# from rht_labs_ocpcli.auth import as_user
# from rht_labs_ocpvirt.operator import wait_for_bootsource_step

# from rht_labs_ocpvirt.vm import create_vm_object_from_datasource
# from labs.ui.step import Step
from labs.ui.steps.ansible import run_playbook_step
import do0026l.common.nmstate as nm
# import openshift as oc

from do0026l.prefunctions import prestart, prestart_virt, prefinish


class MigrateMtv(GuidedExercise):
    __LAB__ = "migrate-mtv"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        # copy_materials_step_simplified(self.__LAB__)

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Add the OVA image to the utility machine
        run_playbook_step(
            self,
            step_message="Prepare the 'utility' machine for the exercise",
            playbook="migrate-mtv/add_ova_image.yml",
        )

        # Remove the MTV operator
        run_playbook_step(
            self,
            step_message="Delete the MTV operator",
            playbook="migrate-mtv/delete-mtv.yml",
        )

        # Configuring node networking
        run_playbook_step(
            self,
            step_message="Configuring node networking",
            playbook="migrate-mtv/add-br0-bridge.yml",
        )

        # Configure the additional VM network
        run_playbook_step(
            self,
            step_message="Configuring the additional VM network",
            playbook="migrate-mtv/add_net.yml",
        )
        # Delete the project
        if _project_exists("vms-import"):
            delete_project_step("vms-import")

        create_project_step("vms-import")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Remove OVA image from the utility machine
        run_playbook_step(
            self,
            step_message="Remove OVA image from the utility machine",
            playbook="migrate-mtv/remove_ova_image.yml",
        )

        # Delete the project
        delete_project_step("vms-import")

        # Delete MTV import resources
        run_playbook_step(
            self,
            step_message="Delete MTV import resources",
            playbook="migrate-mtv/remove_import.yml",
        )

        # Remove the MTV operator
        run_playbook_step(
            self,
            step_message="Delete the MTV operator",
            playbook="migrate-mtv/delete-mtv.yml",
        )

        # Remove additional VM network
        run_playbook_step(
            self,
            step_message="Remove additional VM network",
            playbook="migrate-mtv/remove_net.yml",
        )

        # Configuring node networking
        run_playbook_step(
            self,
            step_message="Configuring node networking",
            playbook="migrate-mtv/remove-br0-nns.yml",
        )

        # Delete the workdir
        # delete_workdir_step_simplified(self.__LAB__)
