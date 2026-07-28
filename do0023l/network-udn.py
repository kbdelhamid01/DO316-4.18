from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    delete_project_step,
    _project_exists,
)

from do0023l.prefunctions import prestart, prestart_virt, prefinish
from rht_labs_ocpvirt.operator import set_quickstart_menu, wait_for_bootsource_step
from do0023l.common.udn import (
    create_udn_namespace_step,
    create_udn_step,
    delete_udn_step,
)
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    wait_for_vm_status,
    delete_vm_step,
)
from labs.ui import Step


class NetworkUdn(GuidedExercise):
    __LAB__ = "network-udn"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        set_quickstart_menu(user_name="developer", enabled=False)

        create_udn_namespace_step(self.__LAB__, owner="developer")

        if _project_exists("another-udn"):
            delete_project_step("another-udn")

        create_udn_namespace_step("another-udn", owner="developer")
        create_udn_step("another-udn", subnet="10.0.0.32/27")

        wait_for_bootsource_step("rhel10-helloworld")
        with Step("Create VM in another-udn namespace"):
            create_vm_object_from_datasource(
                "hello-isolated",
                namespace="another-udn",
                datasource="rhel10-helloworld",
            ).apply()
            wait_for_vm_status("hello-isolated", "another-udn", "Running", 1800)

        # import_ssh_key(project=self.__LAB__, secret_name="lab-ssh-key")
        # create_udn_step(self.__LAB__, "udn-1", subnet="192.168.0.0/24")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        if _project_exists(self.__LAB__):
            delete_vm_step("hello-udn", self.__LAB__)
            delete_udn_step(self.__LAB__, "primary-udn")
            delete_project_step(self.__LAB__)

        if _project_exists("another-udn"):
            delete_vm_step("hello-isolated", "another-udn")
            delete_udn_step("another-udn", "primary-udn")
            delete_project_step("another-udn")
