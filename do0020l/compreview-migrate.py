# Assisted by Cursor AI

from labs.activities import Lab
from labs.ui import Step, GradingStep


from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
    get_vm_status,
)
from rht_labs_ocpvirt.errors import VmNotFoundError

from do0020l.prefunctions import prestart, prestart_virt, prefinish

from labs.ui.steps.ansible import run_playbook_step

import do0020l.common.nmstate as nm
import openshift as oc
import logging
import subprocess


class CompReviewMigrate(Lab):
    __LAB__ = "compreview-migrate"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Create the compreview-volume project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        create_project_step(self.__LAB__)

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        # Deploy the OVS bridge
        nm.deploy_ovs_bridge()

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

        # Deploy NAD
        self._create_and_setup_nad()

        # Set static IP address for 'rhel9-web'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'rhel9-web'",
            playbook="migrate-mtv/set_static_ips.yml",
        )

    def grade(self):
        self.grade_mtv_operator_installed_step()
        self.grade_migration_plan_exists_step()
        self.grade_vm_exists_and_running_step()
        self.grade_vm_storage_class_step()
        self.grade_vm_network_interfaces_step()
        self.grade_vm_web_app_accessible_step()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Remove the NAD
        self.remove_nad_step("br0-network", self.__LAB__)

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Remove OVA image from the utility machine
        run_playbook_step(
            self,
            step_message="Remove OVA image from the utility machine",
            playbook="migrate-mtv/remove_ova_image.yml",
        )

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

        # Remove static IP address for 'rhel9-web'
        run_playbook_step(
            self,
            step_message="Remove static IP address for 'rhel9-web'",
            playbook="migrate-mtv/remove_static_ips.yml",
        )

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
                            '\n"netAttachDefName": "compreview-migrate/br0-network",'
                            '\n"topology": "localnet"\n}'
                        )
                    },
                }

                # Apply the NAD resource
                oc.apply(nad_resource)

            except Exception as e:
                raise RuntimeError(f"Failed to create NAD instance: {e}")

    def _add_mtv_error_message(self, step):
        """Add error message for MTV-related issues."""
        step.add_error(
            "Consider revisiting the first section in chapter 3 "
            "'Migrating Virtual Machines to Red Hat OpenShift Virtualization' "
            "in the DO256 course to reinforce your understanding about how to "
            "install the MTV operator, create a ForkliftController, create a "
            "migration plan, and migrate VMs"
        )

    def grade_mtv_operator_installed_step(self):
        """Verify that the MTV operator is installed."""
        with GradingStep("Verify that the MTV operator is installed") as step:
            try:
                with oc.project("openshift-mtv"):
                    # Check if the MTV operator subscription exists
                    operator_selector = oc.selector(
                        "subscriptions.operators.coreos.com/mtv-operator"
                    )
                    if not operator_selector.objects():
                        step.add_error(
                            "The MTV operator is not installed. "
                            "No subscription found in the openshift-mtv namespace"
                        )
                        self._add_mtv_error_message(step)
                        return

                    # Check if the ForkliftController exists and is ready
                    forklift_selector = oc.selector("forkliftcontroller")
                    if not forklift_selector.objects():
                        step.add_error("The ForkliftController resource does not exist")
                        self._add_mtv_error_message(step)
                        return

                    forklift = forklift_selector.objects()[0]
                    # Check if the ForkliftController is in Successful state
                    try:
                        conditions = forklift.model.status.conditions
                        is_successful = False
                        for condition in conditions:
                            if (
                                condition.type == "Successful"
                                and condition.status == "True"
                            ):
                                is_successful = True
                                break

                        if not is_successful:
                            logging.error(
                                f"ForkliftController conditions: {conditions}"
                            )
                            step.add_error(
                                "The ForkliftController is not in Successful state"
                            )
                            self._add_mtv_error_message(step)
                    except AttributeError as e:
                        logging.error(f"Unable to check ForkliftController status: {e}")
                        step.add_error("Unable to verify ForkliftController status")
                        self._add_mtv_error_message(step)

            except Exception as e:
                step.add_error(f"Error checking MTV operator installation: {e}")
                self._add_mtv_error_message(step)

    def grade_migration_plan_exists_step(self):
        """Verify that the vm-import migration plan exists in openshift-mtv."""
        with GradingStep(
            "Verify that the 'vm-import' migration plan exists in the "
            "'openshift-mtv' namespace"
        ) as step:
            try:
                with oc.project("openshift-mtv"):
                    # Check if the vm-import migration plan exists
                    try:
                        plan_selector = oc.selector("plan/vm-import")
                        if not plan_selector.objects():
                            step.add_error(
                                "The 'vm-import' migration plan does not exist in the "
                                "'openshift-mtv' namespace"
                            )
                            self._add_mtv_error_message(step)
                            return

                        plan = plan_selector.object()

                        # Verify the plan is not archived
                        try:
                            archived = plan.model.spec.get("archived", False)
                            if archived:
                                step.add_error(
                                    "The 'vm-import' migration plan is archived"
                                )
                                self._add_mtv_error_message(step)
                        except AttributeError:
                            # If archived field doesn't exist, plan is not archived
                            pass
                    except oc.OpenShiftPythonException as e:
                        # Handle case where plan CRD doesn't exist (MTV not installed)
                        err_str = str(e)
                        no_read = "Unable to read object" in err_str
                        no_type = "the server doesn't have a resource type" in err_str
                        if no_read or no_type:
                            step.add_error(
                                "Unable to check migration plan. The MTV "
                                "operator may not be installed or the plan "
                                "CRD is not available"
                            )
                        else:
                            step.add_error("Error accessing migration plan")
                        self._add_mtv_error_message(step)

            except Exception:
                step.add_error("Error checking migration plan")
                self._add_mtv_error_message(step)

    def grade_vm_exists_and_running_step(self):
        """Verify that the rhel9-web VM exists and is running."""
        with GradingStep(
            "Verify that the 'rhel9-web' VM exists and is running in the "
            "'compreview-migrate' namespace"
        ) as step:
            try:
                vm_status = get_vm_status("rhel9-web", self.__LAB__)
                if vm_status != "Running":
                    logging.error(f"rhel9-web VM status: {vm_status}")
                    step.add_error(
                        f"The 'rhel9-web' VM is not running. Status: {vm_status}"
                    )
                    self._add_mtv_error_message(step)
            except VmNotFoundError:
                step.add_error(
                    "The 'rhel9-web' VM does not exist in the "
                    f"'{self.__LAB__}' namespace"
                )
                self._add_mtv_error_message(step)
            except Exception:
                step.add_error("Error checking rhel9-web VM")
                self._add_mtv_error_message(step)

    def grade_vm_storage_class_step(self):
        """Verify that all rhel9-web VM volumes use the correct storage class."""
        with GradingStep(
            "Verify that all storage volumes used by the 'rhel9-web' VM use the "
            "'ocs-external-storagecluster-ceph-rbd-virtualization' storage class"
        ) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/rhel9-web")
                    if not vm_selector.objects():
                        step.add_error(
                            f"The 'rhel9-web' VM does not exist in the "
                            f"'{self.__LAB__}' namespace"
                        )
                        self._add_mtv_error_message(step)
                        return

                    vm = vm_selector.object()

                    # Get all dataVolumes attached to the VM
                    expected_storage_class = (
                        "ocs-external-storagecluster-ceph-rbd-virtualization"
                    )

                    # Check dataVolumeTemplates if they exist
                    data_volume_templates = vm.model.spec.get("dataVolumeTemplates", [])
                    for dv_template in data_volume_templates:
                        storage_class_name = dv_template.spec.storage.get(
                            "storageClassName", ""
                        )
                        if storage_class_name != expected_storage_class:
                            dv_name = dv_template.metadata.name
                            logging.error(
                                f"DataVolume {dv_name} storage class: "
                                f"{storage_class_name}"
                            )
                            step.add_error(
                                f"The dataVolume '{dv_name}' does not use the "
                                f"'{expected_storage_class}' storage class"
                            )
                            self._add_mtv_error_message(step)

                    # Check volumes that reference dataVolumes or PVCs
                    volumes = vm.model.spec.template.spec.get("volumes", [])
                    for volume in volumes:
                        if "dataVolume" in volume:
                            dv_name = volume.dataVolume.name
                            # Check the actual DataVolume resource
                            dv_selector = oc.selector(f"datavolume/{dv_name}")
                            if dv_selector.objects():
                                dv = dv_selector.object()
                                storage_class_name = dv.model.spec.storage.get(
                                    "storageClassName", ""
                                )
                                if storage_class_name != expected_storage_class:
                                    logging.error(
                                        f"DataVolume {dv_name} storage class: "
                                        f"{storage_class_name}"
                                    )
                                    step.add_error(
                                        f"The dataVolume '{dv_name}' does not use the "
                                        f"'{expected_storage_class}' storage class"
                                    )
                                    self._add_mtv_error_message(step)
                        elif "persistentVolumeClaim" in volume:
                            pvc_name = volume.persistentVolumeClaim.claimName
                            # Check the PVC
                            pvc_selector = oc.selector(f"pvc/{pvc_name}")
                            if pvc_selector.objects():
                                pvc = pvc_selector.object()
                                storage_class_name = pvc.model.spec.get(
                                    "storageClassName", ""
                                )
                                if storage_class_name != expected_storage_class:
                                    logging.error(
                                        f"PVC {pvc_name} storage class: "
                                        f"{storage_class_name}"
                                    )
                                    step.add_error(
                                        f"The PVC '{pvc_name}' does not use the "
                                        f"'{expected_storage_class}' storage class"
                                    )
                                    self._add_mtv_error_message(step)

            except Exception:
                step.add_error("Error checking VM storage classes")
                self._add_mtv_error_message(step)

    def grade_vm_network_interfaces_step(self):
        """Verify that the rhel9-web VM has correct network interface configuration."""
        with GradingStep(
            "Verify that the 'rhel9-web' VM has correct network interface configuration"
        ) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/rhel9-web")
                    if not vm_selector.objects():
                        step.add_error(
                            f"The 'rhel9-web' VM does not exist in the "
                            f"'{self.__LAB__}' namespace"
                        )
                        self._add_mtv_error_message(step)
                        return

                    vm = vm_selector.object()

                    # Get network interfaces and networks
                    try:
                        interfaces = (
                            vm.model.spec.template.spec.domain.devices.interfaces
                        )
                        networks = vm.model.spec.template.spec.networks

                        if not interfaces or len(interfaces) < 2:
                            step.add_error(
                                "The 'rhel9-web' VM does not have at least two "
                                "network interfaces"
                            )
                            self._add_mtv_error_message(step)
                            return

                        if not networks or len(networks) < 2:
                            step.add_error(
                                "The 'rhel9-web' VM does not have at least two "
                                "network configurations"
                            )
                            self._add_mtv_error_message(step)
                            return

                        # Check net-0 interface (should use pod network)
                        net0_found = False
                        net0_correct = False
                        for i, interface in enumerate(interfaces):
                            if interface.name == "net-0" or i == 0:
                                net0_found = True
                                # Find the corresponding network
                                network_name = interface.name
                                for network in networks:
                                    if network.name == network_name:
                                        # Check if it uses pod network (no multus)
                                        if hasattr(network, "pod") or (
                                            not hasattr(network, "multus")
                                            and network_name == "default"
                                        ):
                                            net0_correct = True
                                        break
                                break

                        if not net0_found:
                            step.add_error(
                                "The 'net-0' interface was not found on the "
                                "'rhel9-web' VM"
                            )
                            self._add_mtv_error_message(step)
                        elif not net0_correct:
                            logging.error(f"VM networks: {networks}")
                            step.add_error(
                                "The 'net-0' interface is not connected to the "
                                "standard pod network"
                            )
                            self._add_mtv_error_message(step)

                        # Check net-1 interface (should use compreview-private-net NAD)
                        net1_found = False
                        net1_correct = False
                        expected_nad = "compreview-migrate/br0-network"
                        for i, interface in enumerate(interfaces):
                            is_net1 = interface.name == "net-1"
                            is_second = i == 1 and len(interfaces) > 1
                            if is_net1 or is_second:
                                net1_found = True
                                # Find the corresponding network
                                network_name = interface.name
                                for network in networks:
                                    if network.name == network_name:
                                        # Check if it uses the correct NAD
                                        if hasattr(network, "multus"):
                                            nad = network.multus.networkName
                                            short_nad = "br0-network"
                                            if nad == expected_nad or nad == short_nad:
                                                net1_correct = True
                                        break
                                break

                        if not net1_found:
                            step.add_error(
                                "The 'net-1' interface was not found on the "
                                "'rhel9-web' VM"
                            )
                            self._add_mtv_error_message(step)
                        elif not net1_correct:
                            logging.error(f"VM networks: {networks}")
                            step.add_error(
                                f"The 'net-1' interface is not connected to the "
                                f"'{expected_nad}' network attachment definition"
                            )
                            self._add_mtv_error_message(step)

                    except (AttributeError, IndexError) as e:
                        logging.error(f"Error checking VM network configuration: {e}")
                        step.add_error("Unable to verify VM network configuration")
                        self._add_mtv_error_message(step)

            except Exception:
                step.add_error("Error checking VM network interfaces")
                self._add_mtv_error_message(step)

    def grade_vm_web_app_accessible_step(self):
        """Verify that the web app is accessible via the static IP 192.168.51.53."""
        with GradingStep(
            "Verify that the web application is accessible from 'utility' machine "
            "at http://192.168.51.53"
        ) as step:
            # Static IP address for the rhel9-web VM's net1 interface
            vm_ip = "192.168.51.53"

            try:
                # First, verify the VM exists
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/rhel9-web")
                    if not vm_selector.objects():
                        step.add_error(
                            f"The 'rhel9-web' VM does not exist in the "
                            f"'{self.__LAB__}' namespace"
                        )
                        self._add_mtv_error_message(step)
                        return

                # Test web app accessibility from utility machine
                result = subprocess.run(
                    [
                        "ssh",
                        "-q",
                        "-o",
                        "StrictHostKeyChecking=no",
                        "-o",
                        "ConnectTimeout=10",
                        "utility",
                        f"curl -s http://{vm_ip}",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )

                if result.returncode != 0:
                    logging.error(f"SSH/curl command failed: {result.stderr}")
                    step.add_error(
                        f"Failed to access web application at http://{vm_ip} "
                        f"from 'utility' machine"
                    )
                    self._add_mtv_error_message(step)
                    return

                # Check if the response contains the expected message
                expected_msg = "Hello from VMware virtual machine!"
                if expected_msg not in result.stdout:
                    logging.error(f"Web app response: {result.stdout[:200]}")
                    step.add_error(
                        "The web application is accessible but does not "
                        "return the expected message "
                        "'Hello from VMware virtual machine!'"
                    )
                    self._add_mtv_error_message(step)

            except subprocess.TimeoutExpired:
                step.add_error(
                    f"Connection to web application at http://{vm_ip} timed out"
                )
                self._add_mtv_error_message(step)
            except Exception as e:
                logging.error(f"Error testing web app: {e}")
                step.add_error("Error testing web application accessibility")
                self._add_mtv_error_message(step)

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
