from labs.activities import Lab
from labs.ui import GradingStep
import subprocess

from rht_labs_ocpcli.projects import create_project_step, delete_project_step
from rht_labs_ocpcli.auth import as_user
from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    get_vm_status,
    get_vm_resources,
)
from rht_labs_ocpvirt.errors import VmNotFoundError

from do0022l.prefunctions import prestart, prestart_virt, prefinish
import openshift as oc
import logging


class AccessingReview(Lab):
    __LAB__ = "accessing-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
        wait_for_bootsource_step("rhel10-mariadb")

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_project_step(self.__LAB__)

    def grade(self):
        self.grade_vm_exists_step()
        self.grade_vm_boot_source_step()
        self.grade_vm_resources_step()
        self.grade_vm_ssh_step()
        # self.grade_vm_cloud_init_step()
        self.grade_vm_service_step()

    def grade_vm_exists_step(self):
        with GradingStep(
            "Verify that the 'mariadb-perf' VM exists and is running"
        ) as step:
            try:
                vm_status = get_vm_status("mariadb-perf", self.__LAB__)
                if vm_status != "Running":
                    step.add_error("The 'mariadb-perf' VM is not running")
            except VmNotFoundError:
                step.add_error("The 'mariadb-perf' VM does not exist")

    def grade_vm_boot_source_step(self):
        with GradingStep(
            "Verify that the 'mariadb-perf' VM uses the 'rhel10-mariadb' boot source"
        ) as step:
            with oc.project(self.__LAB__):
                vm = oc.selector("vm/mariadb-perf")
                if not vm.objects():
                    step.add_error("The 'mariadb-perf' VM does not exist")
                else:
                    if (
                        vm.object()
                        .model.spec.dataVolumeTemplates[0]
                        .spec.sourceRef.name
                        != "rhel10-mariadb"
                    ):
                        logging.error(
                            "vm dataVolumeTemplates:"
                            f" {vm.object().model.spec.dataVolumeTemplates}"
                        )
                        step.add_error(
                            "The 'mariadb-perf' VM does not use"
                            " the 'rhel10-mariadb' boot source"
                        )

    def grade_vm_resources_step(self):
        with GradingStep(
            "Verify that the 'mariadb-perf' VM has more than 2GB of memory"
            " and 10GB of storage"
        ) as step:
            try:
                vm_resources = get_vm_resources("mariadb-perf", self.__LAB__)
                if vm_resources["memory"] < 3 * 1024**3:
                    logging.error(f"vm memory: {vm_resources['memory']}")
                    step.add_error("The 'mariadb-perf' VM does not have enough memory")
                if vm_resources["storage"] != 10 * 1024**3:
                    logging.error(f"vm storage: {vm_resources['storage']}")
                    step.add_error(
                        "The 'mariadb-perf' VM does not have exactly 10GB of storage"
                    )
            except VmNotFoundError:
                step.add_error("The 'mariadb-perf' VM does not exist")

    def grade_vm_ssh_step(self):
        with GradingStep(
            "Verify that the 'mariadb-perf' VM can be accessed via SSH"
        ) as step:
            res = subprocess.run(
                ["virtctl", "ssh", "rhel@mariadb-perf", "-c", "exit"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if res.returncode != 0:
                logging.error(res.stderr)
                step.add_error("The 'mariadb-perf' VM cannot be accessed via SSH")

    # Removing this function as we already check the cloud-init service in the next step
    # def grade_vm_cloud_init_step(self):
    #     with GradingStep(
    #         "Verify that the 'mariadb-perf' VM has a valid cloud-init configuration"
    #     ) as step:
    #         try:
    #             vm_cloud_init = get_vm_cloud_init("mariadb-perf", self.__LAB__)
    #             if "runcmd" not in vm_cloud_init or not len(vm_cloud_init["runcmd"]):
    #                 step.add_error("cloud-init runcmd directive not configured")
    #             elif any(
    #                 cmd not in vm_cloud_init["runcmd"][0]
    #                 for cmd in ["systemctl", "enable", "--now", "perftest"]
    #             ):
    #                 logging.error(f"cloud init runcmd: {vm_cloud_init['runcmd']}")
    #                 step.add_error(
    #                     "The `perftest` service is not enabled"
    #                     " and started on boot with cloud-init"
    #                 )
    #         except VmNotFoundError:
    #             step.add_error("The 'mariadb-perf' VM does not exist")

    def grade_vm_service_step(self):
        with GradingStep(
            "Verify that the 'perftest' service is started at boot"
        ) as step:
            res = subprocess.run(
                [
                    "virtctl",
                    "ssh",
                    "rhel@mariadb-perf",
                    "-c",
                    "systemctl is-enabled perftest",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if res.returncode != 0:
                logging.error(res.stderr)
                step.add_error("The 'perftest' service is not enabled at boot")

        with GradingStep("Verify that the 'perftest' service is running") as step:
            res = subprocess.run(
                [
                    "virtctl",
                    "ssh",
                    "rhel@mariadb-perf",
                    "-c",
                    "systemctl is-active perftest",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if res.returncode != 0:
                logging.error(res.stderr)
                step.add_error("The 'perftest' service is not running")

        with GradingStep(
            "Verify that the 'perftest' service was not"
            " out of memory in the last minute"
        ) as step:
            res = subprocess.run(
                [
                    "virtctl",
                    "ssh",
                    "rhel@mariadb-perf",
                    "-c",
                    "journalctl -g OOM -b -u perftest -n1 --since '1 minute ago'",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if res.returncode == 0:
                logging.error(res.stdout)
                step.add_error(
                    "The 'perftest' service was out of memory less than 1 minute ago"
                )
