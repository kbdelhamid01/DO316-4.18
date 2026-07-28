# Assisted by Cursor AI


from labs.activities import GuidedExercise

from do0023l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)
from do0023l.common.service import (
    create_service_object_from_template,
    delete_service_step,
    service_exists,
)
from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpcli.services import expose_service_step
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import create_vm_object_from_datasource

# from rht_labs_ocpvirt.service import delete_service_step, service_exists
from labs.ui.step import Step

from do0023l.prefunctions import prestart, prestart_virt, prefinish

import openshift as oc


class NetworkPolicy(GuidedExercise):
    __LAB__ = "network-policy"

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
        if _project_exists("another-ns"):
            delete_project_step("another-ns")

        # Create the projects
        create_project_step(self.__LAB__)
        create_project_step("another-ns")

        # Create the mariadb-server VM with labels
        with Step("Create the httpd-server VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="httpd-server",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )
            # Add the app label to the VM template for service selection
            if "labels" not in vm_obj.model.spec.template.metadata:
                vm_obj.model.spec.template.metadata.labels = {}
            vm_obj.model.spec.template.metadata.labels["app"] = "httpd-server"
            oc.apply(vm_obj)

        with Step("Create the client VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="client",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )
            oc.apply(vm_obj)

        # Create the httpd service
        with Step("Create httpd service"):
            service = create_service_object_from_template(
                name="httpd",
                namespace=self.__LAB__,
                selector={"app": "httpd-server"},
                port=80,
                target_port=80,
                protocol="TCP",
                service_type="ClusterIP",
            )
            oc.apply(service)

        # Expose the service to create a route
        expose_service_step(
            name="httpd",
            project=self.__LAB__,
            message="Exposing httpd service to create external route",
        )

        # Create
        with Step("Create the client-another-ns VM"):
            vm_obj = create_vm_object_from_datasource(
                vmname="client-another-ns",
                namespace="another-ns",
                datasource="rhel10-helloworld",
                user="developer",
                password="developer",
            )
            oc.apply(vm_obj)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Delete the route if it exists
        with oc.project(self.__LAB__):
            route = oc.selector("route/httpd")
            if route.objects():
                with Step("Delete httpd route"):
                    route.delete()

        # Clean up services if they exist
        if service_exists("httpd", self.__LAB__):
            delete_service_step("httpd", self.__LAB__)

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("another-ns"):
            delete_project_step("another-ns")
