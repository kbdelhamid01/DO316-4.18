from labs.activities import Lab
from labs.ui import Step, GradingStep
from labs.common.utils import wait_until
from labs.common import commands
import openshift as oc
import yaml

from rht_labs_ocpcli.projects import (
    delete_project_step,
    create_project_step,
    _project_exists,
)

from rht_labs_ocpvirt.vm import (
    delete_all_vms_step,
)

from rht_labs_ocpvirt.operator import import_ssh_key

from do0028l.prefunctions import prestart, prestart_virt, prefinish

from do0028l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class ReplicatingReview(Lab):
    __LAB__ = "replicating-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create the PVC containing the mariadb qcow image
        self.create_mariadb_pvc_step(namespace=self.__LAB__)

        # Import the lab-rsa SSH key to the project
        import_ssh_key(project=self.__LAB__, secret_name="lab-rsa")

    def grade(self):
        self.grade_mariadb_template(namespace=self.__LAB__)
        self.grade_mariadb_vm(namespace=self.__LAB__)
        self.grade_web_server_instancetype()
        self.grade_web_prod_datavolume(namespace=self.__LAB__)
        self.grade_web_prod_datasource(namespace=self.__LAB__)
        self.grade_www_vm(namespace=self.__LAB__)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the hello-web VM
        delete_all_vms_step()

        # Delete the cluster instance type
        self.delete_cluster_instancetype()

        # Delete the project
        delete_project_step(self.__LAB__)

        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)

    def delete_cluster_instancetype(self):
        """
        Delete the web-server-prod VirtualMachineClusterInstancetype.
        """
        instancetype_name = "web-server-prod"

        with Step(
            f"Deleting VirtualMachineClusterInstancetype '{instancetype_name}'"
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
            except Exception as e:
                step.add_error(
                    f"Failed to delete VirtualMachineClusterInstancetype "
                    f"'{instancetype_name}': {str(e)}"
                )

    # Helper methods for common grading checks

    def _check_eviction_strategy(self, vm_spec, resource_name, step):
        """
        Check if the VM spec has LiveMigrate eviction strategy.

        Args:
            vm_spec: The VM spec dict to check
            resource_name: Name of the resource (for error messages)
            step: The GradingStep to add errors to
        """
        try:
            eviction_strategy = vm_spec["spec"]["template"]["spec"].get(
                "evictionStrategy"
            )
        except (KeyError, TypeError):
            eviction_strategy = None

        if eviction_strategy != "LiveMigrate":
            step.add_error(
                f"{resource_name} does not have LiveMigrate eviction "
                f"strategy. Found: {eviction_strategy or 'None'}"
            )

    def _check_cloud_init(self, vm_spec, resource_name, step):
        """
        Check if the VM spec has correct cloud-init configuration.

        Args:
            vm_spec: The VM spec dict to check
            resource_name: Name of the resource (for error messages)
            step: The GradingStep to add errors to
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

                if user != "dbadmin":
                    step.add_error(
                        f"{resource_name} cloud-init does not have user set "
                        f"to 'dbadmin'. Found: '{user or 'None'}'"
                    )

                if password != "redhatocp":
                    step.add_error(
                        f"{resource_name} cloud-init does not have password "
                        f"set to 'redhatocp'. Found: '{password or 'None'}'"
                    )
            except yaml.YAMLError:
                step.add_error(
                    f"{resource_name} has invalid cloud-init YAML configuration"
                )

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

    def _check_tmpdata_volume_exists(self, vm_spec, resource_name, step):
        """
        Check if the VM spec has tmpdata volume.

        Args:
            vm_spec: The VM spec dict to check
            resource_name: Name of the resource (for error messages)
            step: The GradingStep to add errors to

        Returns:
            The volume_dict if successful, None otherwise
        """
        try:
            volumes = vm_spec["spec"]["template"]["spec"]["volumes"]
            volume_dict = {vol["name"]: vol for vol in volumes}
        except (KeyError, TypeError):
            step.add_error(f"{resource_name} has no volumes defined")
            return None

        if "tmpdata" not in volume_dict:
            step.add_error(f"{resource_name} is missing 'tmpdata' volume")
            return None

        return volume_dict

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

            except Exception as e:
                step.add_error(f"Failed to create DataVolume: {str(e)}")

    def grade_mariadb_template(self, namespace: str):
        """
        Grade the mariadb-server template configuration.

        Args:
            namespace: The namespace where the template should exist
        """
        template_name = "mariadb-server"

        with GradingStep(f"Checking that template '{template_name}' exists") as step:
            try:
                with oc.project(namespace):
                    template_selector = oc.selector(f"template/{template_name}")

                    if template_selector.count_existing() == 0:
                        step.add_error(
                            f"Template '{template_name}' does not exist "
                            f"in namespace '{namespace}'"
                        )
                        return

                    template_obj = template_selector.object()
                    template_dict = template_obj.as_dict()

                    # Check template labels
                    labels = template_dict.get("metadata", {}).get("labels", {})

                    # Check that it's cloned from rhel9-server-small
                    parent_template_label = "vm.kubevirt.io/template"
                    expected_parent = "rhel9-server-small"

                    if parent_template_label not in labels:
                        step.add_error(
                            f"Template '{template_name}' is missing "
                            f"label '{parent_template_label}'"
                        )
                    elif labels[parent_template_label] != expected_parent:
                        step.add_error(
                            f"Template '{template_name}' is not cloned "
                            f"from '{expected_parent}'. Found: "
                            f"'{labels[parent_template_label]}'"
                        )
            except Exception as e:
                step.add_error(f"Failed to check template '{template_name}': {str(e)}")

        # Get the VM object from the template for additional checks
        with GradingStep(
            f"Checking template '{template_name}' eviction strategy"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if vm_obj:
                    self._check_eviction_strategy(
                        vm_obj, f"Template '{template_name}' VM", step
                    )
            except Exception as e:
                step.add_error(
                    f"Failed to check template '{template_name}' eviction "
                    f"strategy: {str(e)}"
                )

        with GradingStep(
            f"Checking template '{template_name}' cloud-init configuration"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if vm_obj:
                    self._check_cloud_init(
                        vm_obj, f"Template '{template_name}' VM", step
                    )
            except Exception as e:
                step.add_error(
                    f"Failed to check template '{template_name}' cloud-init: {str(e)}"
                )

        with GradingStep(
            f"Checking template '{template_name}' disk configuration"
        ) as step:
            try:
                vm_obj = self._get_vm_from_template(namespace, template_name, step)
                if not vm_obj:
                    return

                # Check rootdisk
                self._check_rootdisk(vm_obj, f"Template '{template_name}' VM", step)

                # Check tmpdata volume exists
                volume_dict = self._check_tmpdata_volume_exists(
                    vm_obj, f"Template '{template_name}' VM", step
                )

                if volume_dict and "tmpdata" in volume_dict:
                    tmpdata = volume_dict["tmpdata"]
                    if "dataVolume" in tmpdata:
                        # For template, check dataVolumeTemplates
                        dv_templates = vm_obj.get("spec", {}).get(
                            "dataVolumeTemplates", []
                        )
                        tmpdata_dv_found = False

                        for dv_template in dv_templates:
                            dv_spec = dv_template.get("spec", {})
                            storage_spec = dv_spec.get("storage") or dv_spec.get("pvc")

                            if storage_spec:
                                try:
                                    storage_size = storage_spec["resources"][
                                        "requests"
                                    ]["storage"]
                                    source = dv_spec.get("source", {})
                                    if "blank" in source:
                                        tmpdata_dv_found = True
                                        if storage_size != "5Gi":
                                            step.add_error(
                                                f"Template '{template_name}' VM "
                                                f"tmpdata has incorrect storage "
                                                f"size. Expected '5Gi', got "
                                                f"'{storage_size}'"
                                            )
                                        break
                                except (KeyError, TypeError):
                                    pass

                        if not tmpdata_dv_found:
                            step.add_error(
                                f"Template '{template_name}' VM tmpdata "
                                f"DataVolume configuration not found or incomplete"
                            )

            except Exception as e:
                step.add_error(
                    f"Failed to check template '{template_name}' disks: {str(e)}"
                )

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
                    return

                instancetype_obj = instancetype_selector.object()
                instancetype_dict = instancetype_obj.as_dict()

                # Check CPU configuration
                try:
                    cpu = instancetype_dict["spec"]["cpu"]["guest"]
                    if cpu != 2:
                        step.add_error(
                            f"VirtualMachineClusterInstancetype "
                            f"'{instancetype_name}' has incorrect CPU count. "
                            f"Expected 2, got {cpu}"
                        )
                except (KeyError, TypeError):
                    step.add_error(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' has no CPU configuration"
                    )

                # Check memory configuration
                try:
                    memory = instancetype_dict["spec"]["memory"]["guest"]
                    if memory != "6Gi":
                        step.add_error(
                            f"VirtualMachineClusterInstancetype "
                            f"'{instancetype_name}' has incorrect memory. "
                            f"Expected '6Gi', got '{memory}'"
                        )
                except (KeyError, TypeError):
                    step.add_error(
                        f"VirtualMachineClusterInstancetype "
                        f"'{instancetype_name}' has no memory configuration"
                    )
            except Exception as e:
                step.add_error(
                    f"Failed to check VirtualMachineClusterInstancetype "
                    f"'{instancetype_name}': {str(e)}"
                )

    def grade_web_prod_datavolume(self, namespace: str):
        """
        Grade the web-prod DataVolume configuration.

        Args:
            namespace: The namespace where the DataVolume should exist
        """
        dv_name = "web-prod"

        with GradingStep(f"Checking DataVolume '{dv_name}' configuration") as step:
            try:
                with oc.project(namespace):
                    dv_selector = oc.selector(f"datavolume/{dv_name}")

                    if dv_selector.count_existing() == 0:
                        step.add_error(
                            f"DataVolume '{dv_name}' does not exist "
                            f"in namespace '{namespace}'"
                        )
                        return

                    dv_obj = dv_selector.object()
                    dv_dict = dv_obj.as_dict()

                    # Check source is upload
                    try:
                        source = dv_dict["spec"]["source"]
                        if "upload" not in source:
                            step.add_error(
                                f"DataVolume '{dv_name}' does not use upload source"
                            )
                    except (KeyError, TypeError):
                        step.add_error(
                            f"DataVolume '{dv_name}' has invalid source configuration"
                        )

                    # Check storage configuration
                    try:
                        storage_spec = dv_dict["spec"]["storage"]

                        # Check storage class
                        storage_class = storage_spec.get("storageClassName")
                        expected_sc = (
                            "ocs-external-storagecluster-ceph-rbd-virtualization"
                        )
                        if storage_class != expected_sc:
                            step.add_error(
                                f"DataVolume '{dv_name}' has incorrect "
                                f"storage class. Expected '{expected_sc}', "
                                f"got '{storage_class}'"
                            )

                        # Check storage size
                        storage_size = (
                            storage_spec.get("resources", {})
                            .get("requests", {})
                            .get("storage")
                        )
                        if storage_size != "30Gi":
                            step.add_error(
                                f"DataVolume '{dv_name}' has incorrect "
                                f"storage size. Expected '30Gi', "
                                f"got '{storage_size}'"
                            )

                        # Check access modes
                        access_modes = storage_spec.get("accessModes", [])
                        if "ReadWriteMany" not in access_modes:
                            step.add_error(
                                f"DataVolume '{dv_name}' does not have "
                                f"ReadWriteMany access mode. "
                                f"Found: {access_modes}"
                            )

                        # Check volume mode
                        volume_mode = storage_spec.get("volumeMode")
                        if volume_mode != "Block":
                            step.add_error(
                                f"DataVolume '{dv_name}' has incorrect "
                                f"volume mode. Expected 'Block', "
                                f"got '{volume_mode}'"
                            )
                    except (KeyError, TypeError):
                        step.add_error(
                            f"DataVolume '{dv_name}' has invalid storage configuration"
                        )

                    # Check labels for instance type and preference
                    labels = dv_dict.get("metadata", {}).get("labels", {})

                    instancetype_label = "instancetype.kubevirt.io/default-instancetype"
                    if instancetype_label not in labels:
                        step.add_error(
                            f"DataVolume '{dv_name}' is missing "
                            f"instance type label '{instancetype_label}'"
                        )
                    elif labels[instancetype_label] != "web-server-prod":
                        step.add_error(
                            f"DataVolume '{dv_name}' has incorrect "
                            f"instance type label. Expected "
                            f"'web-server-prod', got "
                            f"'{labels[instancetype_label]}'"
                        )

                    preference_label = "instancetype.kubevirt.io/default-preference"
                    if preference_label not in labels:
                        step.add_error(
                            f"DataVolume '{dv_name}' is missing "
                            f"preference label '{preference_label}'"
                        )
                    elif labels[preference_label] != "rhel.9":
                        step.add_error(
                            f"DataVolume '{dv_name}' has incorrect "
                            f"preference label. Expected 'rhel.9', "
                            f"got '{labels[preference_label]}'"
                        )
            except Exception as e:
                step.add_error(f"Failed to check DataVolume '{dv_name}': {str(e)}")

    def grade_web_prod_datasource(self, namespace: str):
        """
        Grade the web-prod DataSource configuration.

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
                        return

                    ds_obj = ds_selector.object()
                    ds_dict = ds_obj.as_dict()

                    # Check source PVC
                    try:
                        source = ds_dict["spec"]["source"]
                        if "pvc" not in source:
                            step.add_error(
                                f"DataSource '{ds_name}' does not use PVC source"
                            )
                        else:
                            pvc_source = source["pvc"]
                            pvc_name = pvc_source.get("name")
                            pvc_namespace = pvc_source.get("namespace")

                            if pvc_name != "web-prod":
                                step.add_error(
                                    f"DataSource '{ds_name}' references "
                                    f"incorrect PVC. Expected 'web-prod', "
                                    f"got '{pvc_name}'"
                                )

                            if pvc_namespace != namespace:
                                step.add_error(
                                    f"DataSource '{ds_name}' references "
                                    f"PVC in incorrect namespace. Expected "
                                    f"'{namespace}', got '{pvc_namespace}'"
                                )
                    except (KeyError, TypeError):
                        step.add_error(
                            f"DataSource '{ds_name}' has invalid source configuration"
                        )

                    # Check labels for instance type and preference
                    labels = ds_dict.get("metadata", {}).get("labels", {})

                    instancetype_label = "instancetype.kubevirt.io/default-instancetype"
                    if instancetype_label not in labels:
                        step.add_error(
                            f"DataSource '{ds_name}' is missing "
                            f"instance type label '{instancetype_label}'"
                        )
                    elif labels[instancetype_label] != "web-server-prod":
                        step.add_error(
                            f"DataSource '{ds_name}' has incorrect "
                            f"instance type label. Expected "
                            f"'web-server-prod', got "
                            f"'{labels[instancetype_label]}'"
                        )

                    preference_label = "instancetype.kubevirt.io/default-preference"
                    if preference_label not in labels:
                        step.add_error(
                            f"DataSource '{ds_name}' is missing "
                            f"preference label '{preference_label}'"
                        )
                    elif labels[preference_label] != "rhel.9":
                        step.add_error(
                            f"DataSource '{ds_name}' has incorrect "
                            f"preference label. Expected 'rhel.9', "
                            f"got '{labels[preference_label]}'"
                        )
            except Exception as e:
                step.add_error(f"Failed to check DataSource '{ds_name}': {str(e)}")

    def grade_www_vm(self, namespace: str):
        """
        Grade the www VM configuration and functionality.

        Args:
            namespace: The namespace where the VM should exist
        """
        vm_name = "www"

        with GradingStep(f"Checking VM '{vm_name}' exists and is running") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")

                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()

                    # Check if VM is running
                    vm_status = vm_dict.get("status", {}).get(
                        "printableStatus", "Unknown"
                    )

                    if vm_status != "Running":
                        step.add_error(
                            f"VM '{vm_name}' is not running. "
                            f"Current status: {vm_status}"
                        )
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}': {str(e)}")

        with GradingStep(
            f"Checking VM '{vm_name}' uses web-server-prod instancetype"
        ) as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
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
                        else:
                            kind = instancetype.get("kind")
                            name = instancetype.get("name")

                            if kind != "virtualmachineclusterinstancetype":
                                step.add_error(
                                    f"VM '{vm_name}' uses incorrect "
                                    f"instancetype kind. Expected "
                                    f"'virtualmachineclusterinstancetype', "
                                    f"got '{kind}'"
                                )

                            if name != "web-server-prod":
                                step.add_error(
                                    f"VM '{vm_name}' uses incorrect "
                                    f"instancetype. Expected 'web-server-prod', "
                                    f"got '{name}'"
                                )
                    except (KeyError, TypeError):
                        step.add_error(
                            f"VM '{vm_name}' has invalid instancetype configuration"
                        )
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}' instancetype: {str(e)}")

        with GradingStep(f"Checking VM '{vm_name}' uses web-prod datasource") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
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
                    except (KeyError, TypeError):
                        step.add_error(
                            f"VM '{vm_name}' has invalid volume configuration"
                        )
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}' datasource: {str(e)}")

        with GradingStep(
            f"Checking SSH connectivity to VM '{vm_name}' as devops user"
        ) as step:
            try:
                # Test SSH connectivity using virtctl
                result = commands.run_command(
                    f"/usr/local/bin/virtctl ssh devops@{vm_name} -n {namespace} "
                    f"--known-hosts= --command='echo SSH test successful'",
                    shell=True,
                )

                if result.returncode != 0:
                    stderr = result.stderr
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode("utf-8", errors="replace")
                    step.add_error(f"Cannot connect to VM '{vm_name}' via SSH.")
            except Exception as e:
                step.add_error(
                    f"Failed to test SSH connectivity to VM '{vm_name}': {str(e)}"
                )

        with GradingStep(
            f"Checking web server on VM '{vm_name}' returns correct content"
        ) as step:
            try:
                # Test web server inside the VM using virtctl ssh
                result = commands.run_command(
                    f"/usr/local/bin/virtctl ssh devops@{vm_name} -n {namespace} "
                    f"--command='curl localhost'",
                    shell=True,
                )

                if result.returncode != 0:
                    stderr = result.stderr
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode("utf-8", errors="replace")
                    step.add_error(f"Cannot access web server on VM '{vm_name}'.")
                else:
                    output = result.stdout
                    if isinstance(output, bytes):
                        output = output.decode("utf-8", errors="replace")

                    expected_text = "Hello, World! Welcome to Red Hat Training."
                    if expected_text not in output:
                        step.add_error(
                            f"Web server on VM '{vm_name}' does not return "
                            f"expected content. Expected to find "
                            f"'{expected_text}' in output"
                        )
            except Exception as e:
                step.add_error(f"Failed to test web server on VM '{vm_name}': {str(e)}")

    def grade_mariadb_vm(self, namespace: str):
        """
        Grade the mariadb VM configuration.

        Args:
            namespace: The namespace where the VM should exist
        """
        vm_name = "mariadb"

        with GradingStep(f"Checking that VM '{vm_name}' exists and is running") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")

                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()

                    # Check if VM is running
                    vm_status = vm_dict.get("status", {}).get(
                        "printableStatus", "Unknown"
                    )

                    if vm_status != "Running":
                        step.add_error(
                            f"VM '{vm_name}' is not running. "
                            f"Current status: {vm_status}"
                        )
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}': {str(e)}")

        with GradingStep(f"Checking VM '{vm_name}' template labels") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    labels = dict(vm_obj.model.metadata.labels)

                    # Check template label
                    template_label = "vm.kubevirt.io/template"
                    if template_label not in labels:
                        step.add_error(
                            f"VM '{vm_name}' is missing label '{template_label}'"
                        )
                    elif labels[template_label] != "mariadb-server":
                        step.add_error(
                            f"VM '{vm_name}' has incorrect template "
                            f"label. Expected 'mariadb-server', "
                            f"got '{labels[template_label]}'"
                        )

                    # Check template namespace label
                    namespace_label = "vm.kubevirt.io/template.namespace"
                    if namespace_label not in labels:
                        step.add_error(
                            f"VM '{vm_name}' is missing label '{namespace_label}'"
                        )
                    elif labels[namespace_label] != "replicating-review":
                        step.add_error(
                            f"VM '{vm_name}' has incorrect template "
                            f"namespace label. Expected "
                            f"'replicating-review', got "
                            f"'{labels[namespace_label]}'"
                        )
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}' labels: {str(e)}")

        with GradingStep(f"Checking VM '{vm_name}' eviction strategy") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()
                    self._check_eviction_strategy(vm_dict, f"VM '{vm_name}'", step)
            except Exception as e:
                step.add_error(
                    f"Failed to check VM '{vm_name}' eviction strategy: {str(e)}"
                )

        with GradingStep(f"Checking VM '{vm_name}' cloud-init configuration") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()
                    self._check_cloud_init(vm_dict, f"VM '{vm_name}'", step)
            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}' cloud-init: {str(e)}")

        with GradingStep(f"Checking VM '{vm_name}' disk configuration") as step:
            try:
                with oc.project(namespace):
                    vm_selector = oc.selector(f"vm/{vm_name}")
                    if vm_selector.count_existing() == 0:
                        step.add_error(f"VM '{vm_name}' does not exist")
                        return

                    vm_obj = vm_selector.object()
                    vm_dict = vm_obj.as_dict()

                    # Check rootdisk
                    self._check_rootdisk(vm_dict, f"VM '{vm_name}'", step)

                    # Navigate to volumes for tmpdata check
                    try:
                        volumes = vm_dict["spec"]["template"]["spec"]["volumes"]
                        volume_dict = {vol["name"]: vol for vol in volumes}
                    except (KeyError, TypeError):
                        step.add_error(f"VM '{vm_name}' has no volumes defined")
                        return

                    # Check tmpdata disk
                    if "tmpdata" not in volume_dict:
                        step.add_error(f"VM '{vm_name}' is missing 'tmpdata' volume")
                    else:
                        tmpdata = volume_dict["tmpdata"]
                        if "dataVolume" not in tmpdata:
                            step.add_error(
                                f"VM '{vm_name}' tmpdata is not using a DataVolume"
                            )
                        else:
                            dv_name = tmpdata["dataVolume"]["name"]

                            # Get the DataVolume to check its configuration
                            dv_selector = oc.selector(f"dv/{dv_name}")
                            if dv_selector.count_existing() == 0:
                                step.add_error(
                                    f"DataVolume '{dv_name}' for tmpdata does not exist"
                                )
                            else:
                                dv_obj = dv_selector.object()
                                dv_dict = dv_obj.as_dict()

                                try:
                                    dv_spec = dv_dict["spec"]
                                except (KeyError, TypeError):
                                    step.add_error(
                                        f"DataVolume '{dv_name}' has invalid spec"
                                    )
                                    return

                                # Check that it's a blank disk
                                source = dv_spec.get("source", {})
                                if "blank" not in source:
                                    step.add_error(
                                        f"VM '{vm_name}' tmpdata is not a "
                                        f"blank disk. Found source: {source}"
                                    )

                                # DataVolume can have either 'pvc' or 'storage'
                                # Try storage first (dataVolumeTemplate)
                                storage_spec = dv_spec.get("storage")
                                if storage_spec is None:
                                    # Fall back to pvc (standalone DataVolume)
                                    storage_spec = dv_spec.get("pvc")

                                if storage_spec is None:
                                    step.add_error(
                                        f"DataVolume '{dv_name}' has no "
                                        f"storage or pvc specification"
                                    )
                                    return

                                # Check storage class
                                storage_class = storage_spec.get("storageClassName")
                                expected_sc = (
                                    "ocs-external-storagecluster-"
                                    "ceph-rbd-virtualization"
                                )
                                if storage_class != expected_sc:
                                    step.add_error(
                                        f"VM '{vm_name}' tmpdata has "
                                        f"incorrect storage class. Expected "
                                        f"'{expected_sc}', got "
                                        f"'{storage_class}'"
                                    )

                                # Check storage size
                                try:
                                    storage_size = storage_spec["resources"][
                                        "requests"
                                    ]["storage"]
                                    if storage_size != "5Gi":
                                        step.add_error(
                                            f"VM '{vm_name}' tmpdata has "
                                            f"incorrect storage size. "
                                            f"Expected '5Gi', got "
                                            f"'{storage_size}'"
                                        )
                                except (KeyError, TypeError):
                                    step.add_error(
                                        f"VM '{vm_name}' tmpdata has no "
                                        f"storage size defined"
                                    )

                                # Check access modes
                                access_modes = storage_spec.get("accessModes", [])
                                if "ReadWriteMany" not in access_modes:
                                    step.add_error(
                                        f"VM '{vm_name}' tmpdata does not "
                                        f"have ReadWriteMany access mode. "
                                        f"Found: {access_modes}"
                                    )

            except Exception as e:
                step.add_error(f"Failed to check VM '{vm_name}' disks: {str(e)}")
