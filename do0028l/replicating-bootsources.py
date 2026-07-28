from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

import subprocess

from do0028l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpvirt.operator import import_ssh_key
from labs.ui.step import Step
from rht_labs_ocpcli.resources import delete_resource

from do0028l.prefunctions import prestart, prestart_virt, prefinish


class ReplicatingBootsources(GuidedExercise):
    __LAB__ = "replicating-bootsources"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Import the lab-rsa SSH key to the project
        import_ssh_key(project=self.__LAB__, secret_name="lab-rsa")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Remove the secrets created during the exercise
        self._remove_registry_secrets()

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        self._remove_local_containers(
            "registry.ocp4.example.com:8443/redhattraining/custom-boot-source"
        )
        self._remove_local_containers("registry.ocp4.example.com:8443/ubi9/ubi")

    def _remove_local_containers(self, container_image):
        """
        Remove the local container images
        """
        with Step(f"Remove local podman images {container_image}"):
            try:
                subprocess.run(
                    [
                        "podman",
                        "rmi",
                        container_image,
                        "exit",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            except Exception:
                pass

    def _remove_registry_secrets(self):
        """
        Remove the developer-registry-secret secrets created during the exercise
        """
        with Step("Remove developer-registry-secret secrets"):
            try:
                # Delete secret from openshift-virtualization-os-images namespace
                delete_resource(
                    kind="secret",
                    name="developer-registry-secret",
                    project="openshift-virtualization-os-images",
                    ignore_not_found=True,
                )

                # Delete secret from openshift-cnv namespace
                delete_resource(
                    kind="secret",
                    name="developer-registry-secret",
                    project="openshift-cnv",
                    ignore_not_found=True,
                )
            except Exception:
                pass
