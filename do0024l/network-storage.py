# Assisted by Cursor AI

# Note this is a copy of the `storage-external.py` exercise.
# This content is rendered in the networking chapter of DO256.
# Because the {gls_lab_script} keyword is used in the GE text,
# DO256 renders the exercise as `network-storage`, not `storage-external`.
from labs.activities import GuidedExercise

import yaml
import logging
from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource
from labs.ui.step import Step

import openshift as oc

import do0024l.common.nmstate as nm
from do0024l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)
from do0024l.prefunctions import prestart, prestart_virt, prefinish


class NetworkStorage(GuidedExercise):
    __LAB__ = "network-storage"
    LAB = "storage-external"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.LAB)

        wait_for_bootsource_step("rhel10-mariadb")

        if _project_exists(self.LAB):
            delete_project_step(self.LAB)

        # Deploy NMState instance
        nm.check_and_setup_nmstate()

        nm.wait_for_nmstate_webhook_and_set_failure_policy()

        # Wait for NodeNetworkState to be updated with ens4 interface
        nm.wait_for_nns_ens4_interface()

        # Deploy the OVS bridge
        nm.deploy_ovs_bridge()

        create_project_step(self.LAB)
        with Step("Create the iscsi-pv VM"):
            oc.apply(
                create_vm_object_from_datasource(
                    vmname="iscsi-pv",
                    namespace=self.LAB,
                    datasource="rhel10-mariadb",
                    user="admin",
                    password="redhat",
                )
            )

        with Step("Create the iscsi-external VM"):
            self._create_vm_with_repos()

        # Deploy NAD
        self._create_and_setup_nad()

        # Create iSCSI portal
        self._create_iscsi_portal()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Check for and remove any existing ovs bridges policies
        nm.remove_ovs_bridge_policies()

        # Delete the project
        delete_project_step(self.LAB)

        # Delete the PV
        self.delete_pv_step("iscsi-pv")

        # Delete the workdir
        delete_workdir_step_simplified(self.LAB)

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
                        "namespace": self.LAB,
                    },
                    "spec": {
                        "config": (
                            '{\n"cniVersion": "0.4.0",\n"name": "br0-network",'
                            '\n"type": "ovn-k8s-cni-overlay",'
                            f'\n"netAttachDefName": "{self.LAB}/br0-network",'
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

    def _create_vm_with_repos(self):
        vm = create_vm_object_from_datasource(
            vmname="iscsi-external",
            namespace=self.LAB,
            datasource="rhel10",
            user="admin",
            password="redhat",
        )

        # Get the current cloud-init userData
        current_userdata = vm.model.spec.template.spec.volumes[1].cloudInitNoCloud[
            "userData"
        ]

        # Parse the existing cloud-config
        cloud_config = yaml.safe_load(current_userdata)

        # Add the yum repositories inside the cloud-config
        if "yum_repos" not in cloud_config:
            cloud_config["yum_repos"] = {}

        cloud_config["yum_repos"]["rhel10-base"] = {
            "name": "RHEL10 BaseOS packages",
            "baseurl": "http://content.example.com/rhel10.0/x86_64/dvd/BaseOS",
            "gpgcheck": False,
            "enabled": True,
        }

        cloud_config["yum_repos"]["rhel10-appstream"] = {
            "name": "RHEL10 AppStream packages",
            "baseurl": "http://content.example.com/rhel10.0/x86_64/dvd/AppStream",
            "gpgcheck": False,
            "enabled": True,
        }

        # Add packages to install
        if "packages" not in cloud_config:
            cloud_config["packages"] = []

        cloud_config["packages"].append("iscsi-initiator-utils")

        # Add files to write
        if "write_files" not in cloud_config:
            cloud_config["write_files"] = []

        iscsi_script_content = (
            "#!/bin/bash\n\n"
            "# Start the iscsid service\n"
            "systemctl start --now iscsid\n\n"
            "# Discover the iSCSI targets\n"
            "iscsiadm -m discovery -t st -p server\n\n"
            "# Change the initiator name\n"
            'echo "InitiatorName=iqn.2021-10.com.example:client-server.disk2" > /etc/iscsi/initiatorname.iscsi\n\n'  # noqa: E501
            "# Restart the iscsid service\n"
            "systemctl restart iscsid\n\n"
            "# Log in to the iSCSI target\n"
            "iscsiadm -m node -T iqn.2021-10.com.example:server.disk2 -p server -l\n"
        )

        cloud_config["write_files"].append(
            {
                "path": "/home/admin/iscsi-script.sh",
                "content": iscsi_script_content,
                "permissions": "0755",
            }
        )

        # Add runcmd to fix ownership after user creation
        if "runcmd" not in cloud_config:
            cloud_config["runcmd"] = []

        cloud_config["runcmd"].extend(
            ["mkdir -p /home/admin", "chown admin:admin /home/admin/iscsi-script.sh"]
        )

        # Convert back to YAML string
        yaml_content = yaml.dump(
            cloud_config,
            default_flow_style=False,
            default_style=None,
            allow_unicode=True,
        )
        updated_userdata = "#cloud-config\n" + yaml_content

        # Update the VM's cloud-init configuration
        vm.model.spec.template.spec.volumes[1].cloudInitNoCloud["userData"] = (
            updated_userdata
        )

        # Apply the VM
        oc.apply(vm)

    def _create_iscsi_portal(self):
        """
        Create an iSCSI portal on the remote server using SSH.
        """
        with Step("Creating iSCSI portal") as step:
            import subprocess

            # First, check if the portal already exists
            check_command = [
                "ssh",
                "lab@192.168.51.40",
                "-J",
                "utility",
                (
                    "sudo targetcli "
                    "/iscsi/iqn.2021-10.com.example:server.disk2/tpg1/portals "
                    "ls"
                ),
            ]

            try:
                check_result = subprocess.run(
                    check_command, capture_output=True, text=True, timeout=30
                )

                # Check if portal 192.168.51.40 already exists in the output
                if (
                    check_result.returncode == 0
                    and "192.168.51.40" in check_result.stdout
                ):
                    logging.info(
                        "iSCSI portal 192.168.51.40 already exists, skipping creation"
                    )
                    return

                # Portal doesn't exist, create it
                create_command = [
                    "ssh",
                    "lab@192.168.51.40",
                    "-J",
                    "utility",
                    (
                        "sudo targetcli "
                        "/iscsi/iqn.2021-10.com.example:server.disk2/tpg1/portals "
                        "create 192.168.51.40"
                    ),
                ]

                result = subprocess.run(
                    create_command, capture_output=True, text=True, timeout=30
                )

                if result.returncode == 0:
                    logging.info(f"iSCSI portal created successfully: {result.stdout}")
                else:
                    step.add_error(f"Error creating iSCSI portal: {result.stderr}")
                    raise RuntimeError(
                        f"Failed to create iSCSI portal: {result.stderr}"
                    )

            except subprocess.TimeoutExpired:
                step.add_error("SSH command timed out")
                raise RuntimeError("Failed to create iSCSI portal: SSH timeout")
            except Exception as e:
                step.add_error(f"Failed to create iSCSI portal: {e}")
                raise RuntimeError(f"Failed to create iSCSI portal: {e}")

    def delete_pv_step(self, pv_name):
        """
        Delete a PV.
        """
        with Step(f"Deleting PV {pv_name}"):
            try:
                result = oc.selector(f"persistentvolume/{pv_name}")
                if result.objects():
                    result.delete()
            except Exception:
                pass
