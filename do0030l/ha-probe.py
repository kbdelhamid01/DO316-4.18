from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

# from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    wait_for_vm_status,
    delete_all_vms_step,
)
from labs.ui.step import Step

import openshift as oc

from do0030l.prefunctions import prestart, prestart_virt, prefinish


from do0030l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class HaProbe(GuidedExercise):
    __LAB__ = "ha-probe"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        wait_for_bootsource_step("rhel10-mariadb")
        wait_for_bootsource_step("rhel10-helloworld")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create 2 hello-world VMs
        with Step("Create the web servers VMs"):
            www1 = create_vm_object_from_datasource(
                vmname="www1",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            www2 = create_vm_object_from_datasource(
                vmname="www2",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            www1.model.spec.template.metadata.labels = {
                "app": "hello-world",
            }
            www2.model.spec.template.metadata.labels = {
                "app": "hello-world",
            }
            oc.apply(www1)
            oc.apply(www2)

        # Create a service that dispatches the client requests
        # between the two web servers
        with Step("Create the www service"):
            with oc.project(self.__LAB__):
                oc.create(
                    [
                        {
                            "kind": "Service",
                            "apiVersion": "v1",
                            "metadata": {
                                "name": "www",
                            },
                            "spec": {
                                "selector": {
                                    "app": "hello-world",
                                },
                                "ports": [
                                    {
                                        "port": 80,
                                        "targetPort": 80,
                                    }
                                ],
                                "type": "ClusterIP",
                            },
                        }
                    ]
                )

        with Step("Expose the www service"):
            with oc.project(self.__LAB__):
                oc.create(
                    [
                        {
                            "kind": "Route",
                            "apiVersion": "route.openshift.io/v1",
                            "metadata": {
                                "name": "www",
                            },
                            "spec": {
                                "to": {
                                    "kind": "Service",
                                    "name": "www",
                                },
                                "port": {
                                    "targetPort": 80,
                                },
                                "tls": {
                                    "termination": "edge",
                                    "insecureEdgeTerminationPolicy": "Redirect",
                                },
                            },
                        }
                    ]
                )

        # Create a MariaDB VM
        with Step("Create the MariaDB VM"):
            mariadb = create_vm_object_from_datasource(
                vmname="mariadb-server",
                namespace=self.__LAB__,
                datasource="rhel10-mariadb",
            )
            # mariadb.model.spec.runStrategy = "Halted"
            oc.apply(mariadb)

        with Step("Wait for the VMs to be ready"):
            wait_for_vm_status("www1", self.__LAB__, "Running")
            wait_for_vm_status("www2", self.__LAB__, "Running")
            wait_for_vm_status("mariadb-server", self.__LAB__, "Running")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_all_vms_step()
        delete_project_step(self.__LAB__)
        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)
