from labs.common.network import hosts_reachable_step
from rht_labs_ocpcli.health import wait_cluster_step

from rht_labs_ocpvirt.operator import (
    update_bootsources_step,
    wait_for_bootsources_step,
)


# This is a pre-start function that is ALWAYS called before the exercise starts
def prestart():
    wait_cluster_step()

    _targets = ["utility"]
    hosts_reachable_step(_targets)


# This is a pre-finish function that is ALWAYS called before the exercise finishes
def prefinish():
    wait_cluster_step()

    _targets = ["utility"]
    hosts_reachable_step(_targets)


# This is a pre-start function for virtualization tasks
def prestart_virt():
    update_bootsources_step()
    wait_for_bootsources_step()
