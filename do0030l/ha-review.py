# Content assisted with Cursor
# Copyright (c) 2024 Red Hat Training <training@redhat.com>
#
# All rights reserved.
# No warranty, explicit or implied, provided.
#
# CHANGELOG
# * Nov 11 2024 Antonio Mari Romero <amarirom@redhat.com>
#   - New Review Lab: HA Review for DO0030L
#   - Combines load balancing, node maintenance, health probes, and watchdog devices

"""
Grading module for DO0030L ha-review lab.
This module prepares the environment for the ha-review lab exercise.
"""

from labs.activities import Lab
import openshift as oc
from labs.ui.step import Step, GradingStep

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

# from rht_labs_ocpcli.services import expose_service_step

from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    wait_for_vm_status,
    delete_all_vms_step,
)

from do0030l.prefunctions import prestart, prestart_virt, prefinish

from do0030l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class HaReview(Lab):
    """
    High Availability Review Lab for DO0030L
    This lab combines concepts from load balancing, node maintenance,
    health probes, and watchdog devices for OpenShift Virtualization.
    """

    __LAB__ = "ha-review"

    def start(self):
        """
        Prepare the system for starting the lab
        """
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Wait for required bootsources to be available
        wait_for_bootsource_step("rhel10-mariadb")
        wait_for_bootsource_step("rhel10-helloworld")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create the web server VMs with the app: web label
        with Step("Create the web server VMs"):
            www1 = create_vm_object_from_datasource(
                vmname="www1",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            www2 = create_vm_object_from_datasource(
                vmname="www2",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            # Add app: web label for service selection and load balancing
            www1.model.spec.template.metadata.labels = {
                "app": "web",
            }
            www2.model.spec.template.metadata.labels = {
                "app": "web",
            }
            # Set eviction strategy to None for www1
            www2.model.spec.template.spec.evictionStrategy = "None"
            oc.apply(www1)
            oc.apply(www2)

        # Create the MariaDB VM
        with Step("Create the MariaDB VM"):
            mariadb = create_vm_object_from_datasource(
                vmname="mariadb-server",
                namespace=self.__LAB__,
                datasource="rhel10-mariadb",
            )
            oc.apply(mariadb)

        # Wait for all VMs to be ready
        with Step("Wait for the VMs to be ready"):
            wait_for_vm_status("www1", self.__LAB__, "Running")
            wait_for_vm_status("www2", self.__LAB__, "Running")
            wait_for_vm_status("mariadb-server", self.__LAB__, "Running")

    def grade(self):
        """
        Verify that the lab has been completed successfully
        """
        self.verify_web_service_exists()
        self.verify_web_route_exists()
        self.verify_vms_running()
        self.verify_readiness_probe_www1()
        # self.verify_readiness_probe_www2()
        self.verify_liveness_probe_mariadb()
        self.verify_watchdog_device_www2()
        self.verify_live_migrate_strategy()

    def finish(self):
        """
        Perform post-lab cleanup
        """
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

    def verify_web_service_exists(self):
        """Verify that the web service exists and has the correct selector"""
        msg = "Verify web service exists with app: web selector"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    service_selector = oc.selector("service/web")
                    services = service_selector.objects()
                    if not services:
                        step.add_error("web service not found")
                        return

                    service = services[0]
                    if (
                        not hasattr(service.model.spec, "selector")
                        or service.model.spec.selector.get("app") != "web"
                    ):
                        err_msg = "web service does not have app: web selector"
                        step.add_error(err_msg)
                        return

                    if (
                        not hasattr(service.model.spec, "ports")
                        or len(service.model.spec.ports) == 0
                    ):
                        err_msg = "web service does not have any ports"
                        step.add_error(err_msg)
                        return

                    port = service.model.spec.ports[0]
                    if port.port != 80 or port.targetPort != 80:
                        err_msg = (
                            f"web service ports are incorrect: "
                            f"port={port.port}, targetPort={port.targetPort}"
                        )
                        step.add_error(err_msg)
            except Exception as e:
                step.add_error(f"Failed to verify web service: {e}")

    def verify_web_route_exists(self):
        """Verify that the www route exists and has a custom cookie"""
        msg = "Verify www route exists with custom cookie"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    route_selector = oc.selector("route/www")
                    routes = route_selector.objects()
                    if not routes:
                        step.add_error("www route not found")
                        return

                    route = routes[0]
                    if (
                        not hasattr(route.model.spec, "to")
                        or route.model.spec.to.name != "web"
                    ):
                        step.add_error("www route does not point to web service")
                        return

                    has_annot = hasattr(route.model.metadata, "annotations")
                    if has_annot:
                        annot = route.model.metadata.annotations
                        cookie_name = annot.get("router.openshift.io/cookie_name")
                    else:
                        cookie_name = None

                    if not has_annot or cookie_name != "web":
                        err_msg = "www route does not have custom cookie configured"
                        step.add_error(err_msg)
            except Exception as e:
                step.add_error(f"Failed to verify www route: {e}")

    def verify_vms_running(self):
        """Verify that all three VMs are running"""
        msg = "Verify www1, www2, and mariadb-server VMs are running"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_names = ["www1", "www2", "mariadb-server"]
                    for vm_name in vm_names:
                        vm_selector = oc.selector(f"vm/{vm_name}")
                        vms = vm_selector.objects()
                        if not vms:
                            step.add_error(f"{vm_name} VM not found")
                            continue

                        vm = vms[0]
                        if (
                            not hasattr(vm.model.status, "ready")
                            or vm.model.status.ready is not True
                        ):
                            step.add_error(f"{vm_name} VM is not running")
            except Exception as e:
                step.add_error(f"Failed to verify VMs: {e}")

    def verify_readiness_probe_www1(self):
        """Verify that www1 VM has readiness probe configured"""
        msg = "Verify www1 VM has readiness probe"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/www1")
                    vms = vm_selector.objects()
                    if not vms:
                        step.add_error("www1 VM not found")
                        return

                    vm = vms[0]
                    spec = vm.model.spec.template.spec

                    # Check if readiness probe exists
                    probe = getattr(spec, "readinessProbe", None)
                    if not probe:
                        step.add_error("www1 VM does not have readiness probe")
                        return

                    # Probe exists, now check its configuration
                    http_get = getattr(probe, "httpGet", None)
                    if (
                        http_get is None
                        or getattr(http_get, "path", None) != "/healthz/"
                        or getattr(http_get, "port", None) != 80
                    ):
                        err_msg = "www1 readiness probe is not configured correctly"
                        step.add_error(err_msg)
            except Exception as e:
                step.add_error(f"Failed to verify www1 readiness probe: {e}")

    def verify_liveness_probe_mariadb(self):
        """Verify that mariadb-server VM has liveness probe configured"""
        msg = "Verify mariadb-server VM has liveness probe"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/mariadb-server")
                    vms = vm_selector.objects()
                    if not vms:
                        step.add_error("mariadb-server VM not found")
                        return

                    vm = vms[0]
                    spec = vm.model.spec.template.spec

                    # Check if liveness probe exists
                    probe = getattr(spec, "livenessProbe", None)
                    if not probe:
                        err_msg = "mariadb-server VM does not have liveness probe"
                        step.add_error(err_msg)
                        return

                    # Probe exists, now check its configuration
                    tcp_socket = getattr(probe, "tcpSocket", None)
                    if tcp_socket is None or tcp_socket.port != 3306:
                        err_msg = "mariadb liveness probe not configured correctly"
                        step.add_error(err_msg)
                        return

                    initial_delay = getattr(probe, "initialDelaySeconds", None)
                    if initial_delay is None or initial_delay != 60:
                        err_msg = (
                            f"mariadb liveness probe initialDelaySeconds "
                            f"is {initial_delay}, expected 60"
                        )
                        step.add_error(err_msg)

                    period_seconds = getattr(probe, "periodSeconds", None)
                    if period_seconds is None or period_seconds != 5:
                        err_msg = (
                            f"mariadb liveness probe periodSeconds "
                            f"is {period_seconds}, expected 5"
                        )
                        step.add_error(err_msg)
            except Exception as e:
                step.add_error(f"Failed to verify mariadb-server liveness probe: {e}")

    def verify_watchdog_device_www2(self):
        """Verify that www2 VM has watchdog device configured"""
        msg = "Verify www2 VM has watchdog device"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/www2")
                    vms = vm_selector.objects()
                    if not vms:
                        step.add_error("www2 VM not found")
                        return

                    vm = vms[0]
                    devices = vm.model.spec.template.spec.domain.devices

                    # Check if watchdog device exists
                    watchdog = getattr(devices, "watchdog", None)
                    if not watchdog:
                        err_msg = "www2 VM does not have watchdog device"
                        step.add_error(err_msg)
                        return

                    # Watchdog exists, now check its configuration
                    i6300esb = getattr(watchdog, "i6300esb", None)
                    if (
                        i6300esb is None
                        or getattr(i6300esb, "action", None) != "poweroff"
                    ):
                        err_msg = "www2 watchdog device not configured correctly"
                        step.add_error(err_msg)
            except Exception as e:
                step.add_error(f"Failed to verify www2 watchdog device: {e}")

    def verify_live_migrate_strategy(self):
        """Verify that www2 VM has LiveMigrate eviction strategy configured"""
        msg = "Verify www2 VM has LiveMigrate eviction strategy"
        with GradingStep(msg) as step:
            try:
                with oc.project(self.__LAB__):
                    vm_selector = oc.selector("vm/www2")
                    vms = vm_selector.objects()
                    if not vms:
                        step.add_error("www2 VM not found")
                        return

                    vm = vms[0]
                    template_spec = vm.model.spec.template.spec
                    if (
                        not hasattr(template_spec, "evictionStrategy")
                        or template_spec.evictionStrategy != "LiveMigrate"
                    ):
                        err_msg = "www2 VM does not have LiveMigrate eviction strategy"
                        step.add_error(err_msg)
            except Exception as e:
                err_msg = f"Failed to verify www2 eviction strategy: {e}"
                step.add_error(err_msg)
