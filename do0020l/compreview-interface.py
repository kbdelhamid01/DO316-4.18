# Assisted by Cursor AI

from labs.activities import Lab

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
)

from labs.ui import Step, GradingStep
from rht_labs_ocpvirt.vm import get_vm_status
from rht_labs_ocpvirt.errors import VmNotFoundError
from labs.ui.steps.ansible import run_playbook_step

import openshift as oc
import ipaddress

from do0020l.prefunctions import prestart, prestart_virt, prefinish
from do0020l.common import nmstate as nm


class CompReviewInterface(Lab):
    __LAB__ = "compreview-interface"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        # copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-helloworld")

        # Delete projects
        if _project_exists("client-sdn"):
            delete_project_step("client-sdn")
        if _project_exists("db-sdn"):
            delete_project_step("db-sdn")
        if _project_exists("client-udn"):
            delete_project_step("client-udn")
        if _project_exists("db-udn"):
            delete_project_step("db-udn")

        create_project_step("client-sdn")
        create_project_step("db-sdn")

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        # Run the playbook to set the static IP address for 'http'
        run_playbook_step(
            self,
            step_message="Set static IP address for VMs",
            playbook="playbooks/compreview-interface/ge-set-static-ips.yml",
        )

    def grade(self):
        # Grade the NNCP for OVS bridge
        self.grade_nncp_ovs_bridge_step()

        # Grade the Network Attachment Definitions
        self.grade_nad_step("client-sdn-nad", "client-sdn")
        self.grade_nad_step("db-sdn-nad", "db-sdn")

        # Grade the client-sdn VM
        self.grade_vm_exists_step("client-sdn", "client-sdn", "Running")
        self.grade_vm_boot_source_step("client-sdn", "client-sdn", "rhel10-helloworld")
        self.grade_vm_instance_type_step("client-sdn", "client-sdn", "u1.small")
        self.grade_vm_secondary_network_step(
            "client-sdn",
            "client-sdn",
            "external-interface",
            "client-sdn-nad",
            "00:00:00:00:00:01",
            "192.168.51.15",
        )

        # Grade the db-sdn VM
        self.grade_vm_exists_step("db-sdn", "db-sdn", "Running")
        self.grade_vm_boot_source_step("db-sdn", "db-sdn", "rhel10-mariadb")
        self.grade_vm_instance_type_step("db-sdn", "db-sdn", "u1.small")
        self.grade_vm_secondary_network_step(
            "db-sdn",
            "db-sdn",
            "external-interface",
            "db-sdn-nad",
            "00:00:00:00:00:02",
            "192.168.51.16",
        )

        # Grade the UDN projects
        self.grade_udn_project_step("client-udn")
        self.grade_udn_project_step("db-udn")

        # Grade the client-udn VM
        self.grade_vm_exists_step("client-udn", "client-udn", "Running")
        self.grade_vm_boot_source_step("client-udn", "client-udn", "rhel10-helloworld")
        self.grade_vm_instance_type_step("client-udn", "client-udn", "u1.small")

        # Grade client-udn VM primary IP address
        self.grade_vm_primary_ip_step("client-udn", "client-udn", "192.168.1.0/24")

        # Grade the db-udn VM
        self.grade_vm_exists_step("db-udn", "db-udn", "Running")
        self.grade_vm_boot_source_step("db-udn", "db-udn", "rhel10-mariadb")
        self.grade_vm_instance_type_step("db-udn", "db-udn", "u1.small")

        # Grade db-udn VM primary IP address
        self.grade_vm_primary_ip_step("db-udn", "db-udn", "192.168.1.0/24")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Reinstall the NMState instance
        nm.reinstall_nmstate_instance()

        # Delete the lab directories
        # delete_workdir_step_simplified(self.__LAB__)

        # Delete the VMs
        delete_all_vms_step()

        # Remove the NAD
        self.remove_nad_step("br0-network", "client-sdn-nad")
        self.remove_nad_step("br0-network", "db-sdn-nad")

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Remove the CUDN
        self.remove_cudn_step()

        # Delete projects
        if _project_exists("client-sdn"):
            delete_project_step("client-sdn")
        if _project_exists("db-sdn"):
            delete_project_step("db-sdn")
        if _project_exists("client-udn"):
            delete_project_step("client-udn")
        if _project_exists("db-udn"):
            delete_project_step("db-udn")

        # Run the playbook to remove the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Remove static IP address for VMs",
            playbook="playbooks/compreview-interface/ge-remove-static-ips.yml",
        )

    def _add_vm_creation_error_message(self, step):
        """Add error message for VM creation-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 3 "
            "'Creating, Managing, and Monitoring Virtual Machines in Red "
            "Hat OpenShift Virtualization' in the DO156 course to "
            "reinforce your understanding about how to create virtual "
            "machines from templates and instance types"
        )

    def _add_multihomed_nodes_error_message(self, step):
        """Add error message for multihomed nodes configuration-related issues."""
        step.add_error(
            "Consider revisiting the fifth section in chapter 2 "
            "'Advanced Virtual Machine Networking in Red Hat "
            "OpenShift Virtualization' in the DO256 course to "
            "reinforce your understanding about how to configure "
            "multihomed nodes"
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

    def _add_cudn_error_message(self, step):
        """Add error message for cluster user-defined network-related issues."""
        step.add_error(
            "Consider revisiting the first section in chapter 2 "
            "'Advanced Virtual Machine Networking in Red Hat "
            "OpenShift Virtualization' in the DO256 course to "
            "reinforce your understanding about how to configure "
            "cluster user-defined networks"
        )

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

    def grade_nncp_ovs_bridge_step(self):
        """Grade that the br0-ovs-ens4-policy NNCP exists with correct configuration"""
        with GradingStep(
            "Verify that the 'br0-ovs-ens4-policy' "
            "NodeNetworkConfigurationPolicy exists"
        ) as step:
            try:
                nncp_selector = oc.selector("nncp/br0-ovs-ens4-policy")
                if not nncp_selector.objects():
                    step.add_error(
                        "The 'br0-ovs-ens4-policy' "
                        "NodeNetworkConfigurationPolicy does not exist"
                    )
                    self._add_multihomed_nodes_error_message(step)
                    return

                nncp = nncp_selector.object()

                # Check if the NNCP has the correct configuration
                if not hasattr(nncp.model.spec, "desiredState"):
                    step.add_error(
                        "The 'br0-ovs-ens4-policy' NNCP does not have "
                        "desiredState configuration"
                    )
                    self._add_multihomed_nodes_error_message(step)
                    return

                desired_state = nncp.model.spec.desiredState
                # Check for interfaces configuration
                if (
                    not hasattr(desired_state, "interfaces")
                    or not desired_state.interfaces
                ):
                    step.add_error(
                        "The 'br0-ovs-ens4-policy' NNCP does not have "
                        "interfaces configuration"
                    )
                    self._add_multihomed_nodes_error_message(step)
                    return

                # Look for the br0-ovs interface
                br0_ovs_found = False
                ens4_port_found = False
                correct_type = False
                for interface in desired_state.interfaces:
                    if interface.name == "br0-ovs":
                        br0_ovs_found = True

                        # Check if it's an Open vSwitch bridge
                        if (
                            hasattr(interface, "type")
                            and interface.type == "ovs-bridge"
                        ):
                            correct_type = True
                        # Check for ens4 port in bridge configuration
                        if (
                            hasattr(interface, "bridge")
                            and hasattr(interface.bridge, "port")
                            and interface.bridge.port
                        ):
                            for port in interface.bridge.port:
                                if port.name == "ens4":
                                    ens4_port_found = True
                                    break
                        break

                if not br0_ovs_found:
                    step.add_error(
                        "The 'br0-ovs-ens4-policy' NNCP does not configure "
                        "'br0-ovs' interface"
                    )
                    self._add_multihomed_nodes_error_message(step)

                if not correct_type:
                    step.add_error(
                        "The 'br0-ovs' interface is not configured as an "
                        "'ovs-bridge' type"
                    )
                    self._add_multihomed_nodes_error_message(step)

                if not ens4_port_found:
                    step.add_error(
                        "The 'br0-ovs' bridge does not have 'ens4' configured as a port"
                    )
                    self._add_multihomed_nodes_error_message(step)

            except Exception:
                step.add_error("Failed to check 'br0-ovs-ens4-policy' NNCP")
                self._add_multihomed_nodes_error_message(step)

    def grade_nad_step(self, nad_name, project_name):
        """Grade that a Network Attachment Definition exists with localnet topology"""
        with GradingStep(
            f"Verify that the '{nad_name}' NetworkAttachmentDefinition exists "
            f"in the '{project_name}' project with localnet topology"
        ) as step:
            try:
                with oc.project(project_name):
                    nad_selector = oc.selector(
                        f"network-attachment-definitions/{nad_name}"
                    )
                    if not nad_selector.objects():
                        step.add_error(
                            f"The '{nad_name}' NetworkAttachmentDefinition does not "
                            f"exist in the '{project_name}' project"
                        )
                        self._add_multihomed_nodes_error_message(step)
                        return

                    nad = nad_selector.object()

                    # Check if the NAD has the correct configuration
                    if not hasattr(nad.model, "spec") or not hasattr(
                        nad.model.spec, "config"
                    ):
                        step.add_error(
                            f"The '{nad_name}' NAD does not have "
                            f"spec.config configuration"
                        )
                        self._add_multihomed_nodes_error_message(step)
                        return

                    # Parse the config JSON to check topology
                    import json

                    try:
                        config = json.loads(nad.model.spec.config)
                        # Check for localnet topology
                        if "topology" not in config or config["topology"] != "localnet":
                            step.add_error(
                                f"The '{nad_name}' NAD does not use 'localnet' topology"
                            )
                            self._add_multihomed_nodes_error_message(step)
                            return

                        # Check for netAttachDefName format
                        expected_net_attach_def = f"{project_name}/{nad_name}"
                        if (
                            "netAttachDefName" not in config
                            or config["netAttachDefName"] != expected_net_attach_def
                        ):
                            step.add_error(
                                f"The '{nad_name}' NAD does not have correct "
                                f"netAttachDefName '{expected_net_attach_def}'"
                            )
                            self._add_multihomed_nodes_error_message(step)

                    except json.JSONDecodeError:
                        step.add_error(
                            f"The '{nad_name}' NAD has invalid JSON configuration"
                        )
                        self._add_multihomed_nodes_error_message(step)

            except Exception:
                step.add_error(
                    f"Failed to check '{nad_name}' NAD in '{project_name}' project"
                )
                self._add_multihomed_nodes_error_message(step)

    def grade_vm_secondary_network_step(
        self,
        vm_name,
        project_name,
        interface_name,
        network_name,
        expected_mac,
        expected_ip,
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
                        if interface.macAddress != expected_mac:
                            step.add_error(
                                f"The '{interface_name}' interface has MAC address "
                                f"'{interface.macAddress}' instead of "
                                f"'{expected_mac}'"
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
                self._check_vmi_secondary_interface_ip(
                    vm_name, project_name, step, expected_ip
                )

    def _check_vmi_secondary_interface_ip(
        self, vm_name, project_name, step, expected_ip
    ):
        """Check that the secondary interface has the expected IP address in
        VMI status"""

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
                        f"The '{vm_name}' VMI does not have a secondary interface"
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

    def grade_udn_project_step(self, project_name):
        """Grade that a UDN project exists with the correct label"""
        with GradingStep(
            f"Verify that the '{project_name}' project exists with "
            f"k8s.ovn.org/primary-user-defined-network label"
        ) as step:
            try:
                project_selector = oc.selector(f"project/{project_name}")
                if not project_selector.objects():
                    step.add_error(f"The '{project_name}' project does not exist")
                    self._add_cudn_error_message(step)
                    return

                project = project_selector.object()

                # Check if the project has the correct label
                if not hasattr(project.model.metadata, "labels"):
                    step.add_error(
                        f"The '{project_name}' project does not have any labels"
                    )
                    self._add_cudn_error_message(step)
                    return

                labels = project.model.metadata.labels
                udn_label_key = "k8s.ovn.org/primary-user-defined-network"

                if udn_label_key not in labels:
                    step.add_error(
                        f"The '{project_name}' project does not have the "
                        f"'{udn_label_key}' label"
                    )
                    self._add_cudn_error_message(step)

            except Exception:
                step.add_error(f"Failed to check '{project_name}' project")
                self._add_cudn_error_message(step)

    def grade_vm_primary_ip_step(self, vm_name, project_name, expected_subnet):
        """Grade that a VM's primary IP address is in the expected subnet"""
        with GradingStep(
            f"Verify that the '{vm_name}' VM has primary IP address "
            f"in subnet '{expected_subnet}'"
        ) as step:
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
                        self._add_cudn_error_message(step)
                        return

                    interfaces = vmi.model.status.interfaces

                    # Check if we have at least 1 interface (primary)
                    if len(interfaces) < 1:
                        step.add_error(
                            f"The '{vm_name}' VMI does not have any interfaces"
                        )
                        self._add_cudn_error_message(step)
                        return

                    # Check IP address on primary interface (index 0)
                    primary_interface = interfaces[0]
                    if not hasattr(primary_interface, "ipAddress"):
                        step.add_error(
                            f"The primary interface of '{vm_name}' VMI does not have "
                            f"an IP address assigned"
                        )
                        self._add_cudn_error_message(step)
                        return

                    actual_ip = primary_interface.ipAddress

                    # Check if IP is in the expected subnet
                    try:
                        ip_obj = ipaddress.ip_address(actual_ip)
                        subnet_obj = ipaddress.ip_network(expected_subnet, strict=False)
                        if ip_obj not in subnet_obj:
                            step.add_error(
                                f"The primary interface of '{vm_name}' VMI has IP "
                                f"address '{actual_ip}' which is not in the expected "
                                f"subnet '{expected_subnet}'"
                            )
                            self._add_cudn_error_message(step)
                    except (
                        ipaddress.AddressValueError,
                        ipaddress.NetmaskValueError,
                    ) as e:
                        step.add_error(
                            f"Invalid IP address '{actual_ip}' or subnet "
                            f"'{expected_subnet}': {str(e)}"
                        )
                        self._add_cudn_error_message(step)

            except Exception as e:
                step.add_error(
                    f"Failed to verify primary IP address of '{vm_name}' VMI: {str(e)}"
                )
                self._add_cudn_error_message(step)

    def remove_cudn_step(self):
        """Remove all Cluster User-Defined Networks (CUDNs)"""
        with Step("Remove all Cluster User-Defined Networks") as step:
            try:
                # Get all CUDNs
                cudn_selector = oc.selector("clusteruserdefinednetwork")
                cudns = cudn_selector.objects()

                if cudns:
                    for cudn in cudns:
                        cudn.delete()
            except Exception:
                step.add_message("Failed to remove CUDNs")
                # Don't fail the step as this is cleanup
