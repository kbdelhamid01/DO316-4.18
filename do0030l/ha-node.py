from labs.activities import GuidedExercise

from labs.ui import Step
import openshift as oc

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
)

from rht_labs_ocpvirt.operator import (
    wait_for_bootsource_step,
)

from rht_labs_ocpcli.services import expose_service_step

from do0030l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from do0030l.common.service import (
    create_service_object_from_template,
)

from do0030l.prefunctions import prestart, prestart_virt, prefinish


class HaNode(GuidedExercise):
    __LAB__ = "ha-node"

    def start(self):
        """Start script for ha-node lab"""

        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel10-helloworld")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Drain and uncordon master03 node
        self._drain_and_uncordon_master03()

        # Create web1 VM with LiveMigrate eviction strategy
        self._create_vm_with_eviction_strategy("web1", "LiveMigrate")

        # Create web2 VM with LiveMigrate eviction strategy
        self._create_vm_with_eviction_strategy("web2", "LiveMigrate")

        # Create service and route
        self._create_service_and_route()

    def finish(self):
        """Finish script for ha-node lab"""

        # Call the pre-finish function for the lab
        prefinish()

        # Remove all VMs
        delete_all_vms_step()

        # Delete lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Delete the project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

    def _create_vm_with_eviction_strategy(self, vm_name: str, eviction_strategy: str):
        """Create a VM with specified eviction strategy"""
        with Step(f"Creating the {vm_name} VM"):
            # Create VM object from datasource
            vm_obj = create_vm_object_from_datasource(
                vmname=vm_name,
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )

            # Set run strategy to RerunOnFailure
            vm_obj.model.spec.runStrategy = "RerunOnFailure"

            # Set eviction strategy
            vm_obj.model.spec.template.spec.evictionStrategy = eviction_strategy

            # Add the app label to the VM metadata
            if "labels" not in vm_obj.model.metadata:
                vm_obj.model.metadata.labels = {}
            vm_obj.model.metadata.labels["app"] = "web"

            # Add the app label to the VM template for service selection
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "web-svc"

            # Add preferred affinity rule for master03
            if "affinity" not in vm_obj.model.spec.template.spec:
                vm_obj.model.spec.template.spec.affinity = {}

            vm_obj.model.spec.template.spec.affinity.nodeAffinity = {
                "preferredDuringSchedulingIgnoredDuringExecution": [
                    {
                        "weight": 100,
                        "preference": {
                            "matchExpressions": [
                                {
                                    "key": "kubernetes.io/hostname",
                                    "operator": "In",
                                    "values": ["master03"],
                                }
                            ]
                        },
                    }
                ]
            }

            # Apply the VM
            oc.apply(vm_obj)

    def _create_service_and_route(self):
        """Create service and route for the VMs"""
        # Create the www-web service
        with Step("Create and expose www-web service"):
            service = create_service_object_from_template(
                name="www-web",
                namespace=self.__LAB__,
                selector={"app": "web-svc"},
                port=80,
                target_port=80,
                protocol="TCP",
                service_type="ClusterIP",
            )
            oc.apply(service)

        # Expose the service to create a route
        expose_service_step(
            name="www-web",
            project=self.__LAB__,
            message="Exposing www-web service to create external route",
        )

    def _drain_and_uncordon_master03(self):
        """Drain the master03 node and then mark it schedulable again."""
        with Step("Draining master03 node", fatal=True) as step:
            try:
                # Drain the master03 node
                oc.drain_node(
                    "master03",
                    ignore_daemonsets=True,
                    delete_local_data=True,
                    force=True,
                )
                step.add_message("Successfully drained master03 node")
            except Exception as e:
                step.add_error(f"Failed to drain master03 node: {e}")

        with Step("Marking master03 node as schedulable", fatal=True) as step:
            try:
                # Uncordon the master03 node (mark it schedulable again)
                oc.invoke("adm", ["uncordon", "master03"])
                step.add_message("Successfully marked master03 node as schedulable")
            except Exception as e:
                step.add_error(f"Failed to uncordon master03 node: {e}")
