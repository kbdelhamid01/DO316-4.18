from labs.activities import GuidedExercise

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
from labs.ui.step import Step

import openshift as oc

from do0027l.prefunctions import prestart, prestart_virt, prefinish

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
)

from do0027l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class OadpSchedule(GuidedExercise):
    __LAB__ = "oadp-schedule"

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

        # Create the OBC
        create_obc_step(
            obc_name="vm-schedule",
            namespace="openshift-adp",
            storage_class="openshift-storage.noobaa.io",
            bucket_class="noobaa-default-bucket-class",
        )

        # Create the cloud-credentials secret
        create_cloud_credentials_secret_step(
            secret_name="cloud-credentials",
            namespace="openshift-adp",
            obc_name="vm-schedule",
        )

        # Create the DataProtectionApplication
        create_dpa_step(
            dpa_name="oadp-schedule",
            namespace="openshift-adp",
            obc_name="vm-schedule",
            secret_name="cloud-credentials",
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the vm-daily-backup schedule
        delete_schedule_step("vm-daily-backup", "openshift-adp")

        # Delete all backups
        delete_all_backups_step("openshift-adp")

        # Delete all data uploads
        delete_all_datauploads_step("openshift-adp")

        # Delete the backup repository
        delete_backup_repository_step("oadp-schedule", "openshift-adp")

        # Delete all download requests
        delete_download_requests_step("openshift-adp")

        # Delete the DataProtectionApplication
        delete_dpa_step("oadp-schedule", "openshift-adp")

        # Delete the cloud-credentials secret
        delete_cloud_credentials_secret_step("cloud-credentials", "openshift-adp")

        # Delete the OBC
        delete_obc_step("vm-schedule", "openshift-adp")

        # Delete the hello-web VM
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)
