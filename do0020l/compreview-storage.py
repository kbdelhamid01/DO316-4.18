# Assisted by Cursor

from labs.activities import Lab

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    delete_all_vms_step,
)

from labs.ui import GradingStep, Step
from labs.ui.steps.ansible import run_playbook_step
from rht_labs_ocpvirt.vm import get_vm_status
from rht_labs_ocpvirt.errors import VmNotFoundError
import logging
import os

import openshift as oc

from do0020l.prefunctions import prestart, prestart_virt, prefinish


class CompReviewStorage(Lab):
    __LAB__ = "compreview-storage"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        wait_for_bootsource_step("rhel10-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)

        # Prepare utility system with qcow2 image for web1
        self._prepare_utility_system()

        # Create DataVolume from HTTP-served qcow2 image for web1
        self._create_datavolumes()

        # Create the VM
        self._create_golden_web_vm()

    def grade(self):
        self.grade_vm_exists_step("web1", self.__LAB__, "Running")
        self.grade_vm_snapshot_step(self.__LAB__, "web1-snap1", "web1")
        self.grade_vm_pvc_attachment_step(
            "web1", self.__LAB__, "web1-documentroot", "web1-disk"
        )
        self.grade_web_content_step(
            "https://web1-compreview-storage.apps.ocp4.example.com", "Test Page web1"
        )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the project
        delete_project_step(self.__LAB__)

    def _add_clone_vm_error_message(self, step):
        """Add error message for VM cloning-related issues."""
        step.add_error(
            "Consider revisiting the ninth section in chapter 5 "
            "'Managing Storage for Virtual Machines in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to clone virtual machines"
        )

    def _add_snapshot_error_message(self, step):
        """Add error message for VM snapshot-related issues."""
        step.add_error(
            "Consider revisiting the seventh section in chapter 5 "
            "'Managing Storage for Virtual Machines in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to create virtual machine snapshots"
        )

    def _add_storage_attachment_error_message(self, step):
        """Add error message for storage attachment-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 5 "
            "'Managing Storage for Virtual Machines in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to attach storage devices to a "
            "virtual machine"
        )

    def _add_external_access_error_message(self, step):
        """Add error message for external access configuration-related issues."""
        step.add_error(
            "Consider revisiting the seventh section in chapter 4 "
            "'Virtual Machine Networking in Red Hat OpenShift "
            "Virtualization' in the DO156 course to reinforce your "
            "understanding about how to configure external access to "
            "virtual machines"
        )

    def grade_vm_exists_step(self, vm_name, project_name, status):
        with GradingStep(
            f"Verify that the '{vm_name}' VM exists in the "
            f"'{project_name}' project and is {status}"
        ) as step:
            try:
                vm_status = get_vm_status(vm_name, project_name)
                if vm_status != f"{status}":
                    step.add_error(f"The '{vm_name}' VM is not {status}")
                    self._add_clone_vm_error_message(step)
            except VmNotFoundError:
                step.add_error(f"The '{vm_name}' VM does not exist")
                self._add_clone_vm_error_message(step)

    def grade_vm_snapshot_step(self, project, snapshot, vm):
        with GradingStep(
            f"Verify that the '{snapshot}' snapshot exists in the '{project}' project"
        ) as step:
            with oc.project(project):
                snap_selector = oc.selector(f"virtualmachinesnapshot/{snapshot}")
                if not snap_selector.objects():
                    logging.error(f"virtualmachinesnapshot: {snap_selector}")
                    step.add_error(f"The '{snapshot}' snapshot does not exist")
                    self._add_snapshot_error_message(step)
                    return
                snap = snap_selector.objects()[0]
                if snap.model.status.phase != "Succeeded":
                    logging.error(
                        f"virtualmachinesnapshot phase: {snap.object().status.phase}"
                    )
                    step.add_error(f"The '{snapshot}' snapshot is not Succeeded")
                    self._add_snapshot_error_message(step)
                if snap.model.spec.source.name != f"{vm}":
                    logging.error(
                        "virtualmachinesnapshot source name:"
                        f" {snap.model.spec.source.name}"
                    )
                    step.add_error(
                        f"The '{snapshot}' snapshot is not for the '{vm}' VM"
                    )
                    self._add_snapshot_error_message(step)

    def _grade_check_file_exists_step(self, file):
        with GradingStep(f"Verify that the '{file}' archive file exists") as step:
            if not os.path.isfile(file):
                step.add_error(f"The '{file}' archive file does not exist")

    def _delete_vm_export_step(self, file):
        if os.path.isfile(file):
            os.remove(file)

    # Helper functions for start method
    def _prepare_utility_system(self):
        """Prepare utility system with qcow2 images using Ansible playbook"""
        run_playbook_step(
            self,
            step_message="Prepare utility system with qcow2 images",
            playbook="compreview-storage/prepare-utility.yaml",
        )

    def _create_datavolumes(self):
        """Create DataVolumes from HTTP-served qcow2 images"""
        # Create web1 DataVolume
        with Step("Create DataVolume from HTTP-served web1.qcow2 image"):
            web1_datavolume = {
                "apiVersion": "cdi.kubevirt.io/v1beta1",
                "kind": "DataVolume",
                "metadata": {"name": "web1-documentroot", "namespace": self.__LAB__},
                "spec": {
                    "source": {
                        "http": {
                            "url": (
                                "http://utility.lab.example.com:8080/openshift4/images/"
                                "compreview-storage-web1.qcow2"
                            )
                        }
                    },
                    "storage": {
                        "accessModes": ["ReadWriteOnce"],
                        "resources": {"requests": {"storage": "2Gi"}},
                        "storageClassName": (
                            "ocs-external-storagecluster-ceph-rbd-virtualization"
                        ),
                    },
                },
            }

            with oc.project(self.__LAB__):
                oc.apply(web1_datavolume)

        # Wait for DataVolumes to be ready
        with Step("Wait for DataVolumes to be ready"):
            with oc.project(self.__LAB__):
                oc.selector("dv/web1-documentroot").until_all(
                    success_func=lambda obj: obj.model.status.phase == "Succeeded"
                )

    def _create_golden_web_vm(self):
        """Create the golden-web VM with mount script in cloud-init"""
        with Step("Create the golden-web VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="golden-web",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="admin",
                password="redhat",
            )

            # Add mount script download to cloud-init
            self._add_mount_script_to_vm(vm_obj)

            # Add VM labels
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "golden-web"

            with oc.project(self.__LAB__):
                oc.apply(vm_obj)

    def _add_mount_script_to_vm(self, vm_obj):
        """Add mount script download to existing cloud-init configuration"""
        import yaml

        volumes = vm_obj.model.spec.template.spec.volumes

        for i, volume in enumerate(volumes):
            if volume.get("cloudInitNoCloud") is not None:
                existing_user_data = volume["cloudInitNoCloud"].get("userData", "")

                # Parse existing cloud-init YAML
                if existing_user_data.startswith("#cloud-config\n"):
                    # Skip #cloud-config
                    existing_config = yaml.safe_load(existing_user_data[14:])
                else:
                    existing_config = {}

                # Add runcmd section to download and setup mount script
                if "runcmd" not in existing_config:
                    existing_config["runcmd"] = []

                existing_config["runcmd"].extend(
                    [
                        (
                            "curl -o /var/home/admin/mount.sh "
                            "http://utility.lab.example.com:8080/mount.sh"
                        ),
                        "chown admin:admin /var/home/admin/mount.sh",
                        "chmod +x /var/home/admin/mount.sh",
                    ]
                )

                # Regenerate the cloud-init userData
                new_user_data = "#cloud-config\n" + yaml.dump(
                    existing_config, default_flow_style=False
                )
                volumes[i]["cloudInitNoCloud"]["userData"] = new_user_data
                break

    def grade_vm_pvc_attachment_step(self, vm_name, project_name, pvc_name, disk_name):
        """Grade that a PVC is attached to a VM with a specific disk name using virtio
        interface"""
        with GradingStep(
            f"Verify that the '{pvc_name}' PVC is attached as '{disk_name}' "
            f"to the '{vm_name}' VM using virtio interface"
        ) as step:
            with oc.project(project_name):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if not vm_selector.objects():
                    step.add_error(f"The '{vm_name}' VM does not exist")
                    self._add_storage_attachment_error_message(step)
                    return

                vm = vm_selector.object()
                volumes = vm.model.spec.template.spec.volumes
                disks = vm.model.spec.template.spec.domain.devices.disks

                # Check if PVC is attached as a volume
                pvc_volume_found = False
                volume_name = None
                for volume in volumes:
                    if (
                        hasattr(volume, "persistentVolumeClaim")
                        and volume.persistentVolumeClaim.claimName == pvc_name
                    ):
                        pvc_volume_found = True
                        volume_name = volume.name
                        break

                if not pvc_volume_found:
                    step.add_error(
                        f"The '{pvc_name}' PVC is not attached to the '{vm_name}' VM"
                    )
                    self._add_storage_attachment_error_message(step)
                    return

                # Check if the volume is mapped to the correct disk name and uses virtio
                disk_found = False
                for disk in disks:
                    if disk.name == disk_name and disk.name == volume_name:
                        disk_found = True
                        # Check if the disk uses virtio interface
                        if hasattr(disk, "disk") and hasattr(disk.disk, "bus"):
                            if disk.disk.bus != "virtio":
                                step.add_error(
                                    f"The '{disk_name}' disk uses '{disk.disk.bus}' "
                                    f"interface instead of 'virtio'"
                                )
                                self._add_storage_attachment_error_message(step)
                        else:
                            step.add_error(
                                f"The '{disk_name}' disk interface information "
                                f"is not available"
                            )
                            self._add_storage_attachment_error_message(step)
                        break

                if not disk_found:
                    step.add_error(
                        f"The '{pvc_name}' PVC is not attached as '{disk_name}' "
                        f"disk to the '{vm_name}' VM"
                    )
                    self._add_storage_attachment_error_message(step)

    def grade_web_content_step(self, url, expected_content):
        """Grade that a web URL returns content containing expected text"""
        import requests
        import urllib3

        # Disable SSL warnings
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        with GradingStep(
            f"Verify that '{url}' returns content containing '{expected_content}'"
        ) as step:
            try:
                response = requests.get(url, timeout=10, verify=False)
                if response.status_code != 200:
                    step.add_error(
                        f"URL '{url}' returned status code {response.status_code} "
                        f"instead of 200"
                    )
                    self._add_external_access_error_message(step)
                    return

                if expected_content not in response.text:
                    step.add_error(
                        f"URL '{url}' does not contain the expected content "
                        f"'{expected_content}'"
                    )
                    self._add_external_access_error_message(step)
            except requests.exceptions.RequestException as e:
                step.add_error(f"Failed to access URL '{url}': {str(e)}")
                self._add_external_access_error_message(step)
