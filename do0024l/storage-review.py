# Assisted by Cursor AI


from labs.activities import GuidedExercise


from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource, delete_all_vms_step


from labs.ui import GradingStep, Step
from rht_labs_ocpvirt.vm import get_vm_status
from rht_labs_ocpvirt.errors import VmNotFoundError
import logging
import os

import openshift as oc

from do0024l.prefunctions import prestart, prestart_virt, prefinish


class StorageReview(GuidedExercise):
    __LAB__ = "storage-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        # copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel10-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("legacy-apps"):
            delete_project_step("legacy-apps")

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step("legacy-apps")
            create_project_step(self.__LAB__)
            with Step("Create the webapp VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="webapp",
                        namespace=self.__LAB__,
                        datasource="rhel10-helloworld",
                        user="developer",
                        password="developer",
                    )
                )
            with Step("Create the rhel-golden VM"):
                vm_obj = create_vm_object_from_datasource(
                    vmname="rhel-golden",
                    namespace=self.__LAB__,
                    datasource="rhel10",
                    user="developer",
                    password="developer",
                )
                if "labels" not in vm_obj.model.spec.template.metadata:
                    vm_obj.model.spec.template.metadata.labels = {}
                vm_obj.model.spec.template.metadata.labels["app"] = "golden-image"
                oc.apply(vm_obj)
            with Step("Create the dev-server VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="dev-server",
                        namespace=self.__LAB__,
                        datasource="rhel10-helloworld",
                        user="developer",
                        password="developer",
                    )
                )

    def grade(self):
        self.grade_vm_exists_step("rhel-golden", self.__LAB__, "Stopped")
        self.grade_vm_clone_step("file-server", self.__LAB__, "app=golden-image")
        self.grade_vm_exists_step("file-server", self.__LAB__, "Running")
        self.grade_vm_exists_step("webapp", self.__LAB__, "Running")
        self.grade_vm_snapshot_step(self.__LAB__, "pre-update-backup", "webapp")
        self.grade_vm_restore_step(self.__LAB__, "restore-pre-update-backup", "webapp")
        self._grade_check_file_exists_step("/home/student/dev-server-disk.img.gz")
        self.grade_vm_deleted_step("dev-server", self.__LAB__)
        self.grade_vm_exists_step("dev-server-restored", "legacy-apps", "Running")
        self.grade_vm_boot_source_step(
            "dev-server-restored", "legacy-apps", "dev-server-restored-disk"
        )
        self.grade_dv_size_step("dev-server-restored-disk", "legacy-apps", "10Gi")
        self.grade_disk_settings_step(
            "app-data",
            self.__LAB__,
            "5Gi",
            "ReadWriteMany",
            "Block",
            "ocs-external-storagecluster-ceph-rbd-virtualization",
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)
        delete_project_step("legacy-apps")

        # Delete the VM export file
        self._delete_vm_export_step("/home/student/dev-server-disk.raw")

        # Delete the workdir
        # delete_workdir_step_simplified(self.__LAB__)

    def grade_vm_exists_step(self, vm_name, project_name, status):
        with GradingStep(
            f"Verify that the '{vm_name}' VM exists in the '{project_name}' project "
            f"and is {status}"
        ) as step:
            try:
                vm_status = get_vm_status(vm_name, project_name)
                if vm_status != f"{status}":
                    step.add_error(f"The '{vm_name}' VM is not {status}")
            except VmNotFoundError:
                step.add_error(f"The '{vm_name}' VM does not exist")

    def grade_vm_clone_step(self, vm_name, project_name, label):
        with GradingStep(
            f"Verify that the '{vm_name}' VM was cloned from the rhel-golden VM"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    return
                vm = vm_selector.object()

                label_key, label_value = label.split("=", 1)
                vm_labels = vm.model.spec.template.metadata.get("labels", {})

                if label_key not in vm_labels:
                    step.add_error(
                        f"The '{vm_name}' VM does not have the '{label_key}' label, "
                        f"which is used to indicate if it was cloned from the "
                        f"rhel-golden VM"
                    )
                elif vm_labels[label_key] != label_value:
                    step.add_error(
                        f"The '{vm_name}' VM has label "
                        f"'{label_key}={vm_labels[label_key]}' "
                        f"but expected '{label}', which is used to indicate if it was "
                        f"cloned from the rhel-golden VM"
                    )

    def grade_vm_deleted_step(self, vm_name, project_name):
        with GradingStep(
            f"Verify that the '{vm_name}' VM does not exist in the "
            f"'{project_name}' project "
        ) as step:
            with oc.project(project_name):
                vm = oc.selector(f"vm/{vm_name}").objects()
                if vm:
                    step.add_error(
                        f"The '{vm_name}' VM still exists in the {project_name} project"
                    )

    def grade_vm_snapshot_step(self, project, snapshot, vm):
        with GradingStep(
            f"Verify that the '{snapshot}' snapshot exists in the '{project}' project "
        ) as step:
            with oc.project(project):
                snap_selector = oc.selector(f"virtualmachinesnapshot/{snapshot}")
                if not snap_selector.objects():
                    logging.error(f"virtualmachinesnapshot: {snap_selector}")
                    step.add_error(f"The '{snapshot}' snapshot does not exist")
                    return
                snap = snap_selector.objects()[0]
                if snap.model.status.phase != "Succeeded":
                    logging.error(
                        f"virtualmachinesnapshot phase: {snap.object().status.phase}"
                    )
                    step.add_error(f"The '{snapshot}' snapshot is not Succeeded")
                if snap.model.spec.source.name != f"{vm}":
                    logging.error(
                        "virtualmachinesnapshot source name:"
                        f" {snap.model.spec.source.name}"
                    )
                    step.add_error(
                        f"The '{snapshot}' snapshot is not for the '{vm}' VM"
                    )

    def grade_vm_restore_step(self, project, restore_name, vm):
        with GradingStep(
            f"Verify that a '{restore_name}' VirtualMachineRestore exists in the "
            f"'{project}' project for the '{vm}' VM"
        ) as step:
            with oc.project(project):
                restore_selector = oc.selector("virtualmachinerestore")
                found_restore = None

                # Find a virtualmachinerestore that contains restore_name in its name
                for restore in restore_selector.objects():
                    restore_resource_name = restore.model.metadata.get("name", "")
                    if str(restore_name) in str(restore_resource_name):
                        found_restore = restore
                        break

                if not found_restore:
                    step.add_error(
                        f"No VirtualMachineRestore containing '{restore_name}' in the "
                        f"name "
                        f"was found in the {project} project"
                    )
                    return

                # Check if the restore is complete
                if found_restore.model.status.complete == "true":
                    logging.error(
                        f"virtualmachinerestore complete: "
                        f"{found_restore.model.status.complete}"
                    )
                    step.add_error(
                        f"The VirtualMachineRestore containing '{restore_name}' is not "
                        f"completed"
                    )

                # Check if the target VM matches
                if found_restore.model.spec.target.name != f"{vm}":
                    logging.error(
                        "virtualmachinerestore target name:"
                        f" {found_restore.model.spec.target.name}"
                    )
                    step.add_error(
                        f"The VirtualMachineRestore containing '{restore_name}' is not "
                        f"targeting the '{vm}' VM"
                    )

    def grade_vm_boot_source_step(self, vm_name, project, boot_source):
        with GradingStep(
            f"Verify that the '{vm_name}' VM uses the '{boot_source}' boot source"
        ) as step:
            with oc.project(project):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")

                else:
                    vm = vm_selector.object()
                    if vm.model.spec.template.spec.volumes[0].name != f"{boot_source}":
                        logging.error(
                            f"vm dataVolumeTemplates "
                            f"{vm.model.spec.template.spec.volumes}"
                        )
                        step.add_error(
                            f"The '{vm_name}' VM does not use the "
                            f"'{boot_source}' boot volume."
                        )

    def grade_dv_size_step(self, dv_name, project, disk_size):
        with GradingStep(
            f"Verify that the '{dv_name}' disk size is {disk_size}"
        ) as step:
            with oc.project(project):
                dv_selector = oc.selector(f"datavolume/{dv_name}")
                if not dv_selector.objects():
                    step.add_error(f"The '{dv_name}' disk does not exist")
                    return
                else:
                    dv = dv_selector.object()
                    storage_size = dv.model.spec.storage.resources.requests.storage
                    if storage_size != f"{disk_size}":
                        logging.error(
                            "dv size:"
                            f" {dv.model.spec.storage.resources.requests.storage}"
                        )
                        step.add_error(f"The '{dv_name}' disk size is not {disk_size}")

    def grade_vm_disk_hotplug_step(self, vm_name, project_name, disk_name, interface):
        with GradingStep(
            f"Verify that the '{disk_name}' disk is hotplugged to the '{vm_name}' VM"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    return
                vm = vm_selector.object()
                devices_disks = vm.model.spec.template.spec.domain.devices.disks
                disk_name_check = devices_disks[0].name
                if disk_name_check != f"{disk_name}":
                    step.add_error(
                        f"The '{disk_name}' disk is not attached to the '{vm_name}' VM"
                    )
                disk_bus = vm.model.spec.template.spec.domain.devices.disks[0].disk.bus
                if disk_bus != interface:
                    step.add_error(
                        f"The '{disk_name}' disk interface is not {interface}"
                    )

    def grade_disk_settings_step(
        self, dv_name, project, size, access_mode, volume_mode, storage_class
    ):
        with GradingStep(
            f"Verify that a disk containing '{dv_name}' in the name has "
            f"correct settings"
        ) as step:
            with oc.project(project):
                dv_selector = oc.selector("datavolume")
                found_dv = None

                # Find a datavolume that contains dv_name in its name
                for dv in dv_selector.objects():
                    volume_name = dv.model.metadata.get("name", "")
                    if str(dv_name) in str(volume_name):
                        found_dv = dv
                        break

                if not found_dv:
                    step.add_error(
                        f"No datavolume containing '{dv_name}' in the name was found"
                    )
                    return

                # Check the settings of the found datavolume
                if found_dv.model.spec.storage.resources.requests.storage != f"{size}":
                    logging.error(
                        "dv size: "
                        f"{found_dv.model.spec.storage.resources.requests.storage}"
                    )
                    step.add_error(
                        f"The datavolume containing '{dv_name}' disk size is not {size}"
                    )

                if found_dv.model.spec.storage.accessModes != [access_mode]:
                    logging.error(
                        f"dv accessModes: {found_dv.model.spec.storage.accessModes}"
                    )
                    step.add_error(
                        f"The datavolume containing '{dv_name}' disk access mode is "
                        f"not "
                        f"{access_mode}"
                    )

                if found_dv.model.spec.storage.volumeMode != f"{volume_mode}":
                    logging.error(
                        f"dv volumeMode: {found_dv.model.spec.storage.volumeMode}"
                    )
                    step.add_error(
                        f"The datavolume containing '{dv_name}' disk volume mode is "
                        f"not "
                        f"{volume_mode}"
                    )

                if found_dv.model.spec.storage.storageClassName != f"{storage_class}":
                    logging.error(
                        "dv storageClassName:"
                        f" {found_dv.model.spec.storage.storageClassName}"
                    )
                    step.add_error(
                        f"The datavolume containing '{dv_name}' disk storage class is "
                        f"not "
                        f"{storage_class}"
                    )

    def _grade_check_file_exists_step(self, file):
        with GradingStep(f"Verify that the '{file}' archive file exists") as step:
            if not os.path.isfile(file):
                step.add_error(f"The '{file}' archive file does not exist")

    def _delete_vm_export_step(self, file):
        if os.path.isfile(file):
            os.remove(file)
