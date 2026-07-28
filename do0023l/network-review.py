# Assisted by Cursor AI

from labs.activities import Lab

import do0023l.common.nmstate as nm
from rht_labs_ocpvirt.operator import set_quickstart_menu
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_vm_step,
)
from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from do0023l.common.service import (
    create_service_object_from_template,
)
from do0023l.common.udn import (
    create_udn_namespace_step,
    delete_udn_step,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpcli.auth import as_user

from labs.ui.step import Step
import openshift as oc

from labs.ui.steps.ansible import run_playbook_step

from do0023l.prefunctions import prestart, prestart_virt, prefinish

# Import GradingStep for grading functionality
from labs.ui import GradingStep
from rht_labs_ocpvirt.vm import get_vm_status
from rht_labs_ocpvirt.errors import VmNotFoundError
import ipaddress
import subprocess


class NetworkReview(Lab):
    __LAB__ = "network-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        if _project_exists("another-udn"):
            delete_project_step("another-udn")

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        set_quickstart_menu(user_name="developer", enabled=False)

        # Deploy the OVS bridge
        nm.deploy_ovs_bridge()

        wait_for_bootsource_step("rhel9-mariadb")
        wait_for_bootsource_step("rhel9-helloworld")

        create_udn_namespace_step("another-udn", owner="developer")

        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            # Create the rhel10 VM
            with Step("Create the rhel9 Apache VM"):
                vm_obj = create_vm_object_from_datasource(
                    vmname="rhel9-apache1",
                    namespace=self.__LAB__,
                    datasource="rhel9-helloworld",
                    user="developer",
                    password="developer",
                )
                # Add the app label to the VM template for service selection
                if "labels" not in vm_obj.model.spec.template.metadata:
                    vm_obj.model.spec.template.metadata.labels = {}
                vm_obj.model.spec.template.metadata.labels["app"] = "httpd"
                oc.apply(vm_obj)

            # Create the rhel10 VM
            with Step("Create the rhel9 DB VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="rhel9-external",
                        namespace=self.__LAB__,
                        datasource="rhel9-mariadb",
                        user="developer",
                        password="developer",
                    )
                )
            # Deploy NAD
        self._create_and_setup_nad()
        # Deploy the database
        # Run the playbook to set the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'rhel10-external'",
            playbook="playbooks/ge-set-static-ips.yml",
        )

        # Add bridge interface to VM1
        run_playbook_step(
            self,
            step_message="Add bridge interface rhel9-apache1",
            playbook="playbooks/prepare_vm_network.yml",
            extra_vars={
                "ns": "network-review",
                "vm_name": "rhel9-apache1",
                "mode": "add",
            },
        )

        # Install packages and configure the apache VMs
        run_playbook_step(
            self,
            step_message="Install and configure apache1 VM",
            playbook="playbooks/ge_install_configure_frontend.yml",
            extra_vars={
                "vm_name": "rhel9-apache1",
                "ns": self.__LAB__,
            },
        )
        run_playbook_step(
            self,
            step_message="Remove bridge interface rhel9-apache1",
            playbook="playbooks/prepare_vm_network.yml",
            extra_vars={
                "ns": "network-review",
                "vm_name": "rhel9-apache1",
                "mode": "remove",
            },
        )

        # Add bridge interface to MariaDB VM
        run_playbook_step(
            self,
            step_message="Add bridge interface rhel9-external",
            playbook="playbooks/prepare_vm_network.yml",
            extra_vars={
                "ns": "network-review",
                "vm_name": "rhel9-external",
                "mode": "add",
            },
        )
        # Configure the mariadb VM
        run_playbook_step(
            self,
            step_message="Configure the mariadb VM",
            playbook="playbooks/ge_install_configure_backend.yml",
            extra_vars={
                "vm_name": "rhel9-external",
                "ns": self.__LAB__,
            },
        )
        run_playbook_step(
            self,
            step_message="Remove bridge interface MariaDB VM",
            playbook="playbooks/prepare_vm_network.yml",
            extra_vars={
                "ns": "network-review",
                "vm_name": "rhel9-external",
                "mode": "remove",
            },
        )

        # Create the httpd service
        with Step("Create httpd service"):
            service = create_service_object_from_template(
                name="httpd",
                namespace=self.__LAB__,
                selector={"app": "httpd"},
                port=80,
                target_port=80,
                protocol="TCP",
                service_type="ClusterIP",
            )
            oc.apply(service)
        # Run the playbook to set the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Set static IP address for 'rhel10-external'",
            playbook="playbooks/ge-set-static-ips.yml",
        )

    def grade(self):
        self.grade_udn_exists_step("another-udn", "primary-udn", "10.0.0.32/27")
        self.grade_vm_configuration_step(
            "another-udn", "rhel9-isolated", "rhel9-helloworld", "u1.small", "10Gi"
        )
        self.grade_mariadb_service_step(
            self.__LAB__, "mariadb", {"app": "mariadb"}, 3306, 3306
        )
        self.grade_mariadb_endpoints_step(self.__LAB__, "mariadb")
        self.grade_httpd_route_step(self.__LAB__, "httpd-route", "httpd", "edge")
        self.grade_external_vm_network_interface_step(
            self.__LAB__,
            "rhel9-external",
            "br0-network",
            "00:00:00:00:00:01",
            "virtio",
        )
        self.grade_route_accessibility_step(self.__LAB__, "httpd-route")
        self.grade_ssh_loadbalancer_connectivity_step(
            self.__LAB__, "rhel9-apache1", "192.168.50.22", 22000
        )
        self.grade_database_backup_step("utility", "server.srv", "backup_db.sql")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the VMs
        delete_vm_step("rhel9-apache1", self.__LAB__)
        delete_vm_step("rhel9-external", self.__LAB__)

        # Remove the NAD
        self.remove_nad_step("br0-network", self.__LAB__)

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        if _project_exists(self.__LAB__):
            delete_udn_step(self.__LAB__, "primary-udn")
            delete_project_step(self.__LAB__)
        if _project_exists("another-udn"):
            # delete_udn_step("another-udn", "primary-udn")
            delete_project_step("another-udn")
        # Run the playbook to remove the static IP address for 'rhel10-external'
        run_playbook_step(
            self,
            step_message="Remove static IP address for 'rhel10-external'",
            playbook="playbooks/ge-remove-static-ips.yml",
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
                            '\n"netAttachDefName": "network-review/br0-network",'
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

    def grade_udn_exists_step(self, namespace, udn_name, expected_subnet):
        """Verify that the UDN exists in namespace with correct subnet.

        Args:
            namespace: The namespace where UDN should exist
            udn_name: The name of the UDN
            expected_subnet: The expected subnet in CIDR format
        """
        with GradingStep(
            f"Verify that the '{udn_name}' UDN is created in the '{namespace}' "
            f"namespace with the {expected_subnet} subnet"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if the UDN exists
                    udn_selector = oc.selector(f"userdefinednetwork/{udn_name}")
                    if not udn_selector.objects():
                        step.add_error(
                            f"The '{udn_name}' UDN does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        return

                    # Get the UDN object
                    udn = udn_selector.object()

                    # Check the subnet configuration
                    try:
                        subnets = udn.model.spec.layer2.subnets

                        if not subnets or expected_subnet not in subnets:
                            step.add_error(
                                f"The '{udn_name}' UDN does not have the correct "
                                f"subnet. Expected: {expected_subnet}, "
                                f"Found: {subnets}"
                            )

                        # Verify it's a valid CIDR
                        try:
                            network = ipaddress.ip_network(expected_subnet)
                            # Verify the network address and prefix
                            if str(network) != expected_subnet:
                                step.add_error(
                                    f"The subnet is not properly formatted. "
                                    f"Expected: {expected_subnet}, "
                                    f"Found: {str(network)}"
                                )
                        except ValueError as e:
                            step.add_error(f"Invalid subnet format: {e}")

                    except AttributeError as e:
                        step.add_error(
                            f"Unable to verify UDN subnet configuration: {e}"
                        )

            except Exception as e:
                step.add_error(f"Error accessing '{namespace}' namespace or UDN: {e}")

    def grade_vm_configuration_step(
        self, namespace, vm_name, boot_source, instance_type, disk_size
    ):
        """Verify that VM exists with correct configuration.

        Args:
            namespace: The namespace where VM should exist
            vm_name: The name of the VM
            boot_source: Expected boot source name
            instance_type: Expected instance type
            disk_size: Expected disk size
        """
        with GradingStep(
            f"Verify that the '{vm_name}' VM was created in the "
            f"'{namespace}' project with correct configuration"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if the VM exists
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if not vm_selector.objects():
                        step.add_error(
                            f"The '{vm_name}' VM does not exist in the "
                            f"'{namespace}' project"
                        )
                        return

                    vm = vm_selector.object()

                    # Check boot source
                    try:
                        actual_boot_source = vm.model.spec.dataVolumeTemplates[
                            0
                        ].spec.sourceRef.name
                        if actual_boot_source != boot_source:
                            step.add_error(
                                f"The '{vm_name}' VM does not use the "
                                f"'{boot_source}' boot volume. "
                                f"Found: {actual_boot_source}"
                            )
                    except (AttributeError, IndexError, KeyError) as e:
                        step.add_error(f"Unable to verify VM boot source: {e}")

                    # Check instance type
                    try:
                        actual_instance_type = vm.model.spec.instancetype.name
                        if actual_instance_type != instance_type:
                            step.add_error(
                                f"The '{vm_name}' VM does not use the "
                                f"'{instance_type}' instance type. "
                                f"Found: {actual_instance_type}"
                            )
                    except (AttributeError, KeyError) as e:
                        step.add_error(f"Unable to verify VM instance type: {e}")

                    # Check disk size
                    try:
                        actual_disk_size = vm.model.spec.dataVolumeTemplates[
                            0
                        ].spec.storage.resources.requests.storage
                        if actual_disk_size != disk_size:
                            step.add_error(
                                f"The '{vm_name}' VM disk size is not {disk_size}. "
                                f"Found: {actual_disk_size}"
                            )
                    except (AttributeError, IndexError, KeyError) as e:
                        step.add_error(f"Unable to verify VM disk size: {e}")

                    # Optionally check if VM is running
                    try:
                        vm_status = get_vm_status(vm_name, namespace)
                        if vm_status != "Running":
                            step.add_error(
                                f"The '{vm_name}' VM is not running. "
                                f"Status: {vm_status}"
                            )
                    except VmNotFoundError:
                        step.add_error("Unable to get VM status")
                    except Exception:
                        # Non-fatal: VM might be starting
                        pass

            except Exception as e:
                step.add_error(f"Error accessing '{namespace}' project or VM: {e}")

    def grade_mariadb_service_step(
        self, namespace, service_name, selector, port, target_port
    ):
        """Verify that the service is created with correct configuration.

        Args:
            namespace: The namespace where service should exist
            service_name: The name of the service
            selector: Expected service selector dictionary
            port: Expected service port
            target_port: Expected target port
        """
        with GradingStep(
            f"Verifying that the '{service_name}' service was created correctly"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if the service exists
                    service_selector = oc.selector(f"service/{service_name}")
                    if not service_selector.objects():
                        step.add_error(
                            f"The '{service_name}' service does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        return

                    service = service_selector.object()

                    # Check service selector
                    try:
                        actual_selector = service.model.spec.selector
                        for key, value in selector.items():
                            if not actual_selector or actual_selector.get(key) != value:
                                step.add_error(
                                    f"The '{service_name}' service selector is "
                                    f"incorrect. Expected: {selector}, "
                                    f"Found: {actual_selector}"
                                )
                                break
                    except AttributeError as e:
                        step.add_error(f"Unable to verify service selector: {e}")

                    # Check service ports
                    try:
                        ports = service.model.spec.ports
                        if not ports:
                            step.add_error(
                                f"The '{service_name}' service has no ports defined"
                            )
                        else:
                            port_found = False
                            for p in ports:
                                if p.port == port and p.targetPort == target_port:
                                    port_found = True
                                    break
                            if not port_found:
                                step.add_error(
                                    f"The '{service_name}' service does not have the "
                                    f"correct port configuration. Expected: "
                                    f"port={port}, targetPort={target_port}"
                                )
                    except AttributeError as e:
                        step.add_error(f"Unable to verify service ports: {e}")

            except Exception as e:
                step.add_error(f"Error accessing '{service_name}' service: {e}")

    def grade_mariadb_endpoints_step(self, namespace, service_name):
        """Verify that the service has endpoints.

        Args:
            namespace: The namespace where service exists
            service_name: The name of the service
        """
        with GradingStep(
            f"Verifying that the '{service_name}' service has endpoints"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if endpoints exist
                    endpoints_selector = oc.selector(f"endpoints/{service_name}")
                    if not endpoints_selector.objects():
                        step.add_error(
                            f"The '{service_name}' service does not have endpoints"
                        )
                        return

                    endpoints = endpoints_selector.object()

                    # Check if endpoints have addresses
                    try:
                        subsets = endpoints.model.subsets
                        if not subsets:
                            step.add_error(
                                f"The '{service_name}' service endpoints have "
                                f"no subsets"
                            )
                        else:
                            has_addresses = False
                            for subset in subsets:
                                if subset.addresses and len(subset.addresses) > 0:
                                    has_addresses = True
                                    break
                            if not has_addresses:
                                step.add_error(
                                    f"The '{service_name}' service endpoints have no "
                                    f"pod addresses"
                                )
                    except AttributeError as e:
                        step.add_error(f"Unable to verify endpoints: {e}")

            except Exception as e:
                step.add_error(f"Error accessing '{service_name}' endpoints: {e}")

    def grade_httpd_route_step(
        self, namespace, route_name, service_name, tls_termination
    ):
        """Verify that the httpd-route is created with correct configuration.

        Args:
            namespace: The namespace where route should exist
            route_name: The name of the route
            service_name: The name of the service it points to
            tls_termination: Expected TLS termination type
        """
        with GradingStep(
            f"Verifying that the '{route_name}' was created correctly"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if the route exists
                    route_selector = oc.selector(f"route/{route_name}")
                    if not route_selector.objects():
                        step.add_error(
                            f"The '{route_name}' does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        return

                    route = route_selector.object()

                    # Check service name
                    try:
                        actual_service_name = route.model.spec.to.name
                        if actual_service_name != service_name:
                            step.add_error(
                                f"The '{route_name}' does not point to the correct "
                                f"service. Expected: {service_name}, "
                                f"Found: {actual_service_name}"
                            )
                    except AttributeError as e:
                        step.add_error(f"Unable to verify route service: {e}")

                    # Check TLS termination
                    try:
                        actual_tls = route.model.spec.tls
                        if not actual_tls:
                            step.add_error(
                                f"The '{route_name}' does not have TLS configured"
                            )
                        elif actual_tls.termination != tls_termination:
                            step.add_error(
                                f"The '{route_name}' TLS termination is incorrect. "
                                f"Expected: {tls_termination}, "
                                f"Found: {actual_tls.termination}"
                            )
                    except AttributeError as e:
                        step.add_error(f"Unable to verify TLS configuration: {e}")

            except Exception as e:
                step.add_error(f"Error accessing '{route_name}': {e}")

    def grade_external_vm_network_interface_step(
        self, namespace, vm_name, nad_name, expected_mac, expected_model
    ):
        """Verify that rhel9-external VM has correct second network interface.

        Args:
            namespace: The namespace where VM exists
            vm_name: The name of the VM
            nad_name: The name of the NAD in the format "namespace/name"
            expected_mac: Expected MAC address for the second interface
            expected_model: Expected network model for the second interface
        """
        with GradingStep(
            f"Verifying that '{vm_name}' VM has correct second network "
            f"interface configuration"
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if the VM exists
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if not vm_selector.objects():
                        step.add_error(
                            f"The '{vm_name}' VM does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        return

                    vm = vm_selector.object()

                    # Check network interfaces
                    try:
                        interfaces = (
                            vm.model.spec.template.spec.domain.devices.interfaces
                        )
                        networks = vm.model.spec.template.spec.networks

                        if not interfaces or len(interfaces) < 2:
                            step.add_error(
                                f"The '{vm_name}' VM does not have a second "
                                f"network interface"
                            )
                            return

                        if not networks or len(networks) < 2:
                            step.add_error(
                                f"The '{vm_name}' VM does not have a second "
                                f"network configuration"
                            )
                            return

                        # Find the second interface (not the default one)
                        second_interface_found = False
                        correct_config = True
                        error_messages = []

                        for i, interface in enumerate(interfaces):
                            # Skip the default/primary interface
                            if interface.name == "default":
                                continue

                            # Check if this interface has the correct configuration
                            # Check MAC address
                            if hasattr(interface, "macAddress"):
                                if interface.macAddress != expected_mac:
                                    error_messages.append(
                                        f"Incorrect MAC address. Expected: "
                                        f"{expected_mac}, Found: "
                                        f"{interface.macAddress}"
                                    )
                                    correct_config = False
                            else:
                                error_messages.append(
                                    "Second interface does not have a MAC "
                                    "address configured"
                                )
                                correct_config = False

                            # Check model (should be virtio)
                            if hasattr(interface, "model"):
                                if interface.model != expected_model:
                                    error_messages.append(
                                        f"Incorrect network model. Expected: "
                                        f"{expected_model}, Found: {interface.model}"
                                    )
                                    correct_config = False
                            else:
                                error_messages.append(
                                    "Second interface does not have a model specified"
                                )
                                correct_config = False

                            # Find the corresponding network configuration
                            network_name = interface.name
                            network_found = False
                            for network in networks:
                                if network.name == network_name:
                                    network_found = True
                                    # Check if it uses the correct NAD
                                    if hasattr(network, "multus"):
                                        nad = network.multus.networkName
                                        expected_nad = nad_name
                                        if nad != expected_nad:
                                            error_messages.append(
                                                f"Incorrect network attachment. "
                                                f"Expected: {expected_nad}, "
                                                f"Found: {nad}"
                                            )
                                            correct_config = False
                                    else:
                                        error_messages.append(
                                            "Second network does not use multus "
                                            "configuration"
                                        )
                                        correct_config = False
                                    break

                            if not network_found:
                                error_messages.append(
                                    f"No network configuration found for "
                                    f"interface '{network_name}'"
                                )
                                correct_config = False

                            second_interface_found = True
                            break

                        if not second_interface_found:
                            step.add_error(
                                "No second network interface found (besides default)"
                            )
                        elif not correct_config:
                            for msg in error_messages:
                                step.add_error(msg)

                    except (AttributeError, IndexError) as e:
                        step.add_error(
                            f"Unable to verify VM network configuration: {e}"
                        )

            except Exception as e:
                step.add_error(f"Error accessing '{vm_name}' VM configuration: {e}")

    def grade_route_accessibility_step(self, namespace, route_name):
        """Verify that the httpd route is accessible from workstation."""
        with GradingStep(
            f"Verifying that the '{route_name}' route is accessible from workstation"
        ) as step:
            try:
                with oc.project(namespace):
                    # Get the route URL
                    route_selector = oc.selector(f"route/{route_name}")
                    if not route_selector.objects():
                        step.add_error(
                            f"Cannot test route accessibility: '{route_name}' "
                            f"does not exist"
                        )
                        return

                    route = route_selector.object()

                    # Get the route host/URL
                    try:
                        route_host = route.model.spec.host
                        if not route_host:
                            step.add_error("The route does not have a host configured")
                            return

                        # Determine the protocol based on TLS configuration
                        protocol = "https"
                        if hasattr(route.model.spec, "tls"):
                            if route.model.spec.tls:
                                protocol = "https"
                            else:
                                protocol = "http"
                        else:
                            protocol = "http"

                        route_url = f"{protocol}://{route_host}"

                        # Test route accessibility using curl
                        try:
                            # Use curl with appropriate options
                            # -k: Allow insecure SSL (for self-signed certs)
                            # -s: Silent mode
                            # -o /dev/null: Discard output
                            # -w "%{http_code}": Output only HTTP status code
                            # --connect-timeout 10: Timeout after 10 seconds
                            result = subprocess.run(
                                [
                                    "curl",
                                    "-k",
                                    "-s",
                                    "-o",
                                    "/dev/null",
                                    "-w",
                                    "%{http_code}",
                                    "--connect-timeout",
                                    "10",
                                    route_url,
                                ],
                                capture_output=True,
                                text=True,
                                timeout=15,
                            )

                            http_code = result.stdout.strip()

                            # Check if we got a successful response
                            if result.returncode != 0:
                                step.add_error(
                                    f"Failed to connect to route {route_url}. "
                                    f"curl returned error code: {result.returncode}"
                                )
                            elif http_code not in [
                                "200",
                                "301",
                                "302",
                                "303",
                                "307",
                                "308",
                            ]:
                                step.add_error(
                                    f"Route {route_url} is not accessible. "
                                    f"HTTP status code: {http_code}"
                                )

                            # Optional: Check if the response contains expected content
                            # Run curl again to get the actual content
                            content_result = subprocess.run(
                                [
                                    "curl",
                                    "-k",
                                    "-s",
                                    "-L",
                                    "--connect-timeout",
                                    "10",
                                    route_url,
                                ],
                                capture_output=True,
                                text=True,
                                timeout=15,
                            )

                            if content_result.returncode == 0:
                                content = content_result.stdout
                                # Check for expected content in the response
                                if "Famous Quotes" not in content:
                                    step.add_error(
                                        "Route is accessible but does not return "
                                        "expected content (Famous Quotes application)"
                                    )

                        except subprocess.TimeoutExpired:
                            step.add_error(f"Connection to route {route_url} timed out")
                        except Exception as e:
                            step.add_error(f"Error testing route accessibility: {e}")

                    except AttributeError as e:
                        step.add_error(f"Unable to get route URL: {e}")

            except Exception as e:
                step.add_error(f"Error verifying route accessibility: {e}")

    def grade_ssh_loadbalancer_connectivity_step(
        self, namespace, vm_name, expected_ip, expected_port
    ):
        """Verify SSH connectivity to apache1 VM via LoadBalancer service."""
        with GradingStep(
            f"Verifying SSH connectivity to {vm_name} VM via LoadBalancer service"
        ) as step:
            try:
                with oc.project(namespace):
                    # Find the LoadBalancer service with name
                    # containing "loadbalancer-ssh"
                    services = oc.selector("service").objects()
                    lb_service = None
                    lb_ip = None
                    lb_port = None

                    for service in services:
                        try:
                            # Check if it's a LoadBalancer type with name
                            # containing "loadbalancer-ssh"
                            service_name = service.model.metadata.name
                            if (
                                service.model.spec.type == "LoadBalancer"
                                and "loadbalancer-ssh" in service_name
                            ):
                                lb_service = service

                                # Get the port configuration
                                ports = service.model.spec.ports
                                if ports and len(ports) > 0:
                                    # Get the first port (should be SSH port)
                                    lb_port = ports[0].port

                                # Get external IP from LoadBalancer status
                                status = service.model.status
                                if hasattr(status, "loadBalancer"):
                                    lb = status.loadBalancer
                                    if hasattr(lb, "ingress"):
                                        ingress = lb.ingress
                                        if ingress and len(ingress) > 0:
                                            lb_ip = ingress[0].ip
                                break
                        except AttributeError:
                            continue

                    if not lb_service:
                        step.add_error(
                            f"No LoadBalancer service with name containing "
                            f"'loadbalancer-ssh' found in the '{namespace}' "
                            f"namespace"
                        )
                        return

                    if not lb_ip:
                        step.add_error(
                            "LoadBalancer service exists but no external IP "
                            "assigned. MetalLB might not be configured properly"
                        )
                        return

                    if not lb_port:
                        step.add_error(
                            "LoadBalancer service exists but no port configured"
                        )
                        return

                    # Test SSH connectivity using the LoadBalancer service configuration
                    test_ip = lb_ip
                    test_port = lb_port

                    # # Log the service details for debugging
                    # print(
                    #     f"Testing SSH connectivity to {vm_name} VM via "
                    #     f"LoadBalancer service"
                    # )
                    # print(f"LoadBalancer IP: {test_ip}, Port: {test_port}")

                    # Test SSH connectivity to the rhel9-apache1 VM
                    try:
                        # Use ssh with specific options to test connectivity
                        # -o BatchMode=yes: Non-interactive mode
                        # -o StrictHostKeyChecking=no: Accept any host key
                        # -o ConnectTimeout=10: Timeout after 10 seconds
                        # -o PasswordAuthentication=no: Don't try password auth
                        # echo "Connection successful": Test command to run if connected
                        result = subprocess.run(
                            [
                                "ssh",
                                "-o",
                                "BatchMode=yes",
                                "-o",
                                "StrictHostKeyChecking=no",
                                "-o",
                                "ConnectTimeout=10",
                                "-o",
                                "PasswordAuthentication=no",
                                "-p",
                                str(test_port),
                                f"developer@{test_ip}",
                                "echo 'Connection successful'",
                            ],
                            capture_output=True,
                            text=True,
                            timeout=15,
                        )

                        # Check the result
                        # Note: SSH will return 255 for connection refused/timeout
                        # Return code 0 means successful connection
                        # and command execution
                        # Return code 1 might mean permission denied
                        # (but connection works)
                        if result.returncode == 255:
                            step.add_error(
                                f"Cannot connect to {vm_name} VM via SSH LoadBalancer "
                                f"service at {test_ip}:{test_port}. Connection refused "
                                f"or timed out"
                            )
                        elif "Connection refused" in result.stderr:
                            step.add_error(
                                f"SSH connection to {vm_name} VM refused at "
                                f"{test_ip}:{test_port}"
                            )
                        elif "Connection timed out" in result.stderr:
                            step.add_error(
                                f"SSH connection to {vm_name} VM timed out at "
                                f"{test_ip}:{test_port}"
                            )
                        elif "No route to host" in result.stderr:
                            step.add_error(
                                f"No route to host {test_ip}:{test_port} for "
                                f"{vm_name} VM"
                            )
                        elif result.returncode == 0:
                            # Connection successful - verify it's actually the
                            # apache1 VM
                            if "Connection successful" not in result.stdout:
                                step.add_error(
                                    f"SSH connection established but command "
                                    f"execution failed on {vm_name} VM"
                                )
                        # Note: Permission denied (returncode 1) still means the
                        # LoadBalancer service is working correctly

                        # Verify the LoadBalancer configuration matches
                        # expectations. Log differences but don't fail if the
                        # service is working
                        if expected_ip and lb_ip != expected_ip:
                            print(
                                f"Note: LoadBalancer IP differs from expected. "
                                f"Expected: {expected_ip}, Actual: {lb_ip}"
                            )
                        if expected_port and lb_port != expected_port:
                            print(
                                f"Note: LoadBalancer port differs from expected. "
                                f"Expected: {expected_port}, Actual: {lb_port}"
                            )

                    except subprocess.TimeoutExpired:
                        step.add_error(
                            f"SSH connection to {test_ip}:{test_port} timed out"
                        )
                    except Exception as e:
                        step.add_error(f"Error testing SSH connectivity: {e}")

            except Exception as e:
                step.add_error(f"Error verifying SSH LoadBalancer connectivity: {e}")

    def grade_database_backup_step(self, jump_host, target_server, backup_filename):
        """Verify database backup exists on server.srv machine."""
        with GradingStep(f"Verifying database backup on {target_server}") as step:
            try:
                # Test SSH connectivity to server.srv through utility jump host
                # and check for backup file
                try:
                    # First, test SSH connectivity to server.srv via jump host
                    # Use ssh with -J option for jump host
                    connectivity_result = subprocess.run(
                        [
                            "ssh",
                            "-o",
                            "BatchMode=yes",
                            "-o",
                            "StrictHostKeyChecking=no",
                            "-o",
                            "ConnectTimeout=10",
                            "-o",
                            "PasswordAuthentication=no",
                            "-J",
                            jump_host,
                            target_server,
                            "exit",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )

                    # Check connectivity first
                    if connectivity_result.returncode == 255:
                        step.add_error(
                            f"Cannot connect to {target_server} via {jump_host} "
                            f"jump host. Connection refused or timed out"
                        )
                        return
                    elif "Connection refused" in connectivity_result.stderr:
                        step.add_error(f"SSH connection to {target_server} refused")
                        return
                    elif "Connection timed out" in connectivity_result.stderr:
                        step.add_error(f"SSH connection to {target_server} timed out")
                        return

                    # Now check for the backup file
                    # Run ls -la backup_db.sql to check file existence and size
                    file_check_result = subprocess.run(
                        [
                            "ssh",
                            "-o",
                            "StrictHostKeyChecking=no",
                            "-o",
                            "ConnectTimeout=10",
                            "-J",
                            jump_host,
                            target_server,
                            "ls",
                            "-la",
                            backup_filename,
                        ],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )

                    if file_check_result.returncode != 0:
                        stderr = file_check_result.stderr
                        if "No such file or directory" in stderr:
                            step.add_error(
                                f"The {backup_filename} file does not exist on "
                                f"{target_server}"
                            )
                        else:
                            step.add_error(f"Error checking backup file: {stderr}")
                        return

                    # Parse the ls output to check file size
                    output = file_check_result.stdout.strip()
                    if output:
                        # ls -la output format:
                        # permissions links owner group size date time name
                        # Example: -rw-r--r-- 1 student student 524288
                        # Sep 16 10:30 backup_db.sql
                        parts = output.split()
                        if len(parts) >= 5:
                            try:
                                file_size = int(parts[4])
                                if file_size == 0:
                                    step.add_error(
                                        f"The {backup_filename} file exists but "
                                        f"is empty"
                                    )
                                # Optionally check for minimum expected size
                                elif file_size < 100:
                                    step.add_error(
                                        f"The {backup_filename} file is too small "
                                        f"({file_size} bytes). It may not "
                                        f"contain a valid database backup"
                                    )
                            except (ValueError, IndexError):
                                # Could not parse file size, but file exists
                                pass

                    # Additional check: verify the file contains SQL data
                    content_check_result = subprocess.run(
                        [
                            "ssh",
                            "-o",
                            "StrictHostKeyChecking=no",
                            "-o",
                            "ConnectTimeout=10",
                            "-J",
                            jump_host,
                            target_server,
                            "head",
                            "-n",
                            "5",
                            backup_filename,
                        ],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )

                    if content_check_result.returncode == 0:
                        content = content_check_result.stdout
                        # Check for typical mysqldump header content
                        if content and len(content.strip()) > 0:
                            # Look for common mysqldump signatures
                            expected_patterns = [
                                "MySQL dump",
                                "MariaDB dump",
                                "-- MySQL",
                                "-- MariaDB",
                                "CREATE DATABASE",
                                "CREATE TABLE",
                            ]

                            has_valid_content = False
                            for pattern in expected_patterns:
                                if pattern in content:
                                    has_valid_content = True
                                    break

                            if not has_valid_content and "--" not in content:
                                step.add_error(
                                    f"The {backup_filename} file does not appear "
                                    f"to contain valid MySQL/MariaDB backup data"
                                )
                        else:
                            step.add_error(
                                f"The {backup_filename} file appears to be empty"
                            )

                except subprocess.TimeoutExpired:
                    step.add_error(
                        f"Connection to {target_server} via {jump_host} jump "
                        f"host timed out"
                    )
                except Exception as e:
                    step.add_error(
                        f"Error checking database backup on {target_server}: {e}"
                    )

            except Exception as e:
                step.add_error(f"Error verifying database backup: {e}")
