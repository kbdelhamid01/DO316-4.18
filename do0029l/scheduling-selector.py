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

from rht_labs_ocpvirt.operator import (
    wait_for_bootsource_step,
)

from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
)

from labs.ui.step import Step

import openshift as oc

from do0029l.prefunctions import prestart, prestart_virt, prefinish


class SchedulingSelector(GuidedExercise):
    __LAB__ = "scheduling-selector"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel10")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create the server1 VM based on rhel10
        with Step("Create the server1 VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="server1",
                namespace=self.__LAB__,
                datasource="rhel10",
                user="developer",
                password="developer",
            )
            # Set the run strategy to RerunOnFailure
            vm_obj.model.spec.runStrategy = "RerunOnFailure"

            # Add the app=web label to the VM template
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "web"

            oc.apply(vm_obj)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Remove workloads=production label from master01 and master02 nodes
        with Step("Remove workloads=production label from master01 node"):
            try:
                oc.selector("node/master01").label({"workloads": None})
            except Exception:
                # Don't fail if label doesn't exist or node doesn't exist
                pass

        with Step("Remove workloads=production label from master02 node"):
            try:
                oc.selector("node/master02").label({"workloads": None})
            except Exception:
                # Don't fail if label doesn't exist or node doesn't exist
                pass

        # Remove key=gpu:NoSchedule taint from master01 and master02 nodes if it exists
        with Step("Remove key=gpu:NoSchedule taint from master01 node"):
            try:
                oc.invoke("adm", ["taint", "node", "master01", "key=gpu:NoSchedule-"])
            except Exception:
                # Don't fail if taint doesn't exist or node doesn't exist
                pass

        with Step("Remove key=gpu:NoSchedule taint from master02 node"):
            try:
                oc.invoke("adm", ["taint", "node", "master02", "key=gpu:NoSchedule-"])
            except Exception:
                # Don't fail if taint doesn't exist or node doesn't exist
                pass

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Clean up the project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
