from labs.common.network import hosts_reachable_step
from rht_labs_ocpcli.health import wait_cluster_step

from rht_labs_ocpvirt.operator import (
    update_bootsources_step,
    wait_for_bootsources_step,
    add_bootsource_step,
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

    add_bootsource_step(
        "rhel9-helloworld",
        "registry.ocp4.example.com:8443/redhattraining/vm-helloworld:el9_3.1",
        "rhel.9",
        "u1.small",
    )
    # Add the rhel9-mariadb bootsource
    add_bootsource_step(
        "rhel9-mariadb",
        "registry.ocp4.example.com:8443/redhattraining/vm-mariadb:server.el9_3.1",
        "rhel.9",
        "u1.small",
    )
    add_bootsource_step(
        "rhel10-helloworld",
        "registry.ocp4.example.com:8443/redhattraining/vm-helloworld:el10_0.1",
        "rhel.10",
        "u1.small",
    )
    add_bootsource_step(
        "rhel10-mariadb",
        "registry.ocp4.example.com:8443/redhattraining/vm-mariadb:server.el10_0.1",
        "rhel.10",
        "u1.small",
    )
