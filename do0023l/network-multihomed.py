# Assisted by Cursor AI

from labs.activities import GuidedExercise

import do0023l.common.nmstate as nm
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_vm_step,
)
from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step

from rht_labs_ocpcli.auth import as_user
from labs.ui.step import Step
import openshift as oc

from labs.ui.steps.ansible import run_playbook_step

from do0023l.prefunctions import prestart, prestart_virt, prefinish


class NetworkMultihomed(GuidedExercise):
    __LAB__ = "network-multihomed"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        # Deploy the OVS bridge
        nm.deploy_ovs_bridge()

        wait_for_bootsource_step("rhel10-mariadb")

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)

            # Create the rhel10 VM
            with Step("Create the rhel10 VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="rhel10-external",
                        namespace=self.__LAB__,
                        datasource="rhel10-mariadb",
                        user="developer",
                        password="developer",
                    )
                )

        # Deploy NAD
        self._create_and_setup_nad()

        # Run the playbook to set the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'rhel10-external'",
            playbook="playbooks/ge-set-static-ips.yml",
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the VMs
        delete_vm_step("rhel10-external", self.__LAB__)

        # Remove the NAD
        self.remove_nad_step("br0-network", self.__LAB__)

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Run the playbook to remove the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Remove static IP address for 'rhel10-external'",
            playbook="playbooks/ge-remove-static-ips.yml",
        )

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

    def _create_and_setup_nad(self):
        """
        Create a NAD instance with default settings.

        If the NAD exists, return True and exit.
        If the NAD does not exist, create it and exit.
        """
        with Step("Creating a NAD instance"):
            try:
                # Try to get the NAD
                result = oc.get("network-attachment-definition", "br0-network")
                if result:
                    # NAD exists
                    return True
            except Exception:
                # NAD doesn't exist or error occurred, proceed to create NAD
                pass

            # NAD doesn't exist, create NAD instance
            try:
                # Define the NAD resource with default settings
                nad_resource = {
                    "apiVersion": "k8s.cni.cncf.io/v1",
                    "kind": "NetworkAttachmentDefinition",
                    "metadata": {
                        "name": "br0-network",
                        "namespace": self.__LAB__,
                    },
                    "spec": {
                        "config": (
                            '{\n"cniVersion": "0.4.0",\n"name": "br0-network",'
                            '\n"type": "ovn-k8s-cni-overlay",'
                            '\n"netAttachDefName": "network-multihomed/br0-network",'
                            '\n"topology": "localnet"\n}'
                        )
                    },
                }

                # Apply the NAD resource
                oc.apply(nad_resource)

            except Exception as e:
                raise RuntimeError(f"Failed to create NAD instance: {e}")

    def _check_and_delete_nad(self):
        """
        Check if the NAD exists in the cluster.

        If the NAD exists, delete it and exit.
        If the NAD does not exist, nothing to do.
        """
        with Step("Checking for NAD to delete it"):
            try:
                # Try to get the NAD
                result = oc.get("network-attachment-definition", "br0-network")
                if result:
                    # NAD exists
                    oc.delete("network-attachment-definition", "br0-network")
            except Exception:
                # NAD doesn't exist then nothing to do
                pass

            return True

    def remove_nad_step(self, nad_name, nad_project):
        with Step(f"Remove the {nad_name} NAD", fatal=True):
            with oc.project(nad_project):
                nad = oc.selector(f"network-attachment-definition/{nad_name}")
                if nad.objects():
                    nad.delete()
