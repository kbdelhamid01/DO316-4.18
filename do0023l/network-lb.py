# Assisted by Cursor AI


from labs.activities import GuidedExercise

from do0023l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpcli.resources import delete_resource
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource
from labs.ui.step import Step

from do0023l.prefunctions import prestart, prestart_virt, prefinish

import openshift as oc


class NetworkLB(GuidedExercise):
    __LAB__ = "network-lb"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel9-mariadb")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Grant developer access to metallb-system project
        self._grant_developer_access_to_project()

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            with Step("Create the mariadb-server VM"):
                oc.apply(
                    create_vm_object_from_datasource(
                        vmname="mariadb-server",
                        namespace=self.__LAB__,
                        datasource="rhel9-mariadb",
                        user="developer",
                        password="developer",
                    )
                )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Clean up developer access to metallb-system project
        self._cleanup_developer_access_to_project()

    def _grant_developer_access_to_project(self):
        """
        Grant the developer user view access to the metallb-system project.
        This allows the developer to inspect MetalLB configuration and resources.
        """
        with Step("Grant developer user view access to metallb-system project"):
            # Create a RoleBinding to grant the developer user view access
            # to metallb-system
            rolebinding = {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "RoleBinding",
                "metadata": {
                    "name": "developer-view-metallb",
                    "namespace": "metallb-system",
                },
                "subjects": [
                    {
                        "kind": "User",
                        "name": "developer",
                        "apiGroup": "rbac.authorization.k8s.io",
                    }
                ],
                "roleRef": {
                    "kind": "ClusterRole",
                    "name": "view",
                    "apiGroup": "rbac.authorization.k8s.io",
                },
            }
            oc.apply(rolebinding)

    def _cleanup_developer_access_to_project(self):
        """
        Clean up the developer user's view access to the metallb-system project.
        This removes the RoleBinding created during lab setup.
        """
        with Step("Remove developer user access to metallb-system project"):
            try:
                # Delete the RoleBinding
                delete_resource(
                    "rolebinding", "developer-view-metallb", "metallb-system"
                )
            except Exception as e:
                # If the RoleBinding doesn't exist or can't be deleted,
                # log but don't fail
                print(f"Note: Could not delete RoleBinding developer-view-metallb: {e}")
