from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from labs.ui import Step

from do0023l.prefunctions import prestart, prestart_virt, prefinish
from rht_labs_ocpvirt.operator import wait_for_bootsource_step, set_quickstart_menu
from do0023l.common.udn import (
    delete_cudn_step,
)
from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
    create_vm_object_from_datasource,
    wait_for_vm_status,
)
import openshift as oc


class NetworkCreateudn(GuidedExercise):
    __LAB__ = "network-createudn"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        set_quickstart_menu(user_name="admin", enabled=False)

        self._cleanup()

        wait_for_bootsource_step("rhel10-helloworld")
        wait_for_bootsource_step("rhel10-mariadb")

        create_project_step("createudn-dev")
        with Step("Create VM in createudn-dev namespace"):
            create_vm_object_from_datasource(
                "sakila-dev",
                namespace="createudn-dev",
                datasource="rhel10-helloworld",
                user="rhel",
                password="redhat",
            ).apply()
            wait_for_vm_status("sakila-dev", "createudn-dev", "Running", 1800)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        self._cleanup()

    def _cleanup(self):
        delete_all_vms_step()
        cudns = oc.selector("clusteruserdefinednetwork").objects()
        for cudn in cudns:
            delete_cudn_step(cudn.model.metadata.name)

        if _project_exists("createudn-web"):
            delete_project_step("createudn-web")
        if _project_exists("createudn-db"):
            delete_project_step("createudn-db")
        if _project_exists("createudn-dev"):
            delete_project_step("createudn-dev")
