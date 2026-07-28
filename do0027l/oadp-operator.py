from labs.activities import GuidedExercise
from labs.ui import Step


# from rht_labs_ocpcli.auth import as_user
# from rht_labs_ocpvirt.vm import create_vm_object_from_datasource

import openshift as oc

from do0027l.prefunctions import prestart, prestart_virt, prefinish

from do0027l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class OadpOperator(GuidedExercise):
    __LAB__ = "oadp-operator"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Delete DPA
        self.delete_dpa_step("oadp-backup", "openshift-adp")

        # Delete OBC
        self.delete_obc_step("vm-backup", "openshift-adp")

        # Delete cloud-credentials secret
        self.delete_cloud_credentials_secret_step("cloud-credentials", "openshift-adp")

    def delete_dpa_step(self, dpa_name, namespace):
        """
        Lab step to delete the Data Protection Application (DPA) from the namespace.

        Args:
            dpa_name (str): Name of the DPA to delete
            namespace (str): Namespace where the DPA is located
        """
        with Step(f"Deleting {dpa_name} DPA", fatal=True) as step:
            try:
                # Switch to the namespace
                with oc.project(namespace):
                    # Delete the DPA if it exists
                    dpa_selector = oc.selector(f"dpa/{dpa_name}")
                    if dpa_selector.objects():
                        dpa_selector.delete()

            except oc.OpenShiftPythonException as e:
                step.add_error(f"Error deleting Data Protection Application: {str(e)}")
                raise

    def delete_obc_step(self, obc_name, namespace):
        """
        Lab step to delete the Object Bucket Claim (OBC) from the namespace.

        Args:
            obc_name (str): Name of the OBC to delete
            namespace (str): Namespace where the OBC is located
        """
        with Step(f"Deleting {obc_name} OBC", fatal=True) as step:
            try:
                # Switch to the namespace
                with oc.project(namespace):
                    # Delete the OBC if it exists
                    obc_selector = oc.selector(f"obc/{obc_name}")
                    if obc_selector.objects():
                        obc_selector.delete()

            except oc.OpenShiftPythonException as e:
                step.add_error(f"Error deleting Object Bucket Claim: {str(e)}")
                raise

    def delete_cloud_credentials_secret_step(self, secret_name, namespace):
        """
        Lab step to delete the cloud-credentials secret from the namespace.

        Args:
            secret_name (str): Name of the secret to delete
            namespace (str): Namespace where the secret is located
        """
        with Step(f"Deleting {secret_name} secret", fatal=True) as step:
            try:
                # Switch to the namespace
                with oc.project(namespace):
                    # Delete the secret if it exists
                    secret_selector = oc.selector(f"secret/{secret_name}")
                    if secret_selector.objects():
                        secret_selector.delete()

            except oc.OpenShiftPythonException as e:
                step.add_error(f"Error deleting {secret_name} secret: {str(e)}")
                raise
