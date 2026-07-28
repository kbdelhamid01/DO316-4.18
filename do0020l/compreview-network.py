# Assisted by Cursor AI

from labs.activities import Lab

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step, import_ssh_key
from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
    get_vm_status,
)

from labs.ui import GradingStep, Step
from labs.ui.steps.ansible import run_playbook_step
from labs.common import commands
from rht_labs_ocpvirt.errors import VmNotFoundError

import openshift as oc

from do0020l.prefunctions import prestart, prestart_virt, prefinish
from do0020l.common.udn import create_udn_namespace_step
from do0020l.common import nmstate as nm


class CompReviewNetwork(Lab):
    __LAB__ = "compreview-network"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Wait for required boot sources
        wait_for_bootsource_step("rhel10")
        wait_for_bootsource_step("rhel9-server-small")

        # Create the compreview-secondary project
        if _project_exists("compreview-secondary"):
            delete_project_step("compreview-secondary")
        with as_user("developer", "developer"):
            create_project_step("compreview-secondary")

        # Create the compreview-udn project as a UDN-enabled namespace
        if _project_exists("compreview-udn"):
            delete_project_step("compreview-udn")
        create_udn_namespace_step("compreview-udn", owner="developer")

        # Import SSH key for VM access in the compreview-secondary project
        with as_user("developer", "developer"):
            import_ssh_key(project="compreview-secondary", secret_name="lab-ssh-key")

        # Deploy NMState instance for network configuration
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        # Deploy the OVS bridge for secondary network
        nm.deploy_ovs_bridge()

        # Deploy NAD
        self._create_and_setup_nad()

        # Run the playbook to set the static IP address for 'testing-secondary'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'testing-secondary'",
            playbook="playbooks/compreview-network/ge-set-static-ips.yml",
        )

    def grade(self):
        # Grade testing-secondary VM
        self.grade_vm_exists_step(
            "testing-secondary", "compreview-secondary", "Running"
        )
        self.grade_vm_boot_source_step(
            "testing-secondary", "compreview-secondary", "rhel10"
        )
        self.grade_vm_instance_type_step(
            "testing-secondary", "compreview-secondary", "u1.medium"
        )
        self.grade_vm_secondary_network_step(
            "testing-secondary",
            "compreview-secondary",
            "external-interface",
            "br0-network",
        )
        # Ensure we're logged in as admin for grading
        with as_user("admin", "redhatocp"):
            self.grade_vm_ssh_access_step("testing-secondary", "compreview-secondary")

        # Grade user-defined network
        self.grade_user_defined_network_step("compreview-udn", "10.0.0.32/27")

        # Grade testing-udn VM
        self.grade_vm_exists_step("testing-udn", "compreview-udn", "Running")
        self.grade_vm_template_step(
            "testing-udn", "compreview-udn", "rhel9-server-small"
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Remove the NAD
        self.remove_nad_step("br0-network", "compreview-secondary")

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Run the playbook to remove the static IP address for 'testing-secondary'
        run_playbook_step(
            self,
            step_message="Remove static IP address for 'testing-secondary'",
            playbook="playbooks/compreview-network/ge-remove-static-ips.yml",
        )

        # Delete the project
        delete_project_step("compreview-secondary")
        delete_project_step("compreview-udn")

    def _add_vm_creation_error_message(self, step):
        """Add error message for VM creation-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 3 "
            "'Creating, Managing, and Monitoring Virtual Machines in Red "
            "Hat OpenShift Virtualization' in the DO156 course to "
            "reinforce your understanding about how to create virtual "
            "machines from templates and instance types"
        )

    def _add_ssh_access_error_message(self, step):
        """Add error message for SSH access-related issues."""
        step.add_error(
            "Consider revisiting the fifth section in chapter 3 "
            "'Creating, Managing, and Monitoring Virtual Machines in Red "
            "Hat OpenShift Virtualization' in the DO156 course to "
            "reinforce your understanding about how to add SSH access to "
            "a VM"
        )

    def _add_multihomed_vm_error_message(self, step):
        """Add error message for multihomed VM configuration-related issues."""
        step.add_error(
            "Consider revisiting the eleventh section in chapter 4 "
            "'Virtual Machine Networking in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to configure multihomed virtual "
            "machines"
        )

    def _add_user_defined_network_error_message(self, step):
        """Add error message for user-defined network-related issues."""
        step.add_error(
            "Consider revisiting the first section in chapter 4 "
            "'Virtual Machine Networking in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to configure user-defined networks"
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
                        "namespace": "compreview-secondary",
                    },
                    "spec": {
                        "config": (
                            '{\n"cniVersion": "0.4.0",\n"name": "br0-network",'
                            '\n"type": "ovn-k8s-cni-overlay",'
                            '\n"netAttachDefName": "compreview-secondary/br0-network",'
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

    def grade_vm_exists_step(self, vm_name, project_name, status):
        with GradingStep(
            f"Verify that the '{vm_name}' VM exists in the "
            f"'{project_name}' project and is {status}"
        ) as step:
            try:
                vm_status = get_vm_status(vm_name, project_name)
                if vm_status != f"{status}":
                    step.add_error(f"The '{vm_name}' VM is not {status}")
                    self._add_vm_creation_error_message(step)
            except VmNotFoundError:
                step.add_error(f"The '{vm_name}' VM does not exist")
                self._add_vm_creation_error_message(step)

    def grade_vm_boot_source_step(self, vm_name, project_name, boot_source):
        """Grade that a VM uses the specified boot source"""
        with GradingStep(
            f"Verify that the '{vm_name}' VM uses the '{boot_source}' boot source"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_vm_creation_error_message(step)
                    return

                vm = vm_selector.object()

                # Check if VM has dataVolumeTemplates (created from boot source)
                if not hasattr(vm.model.spec, "dataVolumeTemplates"):
                    step.add_error(
                        f"The '{vm_name}' VM does not have dataVolumeTemplates "
                        f"(not created from boot source)"
                    )
                    self._add_vm_creation_error_message(step)
                    return

                # Check the boot source in dataVolumeTemplates
                boot_source_found = False
                for dvt in vm.model.spec.dataVolumeTemplates:
                    if (
                        hasattr(dvt.spec, "sourceRef")
                        and dvt.spec.sourceRef.name == boot_source
                    ):
                        boot_source_found = True
                        break

                if not boot_source_found:
                    step.add_error(
                        f"The '{vm_name}' VM does not use the '{boot_source}' "
                        f"boot source"
                    )
                    self._add_vm_creation_error_message(step)

    def grade_vm_instance_type_step(self, vm_name, project_name, instance_type):
        """Grade that a VM uses the specified instance type"""
        with GradingStep(
            f"Verify that the '{vm_name}' VM uses the '{instance_type}' instance type"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_vm_creation_error_message(step)
                    return

                vm = vm_selector.object()
                if not hasattr(vm.model.spec, "instancetype"):
                    step.add_error(
                        f"The '{vm_name}' VM does not have an instance type configured"
                    )
                    self._add_vm_creation_error_message(step)
                    return

                if vm.model.spec.instancetype.name != instance_type:
                    step.add_error(
                        f"The '{vm_name}' VM uses '{vm.model.spec.instancetype.name}' "
                        f"instead of '{instance_type}'"
                    )
                    self._add_vm_creation_error_message(step)

    def grade_vm_ssh_access_step(self, vm_name, project_name):
        """Grade that a VM has SSH access configured by testing virtctl ssh"""
        with GradingStep(
            f"Verify that SSH access works for the '{vm_name}' VM"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_ssh_access_error_message(step)
                    return

                # Test SSH connectivity using virtctl with explicit kubeconfig
                try:
                    # Use the lab kubeconfig file directly with correct syntax
                    result = commands.run_command(
                        f"KUBECONFIG=/home/student/.auth/ocp4-kubeconfig "
                        f"timeout 30 /usr/local/bin/virtctl ssh "
                        f"rhel@{vm_name} -n {project_name} --known-hosts= "
                        f"--identity-file=/home/student/.ssh/lab_rsa "
                        f"--command='echo SSH test successful'",
                        shell=True,
                    )

                    if result.returncode != 0:
                        stderr = result.stderr
                        if isinstance(stderr, bytes):
                            stderr = stderr.decode("utf-8", errors="replace")

                        # Check if it's a timeout (exit code 124 from timeout)
                        if result.returncode == 124:
                            step.add_error(
                                f"SSH connection to VM '{vm_name}' timed out"
                            )
                        else:
                            step.add_error(f"Cannot connect to VM '{vm_name}' via SSH")

                        self._add_ssh_access_error_message(step)
                    else:
                        output = result.stdout
                        if isinstance(output, bytes):
                            output = output.decode("utf-8", errors="replace")

                        if "SSH test successful" not in output:
                            step.add_error(
                                f"SSH command executed but did not return "
                                f"expected output for '{vm_name}' VM"
                            )
                            self._add_ssh_access_error_message(step)

                except Exception as e:
                    step.add_error(
                        f"Failed to test SSH access to '{vm_name}' VM: {str(e)}"
                    )
                    self._add_ssh_access_error_message(step)

    def grade_vm_secondary_network_step(
        self, vm_name, project_name, interface_name, network_name
    ):
        """Grade that a VM has a secondary network interface configured"""
        with GradingStep(
            f"Verify that the '{vm_name}' VM has '{interface_name}' interface "
            f"connected to '{network_name}' network"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_multihomed_vm_error_message(step)
                    return

                vm = vm_selector.object()
                interfaces = vm.model.spec.template.spec.domain.devices.interfaces
                networks = vm.model.spec.template.spec.networks

                # Check for interface
                interface_found = False
                for interface in interfaces:
                    if interface.name == interface_name:
                        interface_found = True
                        if interface.model != "virtio":
                            step.add_error(
                                f"The '{interface_name}' interface uses "
                                f"'{interface.model}' instead of 'virtio'"
                            )
                        if interface.macAddress != "00:00:00:00:00:01":
                            step.add_error(
                                f"The '{interface_name}' interface has MAC address "
                                f"'{interface.macAddress}' instead of "
                                f"'00:00:00:00:00:01'"
                            )
                        break

                if not interface_found:
                    step.add_error(
                        f"The '{vm_name}' VM does not have '{interface_name}' interface"
                    )
                    self._add_multihomed_vm_error_message(step)
                    return

                # Check for network
                network_found = False
                for network in networks:
                    if network.name == interface_name:
                        # Check if network name matches (with or without namespace)
                        multus_network = network.multus.networkName
                        if (
                            multus_network == network_name
                            or multus_network == f"{project_name}/{network_name}"
                        ):
                            network_found = True
                            break

                if not network_found:
                    step.add_error(
                        f"The '{vm_name}' VM does not have network '{network_name}' "
                        f"configured for '{interface_name}'"
                    )
                    self._add_multihomed_vm_error_message(step)
                    return

                # Check IP address on secondary interface using VMI status
                self._check_vmi_secondary_interface_ip(vm_name, project_name, step)

    def _check_vmi_secondary_interface_ip(self, vm_name, project_name, step):
        """Check that the secondary interface has the expected IP address in
        VMI status"""
        expected_ip = "192.168.51.15"

        try:
            with oc.project(project_name):
                vmi_selector = oc.selector(f"vmi/{vm_name}")
                if not vmi_selector.objects():
                    step.add_error(
                        f"The '{vm_name}' VMI does not exist or is not running"
                    )
                    self._add_vm_creation_error_message(step)
                    return

                vmi = vmi_selector.object()

                # Check if interfaces exist in status
                if not hasattr(vmi.model.status, "interfaces"):
                    step.add_error(
                        f"The '{vm_name}' VMI does not have interface status "
                        f"information"
                    )
                    self._add_multihomed_vm_error_message(step)
                    return

                interfaces = vmi.model.status.interfaces

                # Check if we have at least 2 interfaces (index 1 for
                # secondary)
                if len(interfaces) < 2:
                    step.add_error(
                        f"The '{vm_name}' VMI does not have a secondary interface "
                        f"(interfaces[1])"
                    )
                    self._add_multihomed_vm_error_message(step)
                    return

                # Check IP address on secondary interface (index 1)
                secondary_interface = interfaces[1]
                if not hasattr(secondary_interface, "ipAddress"):
                    step.add_error(
                        f"The secondary interface of '{vm_name}' VMI does not have "
                        f"an IP address assigned"
                    )
                    self._add_multihomed_vm_error_message(step)
                    return

                actual_ip = secondary_interface.ipAddress
                if actual_ip != expected_ip:
                    step.add_error(
                        f"The secondary interface of '{vm_name}' VMI has IP address "
                        f"'{actual_ip}' instead of expected '{expected_ip}'"
                    )
                    self._add_multihomed_vm_error_message(step)

        except Exception as e:
            step.add_error(
                f"Failed to verify IP address on secondary interface of "
                f"'{vm_name}' VMI: {str(e)}"
            )
            self._add_multihomed_vm_error_message(step)

    def grade_vm_template_step(self, vm_name, project_name, template_name):
        """Grade that a VM was created from the specified template"""
        with GradingStep(
            f"Verify that the '{vm_name}' VM was created from "
            f"'{template_name}' template"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_vm_creation_error_message(step)
                    return

                vm = vm_selector.object()
                labels = vm.model.metadata.get("labels", {})
                template_label = labels.get("vm.kubevirt.io/template")

                if not template_label or template_name not in template_label:
                    step.add_error(
                        f"The '{vm_name}' VM was not created from '{template_name}' "
                        f"template"
                    )
                    self._add_vm_creation_error_message(step)

    def grade_user_defined_network_step(self, project_name, subnet):
        """Grade that a user-defined network exists with the correct subnet"""
        with GradingStep(
            f"Verify that a user-defined network exists with subnet '{subnet}'"
        ) as step:
            with oc.project(project_name):
                udn_selector = oc.selector("userdefinednetwork")
                if not udn_selector.objects():
                    step.add_error("No user-defined network exists")
                    self._add_user_defined_network_error_message(step)
                    return

                udn = udn_selector.objects()[0]
                subnets = udn.model.spec.layer2.subnets

                if subnet not in subnets:
                    step.add_error(
                        f"The user-defined network does not have subnet '{subnet}'"
                    )
                    self._add_user_defined_network_error_message(step)
