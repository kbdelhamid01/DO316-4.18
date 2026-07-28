# Assisted by Cursor AI


from labs.activities import GuidedExercise

from do0025l.common.utils import (
    delete_workdir_step_simplified,
)

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)
from rht_labs_ocpvirt.operator import wait_for_bootsource_step, set_quickstart_menu
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    generate_cloudinit,
    wait_for_vm_status,
)
from labs.ui.step import Step

from do0025l.prefunctions import prestart, prestart_virt, prefinish
from do0025l.common.rbac import add_role_to_user_step, delete_clusterrole_step

import openshift as oc
from datetime import datetime, UTC


class AuthRbac(GuidedExercise):
    __LAB__ = "auth-rbac"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        set_quickstart_menu(user_name="developer", enabled=False)

        wait_for_bootsource_step("rhel10-helloworld")
        wait_for_bootsource_step("rhel10-mariadb")

        self.cleanup()

        create_project_step("production-vms")

        with Step("Create the mariadb-server VM"):
            mariadb = create_vm_object_from_datasource(
                vmname="mariadb-server",
                namespace="production-vms",
                datasource="rhel10-mariadb",
            )
            motd = (
                f"\nVM {mariadb.model.metadata.name} "
                "created at "
                f"{datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')} "
                "from rhel10-mariadb datasource\n"
            )
            userdata = generate_cloudinit(
                "student",
                "redhat",
                extra_data={"write_files": [{"path": "/etc/motd", "content": motd}]},
            )
            mariadb.model.spec.template.spec.volumes[
                1
            ].cloudInitNoCloud.userData = userdata
            mariadb.apply()
            wait_for_vm_status("mariadb-server", "production-vms", "Running")

        # Add view role to developer use
        add_role_to_user_step("developer", "view", "production-vms")

        create_project_step(self.__LAB__)
        # Create the datavolume-cloner cluster role
        with Step("Create the datavolume-cloner cluster role"):
            oc.create(
                [
                    {
                        "apiVersion": "rbac.authorization.k8s.io/v1",
                        "kind": "ClusterRole",
                        "metadata": {"name": "datavolume-cloner"},
                        "rules": [
                            {
                                "apiGroups": ["cdi.kubevirt.io"],
                                "resources": ["datavolumes/source"],
                                "verbs": ["create"],
                            }
                        ],
                    }
                ]
            )

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        self.cleanup()

    def cleanup(self):
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)
        if _project_exists("production-vms"):
            delete_project_step("production-vms")

        delete_clusterrole_step("datavolume-cloner")
