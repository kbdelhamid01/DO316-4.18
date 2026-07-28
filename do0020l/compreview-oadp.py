# Assisted by Cursor AI

from labs.activities import Lab
from labs.ui.step import Step
from labs.ui import GradingStep
import openshift as oc
import requests
import urllib3

from rht_labs_ocpcli.services import expose_service_step

from do0020l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpvirt.operator import wait_for_bootsource_step

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
    get_vm_status,
)
from rht_labs_ocpvirt.errors import VmNotFoundError

from do0020l.common.service import (
    create_service_object_from_template,
)

from do0020l.prefunctions import prestart, prestart_virt, prefinish

from do0020l.common.oadp import (
    delete_cloud_credentials_secret_step,
    delete_obc_step,
    delete_dpa_step,
    delete_backup_repository_step,
    delete_download_requests_step,
    delete_all_backups_step,
    delete_all_datauploads_step,
    delete_all_restores_step,
    delete_all_datadownloads_step,
)


class CompReviewOadp(Lab):
    __LAB__ = "compreview-oadp"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel10-helloworld")

        # Create the compreview-volume project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        create_project_step(self.__LAB__)

        # Create the xorark VM
        with Step("Create the xorark VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="xorark",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )

            # Add the app label to the VM template for backup selection
            if "labels" not in vm_obj.model.metadata:
                vm_obj.model.metadata.labels = {}
            vm_obj.model.metadata.labels["app"] = "xorark"

            # Add the app label to the VM template for service selection
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "xorark-svc"
            oc.apply(vm_obj)

        # Create the xorark service
        with Step("Create the xorark service"):
            service = create_service_object_from_template(
                name="xorark",
                namespace=self.__LAB__,
                selector={"app": "xorark-svc"},
                port=80,
                target_port=80,
                protocol="TCP",
                service_type="ClusterIP",
            )
            if "labels" not in service.model.spec.template.metadata:
                service.model.metadata.labels = {}
            service.model.metadata.labels["app"] = "xorark"
            oc.apply(service)

        # Expose the service to create a route
        expose_service_step(
            name="xorark",
            project=self.__LAB__,
            message="Exposing xorark service to create external route",
        )

        with Step("Label the xorark route") as step:
            with oc.project(self.__LAB__):
                route = oc.selector("route/xorark")
                if route.objects():
                    route.label({"app": "xorark"})
                else:
                    step.add_error("xorark route not found")

    def grade(self):
        self.grade_obc_exists_step("xorark", "openshift-adp")
        self.grade_dpa_exists_step("oadp-backup", "openshift-adp")
        self.grade_backup_storage_location_step("oadp-backup", "openshift-adp")
        self.grade_backup_exists_step("xorark", "openshift-adp")
        self.grade_restore_exists_step("openshift-adp", "xorark")
        self.grade_vm_running_step("xorark", "compreview-restore")
        self.grade_route_works_step(
            "http://xorark-compreview-restore.apps.ocp4.example.com",
            "Hello, World!",
        )

    def _add_obc_error_message(self, step):
        """Add error message for OBC-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 4 "
            "'Creating and Restoring Backups of Virtual Machines in Red Hat "
            "OpenShift Virtualization' in the DO256 course to reinforce your "
            "understanding about how to create an OBC"
        )

    def _add_dpa_error_message(self, step):
        """Add error message for DPA-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 4 "
            "'Creating and Restoring Backups of Virtual Machines in Red Hat "
            "OpenShift Virtualization' in the DO256 course to reinforce your "
            "understanding about how to create a DPA"
        )

    def _add_backup_error_message(self, step):
        """Add error message for backup-related issues."""
        step.add_error(
            "Consider revisiting the fifth section in chapter 4 "
            "'Creating and Restoring Backups of Virtual Machines in Red Hat "
            "OpenShift Virtualization' in the DO256 course to reinforce your "
            "understanding about how to create a backup"
        )

    def _add_restore_error_message(self, step):
        """Add error message for restore-related issues."""
        step.add_error(
            "Consider revisiting the seventh section in chapter 4 "
            "'Creating and Restoring Backups of Virtual Machines in Red Hat "
            "OpenShift Virtualization' in the DO256 course to reinforce your "
            "understanding about how to create a restore"
        )

    def _add_restore_vm_error_message(self, step):
        """Add error message for VM restore-related issues."""
        step.add_error(
            "Consider revisiting the seventh section in chapter 4 "
            "'Creating and Restoring Backups of Virtual Machines in Red Hat "
            "OpenShift Virtualization' in the DO256 course to reinforce your "
            "understanding about how to restore a VM from a backup"
        )

    def grade_obc_exists_step(self, obc_name, namespace):
        """Grade that the OBC exists in the specified namespace."""
        with GradingStep(
            f"Verify that the '{obc_name}' OBC exists in the '{namespace}' namespace"
        ) as step:
            try:
                with oc.project(namespace):
                    obc_selector = oc.selector(f"obc/{obc_name}")
                    if not obc_selector.objects():
                        step.add_error(
                            f"The '{obc_name}' OBC does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        self._add_obc_error_message(step)
            except Exception:
                step.add_error(f"Failed to check OBC '{obc_name}'")
                self._add_obc_error_message(step)

    def grade_dpa_exists_step(self, dpa_name, namespace):
        """Grade that the DPA exists and has status Condition: Reconciled."""
        with GradingStep(
            f"Verify that the '{dpa_name}' DPA exists in the "
            f"'{namespace}' namespace with status 'Condition: Reconciled'"
        ) as step:
            try:
                with oc.project(namespace):
                    dpa_selector = oc.selector(f"dpa/{dpa_name}")
                    if not dpa_selector.objects():
                        step.add_error(
                            f"The '{dpa_name}' DPA does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        self._add_dpa_error_message(step)
                        return

                    dpa = dpa_selector.object()
                    dpa_dict = dpa.as_dict()

                    # Check status.conditions for Reconciled condition
                    status = dpa_dict.get("status", {})
                    conditions = status.get("conditions", [])

                    reconciled_found = False
                    for condition in conditions:
                        if condition.get("type") == "Reconciled":
                            reconciled_found = True
                            if condition.get("status") != "True":
                                step.add_error(
                                    f"The '{dpa_name}' DPA condition "
                                    f"'Reconciled' is not True"
                                )
                                self._add_dpa_error_message(step)
                            break

                    if not reconciled_found:
                        step.add_error(
                            f"The '{dpa_name}' DPA does not have a "
                            f"'Reconciled' condition"
                        )
                        self._add_dpa_error_message(step)
            except Exception:
                step.add_error(f"Failed to check DPA '{dpa_name}'")
                self._add_dpa_error_message(step)

    def grade_backup_storage_location_step(self, bsl_prefix, namespace):
        """Grade that a BackupStorageLocation exists with Phase: Available.
        The name can be the prefix or prefix followed by a dash and number.
        """
        with GradingStep(
            f"Verify that a BackupStorageLocation with prefix '{bsl_prefix}' "
            f"exists in the '{namespace}' namespace with Phase: Available"
        ) as step:
            try:
                with oc.project(namespace):
                    bsl_selector = oc.selector("backupstoragelocation")
                    bsl_objects = bsl_selector.objects()

                    if not bsl_objects:
                        step.add_error(
                            f"No BackupStorageLocation found in the "
                            f"'{namespace}' namespace"
                        )
                        self._add_dpa_error_message(step)
                        return

                    # Find a BSL that matches the prefix pattern
                    matching_bsl = None
                    for bsl in bsl_objects:
                        bsl_name = bsl.model.metadata.name
                        # Check if name matches prefix or prefix-number pattern
                        if bsl_name == bsl_prefix or bsl_name.startswith(
                            f"{bsl_prefix}-"
                        ):
                            matching_bsl = bsl
                            break

                    if not matching_bsl:
                        step.add_error(
                            f"No BackupStorageLocation found with prefix "
                            f"'{bsl_prefix}' in the '{namespace}' namespace"
                        )
                        self._add_dpa_error_message(step)
                        return

                    # Check phase
                    bsl_dict = matching_bsl.as_dict()
                    status = bsl_dict.get("status", {})
                    phase = status.get("phase")

                    if phase != "Available":
                        bsl_name = matching_bsl.model.metadata.name
                        step.add_error(
                            f"BackupStorageLocation '{bsl_name}' has phase "
                            f"'{phase}' instead of 'Available'"
                        )
                        self._add_dpa_error_message(step)
            except Exception:
                step.add_error("Failed to check BackupStorageLocation")
                self._add_dpa_error_message(step)

    def grade_backup_exists_step(self, backup_name, namespace):
        """Grade that the backup exists in the specified namespace."""
        with GradingStep(
            f"Verify that the '{backup_name}' backup exists in the "
            f"'{namespace}' namespace"
        ) as step:
            try:
                with oc.project(namespace):
                    backup_selector = oc.selector(f"backup/{backup_name}")
                    if not backup_selector.objects():
                        step.add_error(
                            f"The '{backup_name}' backup does not exist in the "
                            f"'{namespace}' namespace"
                        )
                        self._add_backup_error_message(step)
            except Exception:
                step.add_error(f"Failed to check backup '{backup_name}'")
                self._add_backup_error_message(step)

    def grade_restore_exists_step(self, namespace, expected_backup_name):
        """Grade that a restore exists with spec.backupName matching expected
        and has the required labels.
        """
        with GradingStep(
            f"Verify that a restore exists in the '{namespace}' namespace "
            f"with backupName '{expected_backup_name}' and required labels"
        ) as step:
            try:
                with oc.project(namespace):
                    restore_selector = oc.selector("restore")
                    restore_objects = restore_selector.objects()

                    if not restore_objects:
                        step.add_error(
                            f"No restore found in the '{namespace}' namespace"
                        )
                        self._add_restore_error_message(step)
                        return

                    # Find a restore with matching backupName
                    matching_restore = None
                    for restore in restore_objects:
                        restore_dict = restore.as_dict()
                        spec = restore_dict.get("spec", {})
                        backup_name = spec.get("backupName")
                        if backup_name == expected_backup_name:
                            matching_restore = restore
                            break

                    if not matching_restore:
                        step.add_error(
                            f"No restore found with backupName "
                            f"'{expected_backup_name}' in the '{namespace}' "
                            f"namespace"
                        )
                        self._add_restore_error_message(step)
                        return

                    # Check for required labels
                    restore_dict = matching_restore.as_dict()
                    metadata = restore_dict.get("metadata", {})
                    labels = metadata.get("labels", {})

                    required_labels = [
                        "velero.kubevirt.io/clear-mac-address",
                        "velero.kubevirt.io/generate-new-firmware-uuid",
                    ]

                    for label_key in required_labels:
                        if label_key not in labels:
                            step.add_error(
                                f"Restore '{matching_restore.model.metadata.name}' "
                                f"is missing required label '{label_key}'"
                            )
                            self._add_restore_error_message(step)
            except Exception:
                step.add_error("Failed to check restore")
                self._add_restore_error_message(step)

    def grade_vm_running_step(self, vm_name, namespace):
        """Grade that the VM exists and is running."""
        with GradingStep(
            f"Verify that the '{vm_name}' VM is running in the '{namespace}' namespace"
        ) as step:
            try:
                vm_status = get_vm_status(vm_name, namespace)
                if vm_status != "Running":
                    step.add_error(
                        f"The '{vm_name}' VM is not Running. Current status: "
                        f"'{vm_status}'"
                    )
                    self._add_restore_vm_error_message(step)
            except VmNotFoundError:
                step.add_error(
                    f"The '{vm_name}' VM does not exist in the '{namespace}' namespace"
                )
                self._add_restore_vm_error_message(step)
            except Exception:
                step.add_error(f"Failed to check VM '{vm_name}'")
                self._add_restore_vm_error_message(step)

    def grade_route_works_step(self, url, expected_content):
        """Grade that the route URL works and returns expected content."""
        # Disable SSL warnings
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        with GradingStep(
            f"Verify that '{url}' works and returns '{expected_content}'"
        ) as step:
            try:
                response = requests.get(url, timeout=10, verify=False)
                if response.status_code != 200:
                    step.add_error(
                        f"URL '{url}' returned status code "
                        f"{response.status_code} instead of 200"
                    )
                    self._add_restore_vm_error_message(step)
                    return

                if expected_content not in response.text:
                    step.add_error(
                        f"URL '{url}' does not contain the expected content "
                        f"'{expected_content}'.'"
                    )
                    self._add_restore_vm_error_message(step)
            except requests.exceptions.RequestException:
                step.add_error(f"Failed to access URL '{url}'")
                self._add_restore_vm_error_message(step)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all restores created during the lab
        delete_all_restores_step("openshift-adp")

        # Delete all DataDownload objects
        delete_all_datadownloads_step("openshift-adp")

        # Delete all backups
        delete_all_backups_step("openshift-adp")

        # Delete all data uploads
        delete_all_datauploads_step("openshift-adp")

        # Delete the backup repository
        delete_backup_repository_step("compreview-oadp", "openshift-adp")

        # Delete all download requests
        delete_download_requests_step("openshift-adp")

        # Delete the DataProtectionApplication
        delete_dpa_step("oadp-backup", "openshift-adp")

        # Delete the cloud-credentials secret
        delete_cloud_credentials_secret_step("cloud-credentials", "openshift-adp")

        # Delete the OBC
        delete_obc_step("xorark", "openshift-adp")

        # Delete the hello-web VM
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Delete the oadp-restore project
        delete_project_step("compreview-restore")

        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)
