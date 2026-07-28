from labs.activities import Lab

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
)
from labs.ui.step import Step, GradingStep

import openshift as oc

from rht_labs_ocpcli.services import expose_service_step

from do0027l.prefunctions import prestart, prestart_virt, prefinish

from do0027l.common.service import (
    create_service_object_from_template,
)

from do0027l.common.oadp import (
    create_obc_step,
    create_cloud_credentials_secret_step,
    create_dpa_step,
    delete_cloud_credentials_secret_step,
    delete_obc_step,
    delete_dpa_step,
    delete_backup_repository_step,
    delete_download_requests_step,
    delete_all_backups_step,
    delete_all_datauploads_step,
    delete_schedule_step,
    delete_all_restores_step,
    delete_all_datadownloads_step,
)

from do0027l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class OadpReview(Lab):
    __LAB__ = "oadp-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel10-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)
        with Step("Create the hello-web VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="hello-web",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )

            # Add the app label to the VM template for backup selection
            if "labels" not in vm_obj.model.metadata:
                vm_obj.model.metadata.labels = {}
            vm_obj.model.metadata.labels["app"] = "hello-web"

            # Add the app label to the VM template for service selection
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "hello-web-svc"
            oc.apply(vm_obj)

        # Create the httpd service
        with Step("Create and expose httpd service"):
            service = create_service_object_from_template(
                name="httpd",
                namespace=self.__LAB__,
                selector={"app": "hello-web-svc"},
                port=80,
                target_port=80,
                protocol="TCP",
                service_type="ClusterIP",
            )
            oc.apply(service)

        # Expose the service to create a route
        expose_service_step(
            name="httpd",
            project=self.__LAB__,
            message="Exposing httpd service to create external route",
        )

        # Create the OBC
        create_obc_step(
            obc_name="vm-review",
            namespace="openshift-adp",
            storage_class="openshift-storage.noobaa.io",
            bucket_class="noobaa-default-bucket-class",
        )

        # Create the cloud-credentials secret
        create_cloud_credentials_secret_step(
            secret_name="cloud-credentials",
            namespace="openshift-adp",
            obc_name="vm-review",
        )

        # Create the DataProtectionApplication
        create_dpa_step(
            dpa_name="oadp-review",
            namespace="openshift-adp",
            obc_name="vm-review",
            secret_name="cloud-credentials",
        )

    def grade(self):
        self.verify_httpd_service_label_step()
        self.verify_httpd_route_label_step()
        self.verify_vm_backup_schedule_step()
        self.verify_first_save_backup_step()
        self.verify_oadp_restore_project_step()
        self.verify_oadp_restore_route_step()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all restores created during the lab
        delete_all_restores_step("openshift-adp")

        # Delete all DataDownload objects
        delete_all_datadownloads_step("openshift-adp")

        # Delete the vm-daily-backup schedule
        delete_schedule_step("vm-backup", "openshift-adp")

        # Delete all backups
        delete_all_backups_step("openshift-adp")

        # Delete all data uploads
        delete_all_datauploads_step("openshift-adp")

        # Delete the backup repository
        delete_backup_repository_step("oadp-review", "openshift-adp")

        # Delete all download requests
        delete_download_requests_step("openshift-adp")

        # Delete the DataProtectionApplication
        delete_dpa_step("oadp-review", "openshift-adp")

        # Delete the cloud-credentials secret
        delete_cloud_credentials_secret_step("cloud-credentials", "openshift-adp")

        # Delete the OBC
        delete_obc_step("vm-review", "openshift-adp")

        # Delete the hello-web VM
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Delete the oadp-restore project
        delete_project_step("oadp-restore")

        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)

    def verify_httpd_service_label_step(self):
        """Verify that the httpd service includes the app: hello-web label"""
        with GradingStep("Verify httpd service has app: hello-web label") as step:
            try:
                with oc.project(self.__LAB__):
                    service_selector = oc.selector("service/httpd")
                    services = service_selector.objects()
                    if not services:
                        step.add_error("httpd service not found")
                        return

                    service = services[0]
                    if (
                        not hasattr(service.model.metadata, "labels")
                        or service.model.metadata.labels.get("app") != "hello-web"
                    ):
                        step.add_error(
                            "httpd service does not have app: hello-web label in "
                            "metadata"
                        )
            except Exception as e:
                step.add_error(f"Failed to verify httpd service: {e}")

    def verify_httpd_route_label_step(self):
        """Verify that the httpd route includes the app: hello-web label"""
        with GradingStep("Verify httpd route has app: hello-web label") as step:
            try:
                with oc.project(self.__LAB__):
                    route_selector = oc.selector("route/httpd")
                    routes = route_selector.objects()
                    if not routes:
                        step.add_error("httpd route not found")
                        return

                    route = routes[0]
                    if (
                        not hasattr(route.model.metadata, "labels")
                        or route.model.metadata.labels.get("app") != "hello-web"
                    ):
                        step.add_error(
                            "httpd route does not have app: hello-web label in metadata"
                        )
            except Exception as e:
                step.add_error(f"Failed to verify httpd route: {e}")

    def verify_vm_backup_schedule_step(self):
        """Verify that the vm-backup schedule exists and runs every day at 7 AM"""
        with GradingStep(
            "Verify vm-backup schedule exists and runs daily at 7:00 AM"
        ) as step:
            try:
                with oc.project("openshift-adp"):
                    schedule_selector = oc.selector("schedule/vm-backup")
                    schedules = schedule_selector.objects()
                    if not schedules:
                        step.add_error("vm-backup schedule not found")
                        return

                    schedule = schedules[0]
                    if (
                        not hasattr(schedule.model.spec, "schedule")
                        or schedule.model.spec.schedule != "0 7 * * *"
                    ):
                        step.add_error(
                            "vm-backup schedule does not run daily at 7 AM (0 7 * * *)"
                        )
            except Exception as e:
                step.add_error(f"Failed to verify vm-backup schedule: {e}")

    def verify_first_save_backup_step(self):
        """Verify that the first-save backup exists"""
        with GradingStep("Verify first-save backup exists") as step:
            try:
                with oc.project("openshift-adp"):
                    backup_selector = oc.selector("backup/first-save")
                    backups = backup_selector.objects()
                    if not backups:
                        step.add_error("first-save backup not found")
                        return

                    backup = backups[0]

                    if (
                        not hasattr(backup.model.spec, "includedNamespaces")
                        or self.__LAB__ not in backup.model.spec.includedNamespaces
                    ):
                        step.add_error(
                            f"first-save backup does not include {self.__LAB__} "
                            "namespace"
                        )
            except Exception as e:
                step.add_error(f"Failed to verify first-save backup: {e}")

    def verify_oadp_restore_project_step(self):
        """Verify that the oadp-restore project exists and contains the hello-web VM"""
        with GradingStep(
            "Verify oadp-restore project exists with hello-web VM"
        ) as step:
            try:
                with oc.project("oadp-restore"):
                    vm_selector = oc.selector("vm/hello-web")
                    vms = vm_selector.objects()
                    if not vms:
                        step.add_error("hello-web VM not found in oadp-restore project")
                        return
            except Exception as e:
                step.add_error(f"Failed to verify oadp-restore project and VM: {e}")

    def verify_oadp_restore_route_step(self):
        """Verify that the httpd route in oadp-restore shows the correct message"""
        with GradingStep(
            "Verify httpd route in oadp-restore shows Hello, World! message"
        ) as step:
            try:
                with oc.project("oadp-restore"):
                    route_selector = oc.selector("route/httpd")
                    routes = route_selector.objects()
                    if not routes:
                        step.add_error("httpd route not found in oadp-restore project")
                        return

                    route = routes[0]
                    if not hasattr(route.model.spec, "host"):
                        step.add_error(
                            "httpd route in oadp-restore does not have a host"
                        )
                        return

                    # Get the route host
                    host = route.model.spec.host
                    expected_message = "Hello, World! Welcome to Red Hat Training."

                    # Make HTTP request to verify the content
                    import requests
                    import time

                    # Wait a moment for the service to be ready
                    time.sleep(5)

                    try:
                        # Make HTTP request to the route
                        url = f"http://{host}"
                        response = requests.get(url, timeout=30)

                        if response.status_code != 200:
                            step.add_error(
                                f"HTTP request failed with status code: "
                                f"{response.status_code}"
                            )
                            return

                        # Check if the expected message is in the response
                        if expected_message not in response.text:
                            step.add_error(
                                f"Expected message '{expected_message}' not found in "
                                f"response. Got: {response.text[:100]}..."
                            )
                            return

                    except requests.exceptions.RequestException as e:
                        step.add_error(f"Failed to make HTTP request to route: {e}")
                        return

            except Exception as e:
                step.add_error(f"Failed to verify httpd route in oadp-restore: {e}")
