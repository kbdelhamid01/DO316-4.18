# Assisted by Cursor AI


from labs.activities import Lab

from do0023l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpcli.projects import (
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step

from do0023l.prefunctions import prestart, prestart_virt, prefinish
import do0023l.common.nmstate as nm

from labs.ui.steps.ansible import run_playbook_step
from labs.ui import GradingStep, Step
from rht_labs_ocpvirt.vm import (
    get_vm_status,
    delete_vm_step,
)
from rht_labs_ocpvirt.errors import VmNotFoundError
from openshift import OpenShiftPythonException

import openshift as oc
import logging
import ipaddress


class NetworkAdvanced(Lab):
    __LAB__ = "network-advanced"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Delete projects
        if _project_exists("client-app"):
            delete_project_step("client-app")
        if _project_exists("http-app"):
            delete_project_step("http-app")

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        wait_for_bootsource_step("rhel9-helloworld")

        # Run the playbook to set the static IP address for 'http'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'http' VM",
            playbook="playbooks/ge-set-static-ips.yml",
        )

    def grade(self):
        self.grade_project_exists_step("client-app")
        self.grade_project_exists_step("http-app")
        self.grade_vm_exists_step("client", "client-app")
        self.grade_vm_exists_step("http", "http-app")
        self.grade_vm_boot_source_step("client", "client-app", "rhel10")
        self.grade_vm_boot_source_step("http", "http-app", "rhel9-helloworld")

        self.grade_vm_cudn_step("client", "client-app", ["10.0.0.0", "10.0.255.255"])
        self.grade_vm_cudn_step("http", "http-app", ["10.0.0.0", "10.0.255.255"])
        self.grade_vm_ip_step("http", "http-app", "192.168.51.15")

        self.grade_network_policy_allow_step("http", "http-app", "client-app")
        self.grade_network_policy_deny_step("http", "http-app", "client-app")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Reinstall the NMState instance
        nm.reinstall_nmstate_instance()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Delete the VMs
        delete_vm_step("client", "client-app")
        delete_vm_step("http", "http-app")

        # Remove the NAD
        self.remove_nad_step("br0-network", "http-app")

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Remove the CUDN
        self.remove_cudn_step("primary-cudn")

        # Delete projects
        if _project_exists("client-app"):
            delete_project_step("client-app")
        if _project_exists("http-app"):
            delete_project_step("http-app")

        # Run the playbook to remove the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Remove static IP address for 'http' VM",
            playbook="playbooks/ge-remove-static-ips.yml",
        )

    def grade_project_exists_step(self, project_name):
        with GradingStep(f"Verify that the '{project_name}' project exists") as step:
            project = oc.selector(f"project/{project_name}")
            if not project.objects():
                step.add_error(f"The '{project_name}' project does not exist")

    def grade_vm_exists_step(self, vm_name, project_name):
        with GradingStep(
            f"Verify that the '{vm_name}' VM exists in the '{project_name}' project "
            f"and is running"
        ) as step:
            try:
                vm_status = get_vm_status(vm_name, project_name)
                if vm_status != "Running":
                    step.add_error(f"The '{vm_name}' VM is not running")
            except VmNotFoundError:
                step.add_error(f"The '{vm_name}' VM does not exist")

    def grade_vm_boot_source_step(self, vm_name, project_name, boot_source):
        with GradingStep(
            f"Verify that the '{vm_name}' VM uses the '{boot_source}' boot source"
        ) as step:
            with oc.project(project_name):
                vm = oc.selector(f"vm/{vm_name}")
                if not vm.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                else:
                    if (
                        vm.object()
                        .model.spec.dataVolumeTemplates[0]
                        .spec.sourceRef.name
                        != boot_source
                    ):
                        logging.error(
                            "vm dataVolumeTemplates:"
                            f" {vm.object().model.spec.dataVolumeTemplates}"
                        )
                        step.add_error(
                            f"The '{vm_name}' VM does not use"
                            f" the '{boot_source}' boot source"
                        )

    def grade_vm_cudn_step(self, vm_name, project_name, ip_range):
        with GradingStep(
            f"Verify that main interface for '{vm_name}' VM is connected to the "
            f"cluster UDN"
        ) as step:
            with oc.project(project_name):
                vm = oc.selector(f"vm/{vm_name}")
                if not vm.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                else:
                    try:
                        vm_ip = self._get_vm_ip(vm_name, project_name, 0)
                    except ValueError:
                        step.add_error(
                            f"The '{vm_name}' VM does not have an IP address"
                        )
                        return

                    if not vm_ip:
                        step.add_error(
                            f"The '{vm_name}' VM does not have an IP address"
                        )
                        return

                    # Check if the IP is within the specified range
                    try:
                        vm_ip_obj = ipaddress.IPv4Address(vm_ip)
                        start_ip = ipaddress.IPv4Address(ip_range[0])
                        end_ip = ipaddress.IPv4Address(ip_range[1])

                        if not (start_ip <= vm_ip_obj <= end_ip):
                            step.add_error(
                                f"The '{vm_name}' VM IP {vm_ip} is not in the "
                                f"expected range "
                                f"{ip_range[0]}-{ip_range[1]}"
                            )
                    except (ipaddress.AddressValueError, IndexError, TypeError) as e:
                        step.add_error(f"Invalid IP address or range format: {e}")

    def grade_vm_ip_step(self, vm_name, project_name, ip_address):
        with GradingStep(
            f"Verify that secondary interface for '{vm_name}' VM has the IP address "
            f"{ip_address}"
        ) as step:
            with oc.project(project_name):
                vm = oc.selector(f"vm/{vm_name}")
                if not vm.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                else:
                    try:
                        vm_ip = self._get_vm_ip(vm_name, project_name, 1)
                    except ValueError:
                        step.add_error(
                            f"The '{vm_name}' VM does not have an IP address"
                        )
                        return

                    if not vm_ip:
                        step.add_error(
                            f"The '{vm_name}' VM does not have an IP address"
                        )
                        return

                    # Check if the IP is the specified IP address
                    try:
                        vm_ip_obj = ipaddress.IPv4Address(vm_ip)
                        ip_address_obj = ipaddress.IPv4Address(ip_address)

                        if not (vm_ip_obj == ip_address_obj):
                            step.add_error(f"The '{vm_name}' VM IP is not {ip_address}")
                    except (ipaddress.AddressValueError, IndexError, TypeError) as e:
                        step.add_error(f"Invalid IP address or range format: {e}")

    def grade_network_policy_allow_step(
        self, target_vm_name, target_project_name, project_name
    ):
        with GradingStep(
            f"Verify that the workloads in the '{project_name}' namespace can "
            f"communicate with the '{target_vm_name}' VM in the "
            f"'{target_project_name}' namespace"
        ) as step:
            with oc.project(target_project_name):
                vm = oc.selector(f"vm/{target_vm_name}")
                if not vm.objects():
                    step.add_error(f"The '{target_vm_name}' VM does not exist")
                else:
                    try:
                        vm_ip = self._get_vm_ip(target_vm_name, target_project_name, 0)
                    except ValueError:
                        step.add_error(
                            f"The '{target_vm_name}' VM does not have an IP address"
                        )
                        return

                    with oc.project(project_name):
                        try:
                            oc.invoke(
                                "run",
                                [
                                    "udn-test",
                                    "-it",
                                    "--rm",
                                    "--restart=Never",
                                    "--image=image-registry.openshift-image-registry.svc:5000/openshift/tools",
                                    "--",
                                    "curl",
                                    vm_ip,
                                    "--max-time",
                                    "5",
                                ],
                            )
                        except OpenShiftPythonException as e:
                            logging.error(e)
                            step.add_error(
                                f"The workloads in the '{project_name}' namespace "
                                f"cannot "
                                f"communicate with the '{target_vm_name}' VM in the "
                                f"'{target_project_name}' namespace"
                            )

    def grade_network_policy_deny_step(
        self, target_vm_name, target_project_name, project_name
    ):
        with GradingStep(
            f"Verify that the workloads outside the '{project_name}' namespace "
            f"cannot communicate with the '{target_vm_name}' VM in the "
            f"'{target_project_name}' namespace"
        ) as step:
            with oc.project(target_project_name):
                vm = oc.selector(f"vm/{target_vm_name}")
                if not vm.objects():
                    step.add_error(f"The '{target_vm_name}' VM does not exist")
                else:
                    try:
                        vm_ip = self._get_vm_ip(target_vm_name, target_project_name, 0)
                    except ValueError:
                        step.add_error(
                            f"The '{target_vm_name}' VM does not have an IP address"
                        )
                        return

                    with oc.project(target_project_name):
                        try:
                            oc.invoke(
                                "run",
                                [
                                    "udn-test",
                                    "-it",
                                    "--rm",
                                    "--restart=Never",
                                    "--image=image-registry.openshift-image-registry.svc:5000/openshift/tools",
                                    "--",
                                    "curl",
                                    vm_ip,
                                    "--max-time",
                                    "5",
                                ],
                            )
                            step.add_error(
                                f"The workloads outside the '{project_name}' "
                                f"namespace can "
                                f"communicate with the '{target_vm_name}' VM in the "
                                f"'{target_project_name}' namespace"
                            )

                        except OpenShiftPythonException as e:
                            logging.debug(e)
                            pass

    def _get_vm_ip(self, vm_name, project_name, interface):
        with oc.project(project_name):
            vmi = oc.selector(f"vmi/{vm_name}")
            if vmi.objects():
                vm_obj = vmi.object()
                try:
                    return vm_obj.model.status.interfaces[interface].ipAddress
                except IndexError:
                    raise ValueError(f"The '{vm_name}' VM does not have an IP address")
        raise VmNotFoundError(vm_name, project_name)

    def remove_cudn_step(self, cudn_name):
        with Step("Remove the CUDN", fatal=True):
            cudn = oc.selector(f"clusteruserdefinednetwork/{cudn_name}")
            if cudn.objects():
                cudn.delete()

    def remove_nad_step(self, nad_name, nad_project):
        with Step(f"Remove the {nad_name} NAD", fatal=True):
            with oc.project(nad_project):
                nad = oc.selector(f"network-attachment-definition/{nad_name}")
                if nad.objects():
                    nad.delete()
