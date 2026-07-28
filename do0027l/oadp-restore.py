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
    generate_cloudinit,
    delete_all_vms_step,
    delete_vm_step,
)
from labs.ui.step import Step
from datetime import datetime, UTC

import openshift as oc
import subprocess
import logging

from do0027l.prefunctions import prestart, prestart_virt, prefinish
from do0027l.common.backup_steps import (
    is_oadp_deployed,
    deploy_oadp_step,
    run_backup_step,
    clean_oadp_step,
    create_temporary_bsl,
    clean_temporary_bsl,
)

from labs.common.utils import wait_until
from do0027l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)


class OadpRestore(GuidedExercise):
    __LAB__ = "oadp-restore"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        if not is_oadp_deployed():
            deploy_oadp_step()
        wait_for_bootsource_step("rhel10-mariadb")

        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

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
            mariadb.model.metadata.labels = {
                "app": "mariadb-server",
            }
            mariadb.apply()
            wait_for_vm_status("mariadb-server", "production-vms", "Running")
            # wait for cloudinit to finish
            wait_until(
                lambda: self._run_vm_command(
                    "mariadb-server", "production-vms", "ls -1 /etc/motd"
                )
                == "/etc/motd",
                sleep_seconds=2,
                max_wait=120,
            )
            # remove cloudinit disk
            with oc.project("production-vms"):
                mariadb = oc.selector("vm/mariadb-server").object()
                for idx, volume in enumerate(mariadb.model.spec.template.spec.volumes):
                    if volume.cloudInitNoCloud:
                        mariadb.model.spec.template.spec.volumes.pop(idx)
                mariadb.apply()
        clean_temporary_bsl("oadp-restore")
        create_temporary_bsl("oadp-restore")

        # backup the vm
        run_backup_step("production-vms", {"app": "mariadb-server"}, "oadp-restore")
        # delete the vm
        delete_vm_step("mariadb-server", "production-vms")
        delete_project_step("production-vms")
        # Remove backup refs from OpenShift
        with oc.project("openshift-adp"):
            oc.selector("bsl/oadp-restore").delete()
            oc.selector("backup/backup-production-vms").delete()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_all_vms_step()
        delete_project_step("production-vms")
        delete_project_step(self.__LAB__)
        clean_oadp_step()
        clean_temporary_bsl("oadp-restore")
        # Delete the workdir
        delete_workdir_step_simplified(self.__LAB__)

    def _run_vm_command(self, vmname: str, namespace: str, command: str):
        with oc.project(namespace):
            virtctl_cmd = f"virtctl ssh {vmname} -- {command}"
            try:
                result = subprocess.run(
                    virtctl_cmd, shell=True, capture_output=True, text=True
                )
            except subprocess.CalledProcessError as e:
                logging.error(f"Error running command {virtctl_cmd}: {e.stderr}")
                return False
            return result.stdout
