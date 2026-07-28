from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from do0029l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from labs.ui.steps.ansible import run_playbook_step
import do0029l.common.nmstate as nm

from rht_labs_ocpvirt.operator import (
    wait_for_bootsource_step,
)

from do0029l.prefunctions import prestart, prestart_virt, prefinish


class SchedulingMigrate(GuidedExercise):
    __LAB__ = "scheduling-migrate"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel9-helloworld")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Configuring node networking
        run_playbook_step(
            self,
            step_message="Configuring node networking",
            playbook="scheduling-migrate/add-br0-bridge.yml",
        )
        # Configure the additional VM network
        run_playbook_step(
            self,
            step_message="Configuring the additional VM network",
            playbook="scheduling-migrate/add_net.yml",
        )

        # Configuring NFS storage class defaults
        run_playbook_step(
            self,
            step_message="Configuring NFS storage class defaults",
            playbook="scheduling-migrate/nfs-storage-configure.yml",
        )

        # Create rhel9-helloworld VM
        run_playbook_step(
            self,
            step_message="Creating rhel9-helloworld VM",
            playbook="scheduling-migrate/rhel9-helloworld-vm.yml",
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Clean up the project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Remove additional VM network
        run_playbook_step(
            self,
            step_message="Remove additional VM network",
            playbook="scheduling-migrate/remove_net.yml",
        )

        # Configuring node networking
        run_playbook_step(
            self,
            step_message="Configuring node networking",
            playbook="scheduling-migrate/remove-br0-nns.yml",
        )

        # Revert NFS storage class defaults
        run_playbook_step(
            self,
            step_message="Revert NFS storage class defaults",
            playbook="scheduling-migrate/nfs-storage-revert.yml",
        )
