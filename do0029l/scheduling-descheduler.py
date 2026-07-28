from labs.activities import GuidedExercise
from labs.ui.step import Step

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from do0029l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
)

from do0029l.prefunctions import prestart, prestart_virt, prefinish

import openshift as oc


class SchedulingDescheduler(GuidedExercise):
    __LAB__ = "scheduling-descheduler"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Drain the master03 node and then mark it schedulable again
        self._drain_and_uncordon_master03()

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create a stress pod to simulate overutilized node
        self._create_stress_pod()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Set kubedescheduler mode to predictive and delete it
        self._manage_kubedescheduler()

        # Delete all VMs
        delete_all_vms_step()

        # Clean up the stress pod
        self._cleanup_stress_pod()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Clean up the project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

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

    def _manage_kubedescheduler(self):
        """Set kubedescheduler mode to predictive and then delete it."""
        with Step("Setting kubedescheduler mode to predictive", fatal=False) as step:
            try:
                # Get the kubedescheduler resource
                kubedescheduler_sel = oc.selector(
                    "kubedescheduler", all_namespaces=True
                )
                kubedeschedulers = kubedescheduler_sel.objects()

                if kubedeschedulers:
                    for kd in kubedeschedulers:
                        # Set mode to predictive
                        kd.model.spec.mode = "Predictive"
                        kd.apply()
                        step.add_message(
                            f"Set kubedescheduler {kd.name()} mode to Predictive"
                        )
                else:
                    step.add_message("No kubedescheduler resources found")
            except Exception as e:
                step.add_error(f"Failed to set kubedescheduler mode to predictive: {e}")

        with Step("Deleting kubedescheduler resources", fatal=False) as step:
            try:
                # Delete all kubedescheduler resources
                kubedescheduler_sel = oc.selector(
                    "kubedescheduler", all_namespaces=True
                )
                kubedeschedulers = kubedescheduler_sel.objects()

                if kubedeschedulers:
                    for kd in kubedeschedulers:
                        kd.delete()
                        step.add_message(f"Deleted kubedescheduler {kd.name()}")
                else:
                    step.add_message("No kubedescheduler resources found to delete")
            except Exception as e:
                step.add_error(f"Failed to delete kubedescheduler resources: {e}")

    def _create_stress_pod(self):
        """Create a stress pod to simulate an overutilized node."""
        with Step("Creating stress pod on master01", fatal=False) as step:
            try:
                # Switch to the scheduling-descheduler project
                with oc.project(self.__LAB__):
                    # Define the stress pod YAML
                    stress_pod_yaml = {
                        "apiVersion": "v1",
                        "kind": "Pod",
                        "metadata": {"name": "stress-pod", "namespace": self.__LAB__},
                        "spec": {
                            "nodeSelector": {"kubernetes.io/hostname": "master01"},
                            "containers": [
                                {
                                    "name": "stress-container",
                                    "image": (
                                        "registry.ocp4.example.com:8443/"
                                        "ubi9/ubi:9.0.0-1468"
                                    ),
                                    "command": ["sleep", "infinity"],
                                    "resources": {
                                        "requests": {"cpu": "1", "memory": "4Gi"}
                                    },
                                }
                            ],
                        },
                    }

                    # Create the pod
                    oc.create(stress_pod_yaml)
            except Exception as e:
                step.add_error(f"Failed to create stress pod: {e}")

    def _cleanup_stress_pod(self):
        """Clean up the stress pod."""
        with Step("Cleaning up stress pod", fatal=False) as step:
            try:
                # Switch to the scheduling-descheduler project
                with oc.project(self.__LAB__):
                    # Delete the stress pod if it exists
                    stress_pod_sel = oc.selector("pod/stress-pod")
                    if stress_pod_sel.objects():
                        stress_pod_sel.delete()
            except Exception as e:
                step.add_error(f"Failed to cleanup stress pod: {e}")
