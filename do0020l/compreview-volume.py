# Assisted by Cursor AI

from labs.activities import Lab
from labs.ui.step import Step
from labs.ui import GradingStep
from labs.common.utils import wait_until
from labs.common import commands
import openshift as oc
import yaml

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
)
from rht_labs_ocpcli.auth import as_user

from do0020l.prefunctions import prestart, prestart_virt, prefinish

from rht_labs_ocpvirt.operator import import_ssh_key


class CompReviewVolume(Lab):
    __LAB__ = "compreview-volume"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Create the compreview-volume project
        if _project_exists("compreview-volume"):
            delete_project_step("compreview-volume")
        with as_user("developer", "developer"):
            create_project_step("compreview-volume")

        # Import SSH key for VM access in the compreview-volume project
        import_ssh_key(project="compreview-volume", secret_name="lab-ssh-key")

        # Create the PVC containing the mariadb qcow image
        self.create_mariadb_pvc_step(namespace=self.__LAB__)

    def grade(self):
        self.grade_dev_web_rhel9_template(namespace=self.__LAB__)
        self.grade_vm_admins_group(namespace=self.__LAB__)
        self.grade_web_server_instancetype()
        self.grade_web_prod_bootable_volume(namespace=self.__LAB__)
        self.grade_web1_vm(namespace=self.__LAB__)
        with as_user("admin", "redhatocp"):
            self.grade_vm_motd_step("web1", "compreview-volume")
        self.grade_master03_maintenance()

    def finish(self):
        # Remove master03 from maintenance mode by uncordoning it
        self.uncordon_master03_step()

        # Call the pre-finish function for the lab
        prefinish()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the web-prod bootable volume
        self.delete_web_prod_bootable_volume_step("compreview-volume")

        # Delete the web-server-prod cluster instance type
        self.delete_web_server_prod_instancetype_step()

        # Remove kubevirt.io:admin role from vm-devs group
        self.delete_role_from_vm_admins_group_step("compreview-volume")

        # Delete the vm-devs group
        self.delete_vm_admins_group_step()

        # Delete the project
        delete_project_step("compreview-volume")

    def create_mariadb_pvc_step(self, namespace: str):
        """
        Create a PVC named mariadb-server using a DataVolume that imports
        the qcow2 image from the utility server.

        Args:
            namespace: The namespace where the PVC should be created
        """
        pvc_name = "mariadb-server"
        image_url = (
            "http://utility.lab.example.com:8080/openshift4/images/rhel9-mariadb.qcow2"
        )

        datavolume_dict = {
            "apiVersion": "cdi.kubevirt.io/v1beta1",
            "kind": "DataVolume",
            "metadata": {"name": pvc_name, "namespace": namespace},
            "spec": {
                "source": {"http": {"url": image_url}},
                "pvc": {
                    "accessModes": ["ReadWriteMany"],
                    "volumeMode": "Block",
                    "resources": {"requests": {"storage": "15Gi"}},
                    "storageClassName": (
                        "ocs-external-storagecluster-ceph-rbd-virtualization"
                    ),
                },
            },
        }

        def check_pvc_bound():
            """Check if the PVC is bound."""
            try:
                with oc.project(namespace):
                    pvc_selector = oc.selector(f"pvc/{pvc_name}")
                    if pvc_selector.count_existing() > 0:
                        pvc_obj = pvc_selector.object()
                        phase = pvc_obj.model.status.phase
                        return phase == "Bound"
            except Exception:
                # PVC might not exist yet, keep waiting
                pass
            return False

        with Step(f"Creating PVC '{pvc_name}' from qcow2 image", fatal=True) as step:
            try:
                oc.apply(datavolume_dict)

                # Wait for the PVC to become bound with a 5-minute timeout
                pvc_bound = wait_until(
                    condition=check_pvc_bound,
                    sleep_seconds=10,
                    max_wait=300,  # 5 minutes
                )

                if pvc_bound:
                    pass
                else:
                    step.add_error(
                        f"Timeout waiting for PVC '{pvc_name}' to become "
                        f"bound after 5 minutes"
                    )

            except Exception:
                step.add_error("Failed to create DataVolume")

    def _add_template_error_message(self, step):
        """Add error message for template-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 5 "
            "'Creating Custom Instance Types, Templates, and Boot Sources "
            "in Red Hat OpenShift Virtualization' in the DO256 course to "
            "reinforce your understanding about how to create virtual "
            "machine templates"
        )

    def _add_permissions_error_message(self, step):
        """Add error message for permissions-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 1 "
            "'Authentication and Authorization for Virtual Machines "
            "in Red Hat OpenShift Virtualization' in the DO256 course "
            "to reinforce your understanding about how to set up "
            "permissions for users and groups"
        )

    def _add_boot_source_error_message(self, step):
        """Add error message for boot source-related issues."""
        step.add_error(
            "Consider revisiting the first section in chapter 5 "
            "'Creating Custom Instance Types, Templates, and Boot "
            "Sources in Red Hat OpenShift Virtualization' in the "
            "DO256 course to reinforce your understanding about how "
            "to create boot sources"
        )

    def _add_vm_creation_error_message(self, step):
        """Add error message for VM creation-related issues."""
        step.add_error(
            "Consider revisiting the third section in chapter 5 "
            "'Creating Custom Instance Types, Templates, and Boot "
            "Sources in Red Hat OpenShift Virtualization' in the "
            "DO256 course to reinforce your understanding about how "
            "to create VMs from templates, boot sources, and instance "
            "types"
        )

    def _add_maintenance_error_message(self, step):
        """Add error message for maintenance mode-related issues."""
        step.add_error(
            "Consider revisiting the fifth section in chapter 7 "
            "'Configuring High Availability for Virtual Machines' in the "
            "DO256 course to reinforce your understanding about how to put "
            "a node in maintenance mode"
        )

    def grade_dev_web_rhel9_template(self, namespace: str):
        """
        Grade the dev-web-rhel9 template configuration.

        Args:
            namespace: The namespace where the template should exist
        """
        template_name = "dev-web-rhel9"

        with GradingStep(
            f"Checking that template '{template_name}' exists "
            f"in namespace '{namespace}'"
        ) as step:
            try:
                with oc.project(namespace):
                    template_selector = oc.selector(f"template/{template_name}")

                    if template_selector.count_existing() == 0:
                        step.add_error(
                            f"Template '{template_name}' does not exist "
                            f"in namespace '{namespace}'"
                        )
                        self._add_template_error_message(step)
                        return
            except Exception:
                step.add_error(f"Failed to check template '{template_name}'")
                self._add_template_error_message(step)
                return

        # Get the VM object from the template to check annotations
        with GradingStep(
            f"Checking template '{template_name}' flavor, OS, and workload annotations"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if not vm_obj:
                    return

                try:
                    # Get annotations from the VM template metadata
                    annotations = (
                        vm_obj.get("spec", {})
                        .get("template", {})
                        .get("metadata", {})
                        .get("annotations", {})
                    )

                    # Check flavor annotation
                    flavor = annotations.get("vm.kubevirt.io/flavor")
                    if flavor != "tiny":
                        step.add_error(
                            f"Template '{template_name}' VM has incorrect "
                            f"flavor annotation."
                        )
                        self._add_template_error_message(step)

                    # Check OS annotation
                    os_annotation = annotations.get("vm.kubevirt.io/os")
                    if os_annotation != "rhel9":
                        step.add_error(
                            f"Template '{template_name}' VM has incorrect "
                            f"OS annotation."
                        )
                        self._add_template_error_message(step)

                    # Check workload annotation
                    workload = annotations.get("vm.kubevirt.io/workload")
                    if workload != "server":
                        step.add_error(
                            f"Template '{template_name}' VM has incorrect "
                            f"workload annotation."
                        )
                        self._add_template_error_message(step)
                except (KeyError, TypeError):
                    step.add_error(
                        f"Failed to check template '{template_name}' annotations"
                    )
                    self._add_template_error_message(step)
            except Exception:
                step.add_error(
                    f"Failed to check template '{template_name}' annotations"
                )
                self._add_template_error_message(step)

        with GradingStep(
            f"Checking template '{template_name}' rootdisk configuration"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if not vm_obj:
                    return

                # Check rootdisk
                self._check_rootdisk(
                    vm_obj, f"Template '{template_name}' VM", step, "mariadb-server"
                )
            except Exception:
                step.add_error(f"Failed to check template '{template_name}' rootdisk")
                self._add_template_error_message(step)

        with GradingStep(
            f"Checking template '{template_name}' cloud-init configuration"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if vm_obj:
                    self._check_cloud_init(
                        vm_obj,
                        f"Template '{template_name}' VM",
                        step,
                        "developer",
                        "developer",
                    )
            except Exception:
                step.add_error(f"Failed to check template '{template_name}' cloud-init")
                self._add_template_error_message(step)

    def grade_vm_admins_group(self, namespace: str):
        """
        Grade the vm-devs group configuration.

        Args:
            namespace: The namespace where the role binding should exist
        """
        group_name = "vm-devs"
        user_name = "developer"
        role_name = "kubevirt.io:admin"

        # Check if the group exists
        with GradingStep(f"Checking that group '{group_name}' exists") as step:
            try:
                group_selector = oc.selector(f"group/{group_name}")
                if group_selector.count_existing() == 0:
                    step.add_error(f"Group '{group_name}' does not exist")
                    self._add_permissions_error_message(step)
                    return

                group_obj = group_selector.object()
                group_dict = group_obj.as_dict()

                # Check if developer user is in the group
                users = group_dict.get("users", [])
                if user_name not in users:
                    step.add_error(
                        f"User '{user_name}' is not a member of group '{group_name}'."
                    )
                    self._add_permissions_error_message(step)
            except Exception:
                step.add_error(f"Failed to check group '{group_name}'")
                self._add_permissions_error_message(step)
                return

        # Check if the group has the kubevirt.io:admin role in the namespace
        with GradingStep(
            f"Checking that group '{group_name}' has role '{role_name}' "
            f"in namespace '{namespace}'"
        ) as step:
            try:
                with oc.project(namespace):
                    rolebinding_selector = oc.selector("rolebinding")
                    rolebindings = rolebinding_selector.objects()

                    # Find a rolebinding that binds the role to the group
                    found = False
                    for rb in rolebindings:
                        rb_dict = rb.as_dict()
                        role_ref = rb_dict.get("roleRef", {})
                        subjects = rb_dict.get("subjects", [])

                        # Check if this rolebinding has the correct role
                        if role_ref.get("name") == role_name:
                            # Check if any subject is the vm-devs group
                            for subject in subjects:
                                if (
                                    subject.get("kind") == "Group"
                                    and subject.get("name") == group_name
                                ):
                                    found = True
                                    break

                        if found:
                            break

                    if not found:
                        step.add_error(
                            f"Group '{group_name}' does not have role '{role_name}' "
                            f"in namespace '{namespace}'"
                        )
                        self._add_permissions_error_message(step)
            except Exception:
                step.add_error(f"Failed to check role binding for group '{group_name}'")
                self._add_permissions_error_message(step)

    def grade_web_server_instancetype(self):
        """
        Grade the web-server-prod VirtualMachineClusterInstancetype.
        Checks that it exists and has 2 CPUs and 6Gi memory.
        """
        instancetype_name = "web-server-prod"

        with GradingStep(
            f"Checking VirtualMachineClusterInstancetype '{instancetype_name}'"
        ) as step:
            try:
                # VirtualMachineClusterInstancetype is cluster-scoped
                instancetype_selector = oc.selector(
                    f"virtualmachineclusterinstancetype/{instancetype_name}"
                )

                if instancetype_selector.count_existing() == 0:
                    step.add_error(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' does not exist"
                    )
                    self._add_template_error_message(step)
                    return

                instancetype_obj = instancetype_selector.object()
                instancetype_dict = instancetype_obj.as_dict()

                # Check CPU configuration
                try:
                    cpu = instancetype_dict["spec"]["cpu"]["guest"]
                    if cpu != 2:
                        step.add_error(
                            f"VirtualMachineClusterInstancetype "
                            f"'{instancetype_name}' has incorrect CPU count."
                        )
                        self._add_template_error_message(step)
                except (KeyError, TypeError):
                    step.add_error(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' has no CPU configuration"
                    )
                    self._add_template_error_message(step)

                # Check memory configuration
                try:
                    memory = instancetype_dict["spec"]["memory"]["guest"]
                    if memory != "6Gi":
                        step.add_error(
                            f"VirtualMachineClusterInstancetype "
                            f"'{instancetype_name}' has incorrect memory."
                        )
                        self._add_template_error_message(step)
                except (KeyError, TypeError):
                    step.add_error(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' has no memory configuration"
                    )
                    self._add_template_error_message(step)
            except Exception:
                step.add_error(
                    f"Failed to check VirtualMachineClusterInstancetype "
                    f"'{instancetype_name}'"
                )
                self._add_template_error_message(step)

    def grade_web_prod_bootable_volume(self, namespace: str):
        """
        Grade the web-prod bootable volume (DataSource) configuration.

        Args:
            namespace: The namespace where the DataSource should exist
        """
        ds_name = "web-prod"

        with GradingStep(f"Checking DataSource '{ds_name}' configuration") as step:
            try:
                with oc.project(namespace):
                    ds_selector = oc.selector(f"datasource/{ds_name}")

                    if ds_selector.count_existing() == 0:
                        step.add_error(
                            f"DataSource '{ds_name}' does not exist "
                            f"in namespace '{namespace}'"
                        )
                        self._add_boot_source_error_message(step)
                        return

                    ds_obj = ds_selector.object()
                    ds_dict = ds_obj.as_dict()

                    # Check labels for instance type and preference
                    labels = ds_dict.get("metadata", {}).get("labels", {})

                    instancetype_label = "instancetype.kubevirt.io/default-instancetype"
                    if instancetype_label not in labels:
                        step.add_error(
                            f"DataSource '{ds_name}' is missing "
                            f"instance type label '{instancetype_label}'"
                        )
                        self._add_boot_source_error_message(step)
                    elif labels[instancetype_label] != "web-server-prod":
                        step.add_error(
                            f"DataSource '{ds_name}' has incorrect instance type label."
                        )
                        self._add_boot_source_error_message(step)

                    preference_label = "instancetype.kubevirt.io/default-preference"
                    if preference_label not in labels:
                        step.add_error(
                            f"DataSource '{ds_name}' is missing "
                            f"preference label '{preference_label}'"
                        )
                        self._add_boot_source_error_message(step)
                    elif labels[preference_label] != "rhel.9":
                        step.add_error(
                            f"DataSource '{ds_name}' has incorrect preference label."
                        )
                        self._add_boot_source_error_message(step)
            except Exception:
                step.add_error(f"Failed to check DataSource '{ds_name}'")
                self._add_boot_source_error_message(step)

    def grade_web1_vm(self, namespace: str):
        """
        Grade the web1 VM configuration.

        Args:
            namespace: The namespace where the VM should exist
        """
        vm_name = "web1"

        with GradingStep(f"Checking VM '{vm_name}' exists") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")

                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        self._add_vm_creation_error_message(step)
                        return

                    vm_obj = vm_selector.object()
            except Exception:
                step.add_error(f"Failed to check VM '{vm_name}'")
                self._add_vm_creation_error_message(step)
                return

        with GradingStep(
            f"Checking VM '{vm_name}' uses web-server-prod instancetype"
        ) as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        self._add_vm_creation_error_message(step)
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()

                    # Check instancetype reference
                    try:
                        instancetype = vm_dict["spec"].get("instancetype")
                        if instancetype is None:
                            step.add_error(
                                f"VM '{vm_name}' has no instancetype configured"
                            )
                            self._add_vm_creation_error_message(step)
                        else:
                            kind = instancetype.get("kind")
                            name = instancetype.get("name")

                            if kind != "virtualmachineclusterinstancetype":
                                step.add_error(
                                    f"VM '{vm_name}' uses incorrect instancetype kind."
                                )
                                self._add_vm_creation_error_message(step)

                            if name != "web-server-prod":
                                step.add_error(
                                    f"VM '{vm_name}' uses incorrect instancetype."
                                )
                                self._add_vm_creation_error_message(step)
                    except (KeyError, TypeError):
                        step.add_error(
                            f"VM '{vm_name}' has invalid instancetype configuration"
                        )
                        self._add_vm_creation_error_message(step)
            except Exception:
                step.add_error(f"Failed to check VM '{vm_name}' instancetype")
                self._add_vm_creation_error_message(step)

        with GradingStep(f"Checking VM '{vm_name}' uses web-prod datasource") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        self._add_vm_creation_error_message(step)
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()

                    # Check dataVolumeTemplates for web-prod datasource reference
                    try:
                        dvts = vm_dict["spec"].get("dataVolumeTemplates", [])
                        web_prod_found = False

                        for dvt in dvts:
                            # Check for sourceRef pointing to DataSource
                            source_ref = dvt.get("spec", {}).get("sourceRef", {})
                            if source_ref:
                                kind = source_ref.get("kind", "").lower()
                                name = source_ref.get("name")
                                if kind == "datasource" and name == "web-prod":
                                    web_prod_found = True
                                    break

                        if not web_prod_found:
                            step.add_error(
                                f"VM '{vm_name}' does not use 'web-prod' "
                                f"DataSource in dataVolumeTemplates"
                            )
                            self._add_vm_creation_error_message(step)
                    except (KeyError, TypeError):
                        step.add_error(
                            f"VM '{vm_name}' has invalid volume configuration"
                        )
                        self._add_vm_creation_error_message(step)
            except Exception:
                step.add_error(f"Failed to check VM '{vm_name}' datasource")
                self._add_vm_creation_error_message(step)

        with GradingStep(f"Checking VM '{vm_name}' cloud-init configuration") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        self._add_vm_creation_error_message(step)
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()
                    self._check_cloud_init(
                        vm_dict, f"VM '{vm_name}'", step, "devops", "redhatops"
                    )
            except Exception:
                step.add_error(f"Failed to check VM '{vm_name}' cloud-init")
                self._add_vm_creation_error_message(step)

    def grade_master03_maintenance(self):
        """
        Grade that master03 node is in maintenance mode.
        Checks that the node has unschedulable: true.
        """
        node_name = "master03"

        with GradingStep(
            f"Checking that node '{node_name}' is in maintenance mode"
        ) as step:
            try:
                node_selector = oc.selector(f"node/{node_name}")
                if node_selector.count_existing() == 0:
                    step.add_error(f"Node '{node_name}' does not exist")
                    self._add_maintenance_error_message(step)
                    return

                node_obj = node_selector.object()
                node_dict = node_obj.as_dict()

                # Check node spec for unschedulable
                spec = node_dict.get("spec", {})
                unschedulable = spec.get("unschedulable", False)
                if not unschedulable:
                    step.add_error(
                        f"Node '{node_name}' is not marked as unschedulable."
                    )
                    self._add_maintenance_error_message(step)

            except Exception:
                step.add_error(
                    f"Failed to check maintenance mode for node '{node_name}'"
                )
                self._add_maintenance_error_message(step)

    def grade_vm_motd_step(self, vm_name, namespace):
        """
        Grade that the VM has the 'Authorized Use Only' message in /etc/motd.

        Args:
            vm_name: The name of the VM to check
            namespace: The namespace where the VM exists
        """
        with GradingStep(
            f"Checking that the {vm_name} VM has the 'Authorized Use Only' message"
        ) as step:
            with oc.project(namespace):
                vm_selector = oc.selector(f"vm/{vm_name}")
                if vm_selector.count_existing() == 0:
                    step.add_error(f"VM '{vm_name}' does not exist")
                    self._add_vm_creation_error_message(step)
                    return

            try:
                # Connect via SSH and read the /etc/motd file
                result = commands.run_command(
                    f"KUBECONFIG=/home/student/.auth/ocp4-kubeconfig "
                    f"timeout 30 /usr/local/bin/virtctl ssh "
                    f"devops@{vm_name} -n {namespace} --known-hosts= "
                    f"--identity-file=/home/student/.ssh/lab_rsa "
                    f"--command='cat /etc/motd'",
                    shell=True,
                )

                if result.returncode != 0:
                    step.add_error(
                        f"Cannot connect to VM '{vm_name}' via SSH or read /etc/motd"
                    )
                    self._add_vm_creation_error_message(step)
                    return

                motd_content = result.stdout
                if isinstance(motd_content, bytes):
                    motd_content = motd_content.decode("utf-8", errors="replace")

                # Check if the content contains "Authorized Use Only" (case-insensitive)
                expected_text = "Authorized Use Only"
                if expected_text.lower() not in motd_content.lower():
                    step.add_error(
                        f"VM '{vm_name}' /etc/motd does not contain '{expected_text}'."
                    )
                    self._add_vm_creation_error_message(step)
            except Exception:
                step.add_error(f"Failed to check /etc/motd on VM '{vm_name}'")
                self._add_vm_creation_error_message(step)

    def uncordon_master03_step(self):
        """Remove master03 node from maintenance mode by uncordoning it."""
        with Step("Removing master03 node from maintenance mode", fatal=False) as step:
            try:
                # Uncordon the master03 node (mark it schedulable again)
                oc.invoke("adm", ["uncordon", "master03"])
                step.add_message("Successfully uncordoned master03 node")
            except Exception:
                step.add_error("Failed to uncordon master03 node")

    def delete_web_prod_bootable_volume_step(self, namespace: str):
        """
        Delete the web-prod bootable volume (DataSource).

        Args:
            namespace: The namespace where the DataSource exists
        """
        ds_name = "web-prod"

        with Step(
            f"Deleting DataSource '{ds_name}' from namespace '{namespace}'",
            fatal=False,
        ) as step:
            try:
                with oc.project(namespace):
                    ds_selector = oc.selector(f"datasource/{ds_name}")

                    if ds_selector.count_existing() > 0:
                        ds_selector.delete()
                        step.add_message(f"DataSource '{ds_name}' deleted successfully")
                    else:
                        step.add_message(
                            f"DataSource '{ds_name}' does not exist, skipping"
                        )
            except Exception:
                step.add_error(f"Failed to delete DataSource '{ds_name}'")

    def delete_web_server_prod_instancetype_step(self):
        """Delete the web-server-prod VirtualMachineClusterInstancetype."""
        instancetype_name = "web-server-prod"

        with Step(
            f"Deleting VirtualMachineClusterInstancetype '{instancetype_name}'",
            fatal=False,
        ) as step:
            try:
                # VirtualMachineClusterInstancetype is cluster-scoped
                instancetype_selector = oc.selector(
                    f"virtualmachineclusterinstancetype/{instancetype_name}"
                )

                if instancetype_selector.count_existing() > 0:
                    instancetype_selector.delete()
                    step.add_message(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' deleted successfully"
                    )
                else:
                    step.add_message(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' does not exist, skipping"
                    )
            except Exception:
                step.add_error(
                    f"Failed to delete VirtualMachineClusterInstancetype "
                    f"'{instancetype_name}'"
                )

    def delete_role_from_vm_admins_group_step(self, namespace: str):
        """
        Remove the kubevirt.io:admin role from the vm-devs group.

        Args:
            namespace: The namespace where the role binding exists
        """
        group_name = "vm-devs"
        role_name = "kubevirt.io:admin"

        with Step(
            f"Removing {role_name} role from {group_name} group "
            f"in {namespace} namespace",
            fatal=False,
        ) as step:
            try:
                with oc.project(namespace):
                    # Check if rolebinding exists
                    rolebinding_selector = oc.selector("rolebinding")
                    rolebindings = rolebinding_selector.objects()

                    found = False
                    for rb in rolebindings:
                        rb_dict = rb.as_dict()
                        role_ref = rb_dict.get("roleRef", {})
                        subjects = rb_dict.get("subjects", [])

                        if role_ref.get("name") == role_name:
                            for subject in subjects:
                                if (
                                    subject.get("kind") == "Group"
                                    and subject.get("name") == group_name
                                ):
                                    found = True
                                    break
                        if found:
                            break

                    if found:
                        oc.invoke(
                            verb="policy",
                            cmd_args=[
                                "remove-role-from-group",
                                role_name,
                                group_name,
                                "-n",
                                namespace,
                            ],
                        )
                        step.add_message(
                            f"Successfully removed {role_name} role "
                            f"from {group_name} group"
                        )
                    else:
                        step.add_message(
                            f"Role binding for {role_name} and {group_name} "
                            f"does not exist, skipping"
                        )
            except Exception:
                step.add_error(
                    f"Failed to remove {role_name} role from {group_name} group"
                )

    def delete_vm_admins_group_step(self):
        """Delete the vm-devs group."""
        group_name = "vm-devs"

        with Step(f"Deleting group '{group_name}'", fatal=False) as step:
            try:
                group_selector = oc.selector(f"group/{group_name}")

                if group_selector.count_existing() > 0:
                    group_selector.delete()
                    step.add_message(f"Group '{group_name}' deleted successfully")
                else:
                    step.add_message(f"Group '{group_name}' does not exist, skipping")
            except Exception:
                step.add_error(f"Failed to delete group '{group_name}'")

    def _get_vm_from_template(self, namespace, template_name, step):
        """
        Get the VM object from a template.

        Args:
            namespace: The namespace where the template exists
            template_name: The name of the template
            step: The GradingStep to add errors to

        Returns:
            The VM object if found, None otherwise
        """
        with oc.project(namespace):
            template_selector = oc.selector(f"template/{template_name}")
            if template_selector.count_existing() == 0:
                step.add_error(f"Template '{template_name}' does not exist")
                return None

            template_obj = template_selector.object()
            template_dict = template_obj.as_dict()

            # Find the VM object in the template's objects
            objects = template_dict.get("objects", [])
            for obj in objects:
                if obj.get("kind") == "VirtualMachine":
                    return obj

            step.add_error(
                f"Template '{template_name}' does not contain a VirtualMachine object"
            )
            return None

    def _check_rootdisk(
        self, vm_spec, resource_name, step, expected_pvc="mariadb-server"
    ):
        """
        Check if the VM spec has correct rootdisk configuration.

        Args:
            vm_spec: The VM spec dict to check
            resource_name: Name of the resource (for error messages)
            step: The GradingStep to add errors to
            expected_pvc: The expected PVC name
        """
        try:
            volumes = vm_spec["spec"]["template"]["spec"]["volumes"]
            volume_dict = {vol["name"]: vol for vol in volumes}
        except (KeyError, TypeError):
            step.add_error(f"{resource_name} has no volumes defined")
            return

        if "rootdisk" not in volume_dict:
            step.add_error(f"{resource_name} is missing 'rootdisk' volume")
        else:
            rootdisk = volume_dict["rootdisk"]
            if "persistentVolumeClaim" not in rootdisk:
                step.add_error(f"{resource_name} rootdisk is not using a PVC")
            else:
                pvc_name = rootdisk["persistentVolumeClaim"]["claimName"]
                if pvc_name != expected_pvc:
                    step.add_error(
                        f"{resource_name} rootdisk is using PVC '{pvc_name}', "
                        f"expected '{expected_pvc}'"
                    )

    def _check_cloud_init(
        self,
        vm_spec,
        resource_name,
        step,
        expected_user="developer",
        expected_password="developer",
    ):
        """
        Check if the VM spec has correct cloud-init configuration.

        Args:
            vm_spec: The VM spec dict to check
            resource_name: Name of the resource (for error messages)
            step: The GradingStep to add errors to
            expected_user: The expected cloud-init user
            expected_password: The expected cloud-init password
        """
        cloud_init_data = None
        try:
            volumes = vm_spec["spec"]["template"]["spec"]["volumes"]
            for volume in volumes:
                if "cloudInitNoCloud" in volume:
                    cloud_init_data = volume["cloudInitNoCloud"].get("userData", "")
                    break
        except (KeyError, TypeError):
            pass

        if not cloud_init_data:
            step.add_error(f"{resource_name} has no cloud-init configuration")
        else:
            try:
                cloud_init = yaml.safe_load(cloud_init_data)
                user = cloud_init.get("user")
                password = cloud_init.get("password")

                if user != expected_user:
                    step.add_error(
                        f"{resource_name} cloud-init does not have user set "
                        f"to '{expected_user}'. Found: '{user or 'None'}'"
                    )

                if password != expected_password:
                    step.add_error(
                        f"{resource_name} cloud-init does not have password "
                        f"set to '{expected_password}'. Found: '{password or 'None'}'"
                    )
            except yaml.YAMLError:
                step.add_error(
                    f"{resource_name} has invalid cloud-init YAML configuration"
                )
