"""
Common lab steps
"""

import logging
import shutil
from pathlib import Path
from labs.ui import Step
import openshift as oc
from do0008l.common.ocp.ocp_funcs import (
    install_operator_step,
    remove_operator_step,
    run_pod_command,
)
from labs.common.utils import wait_until
from ocpcli.projects import delete_project_step
import re
import random
import time


def delete_materials_step(
    materials_path: Path,
    lab_name: str,
    label="Removing lab files from workspace",
    fatal=True,
):
    """
    UI Step to remove the content of the lab materials from the student lab path.

    :param materials_path: Path of the materials folder
    :param lab_name: name of the lab
    :param label: Optional label to override the default
    :param fatal: stop if the step fails
    """

    _DIR_TYPES = ["labs", "solutions"]

    with Step(message=label, fatal=fatal) as step:
        # The step should not fail if the directory does not exist
        if materials_path.is_dir():
            for dir_type in _DIR_TYPES:
                src_path = materials_path / dir_type / lab_name
                if not src_path.is_dir():
                    logging.warning(
                        f"Lab '{lab_name}' does not have a" f" '{dir_type}' directory"
                    )
                    continue
                if src_path.exists():
                    shutil.rmtree(src_path)

        return step


def is_odf_deployed():
    with oc.project("openshift-storage"):
        storageCluster = None
        try:
            storageCluster = oc.selector("storageCluster").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if storageCluster:
            return True
    return False


def clean_odf():
    """
    Best effort ODF uninstall
    Does not remove any PVC/OBC that use ODF
    Does not remove any CRDs (can be dangerous, and honestly, not worth it anyway in lab environment)
    """
    # Remove registry object storage
    registry = oc.selector(
        "configs.imageregistry.operator.openshift.io/cluster"
    ).object()
    if "s3" in registry.model.spec.storage:
        registry_configure_nfs()
        clean_registry_storage()
    # Remove monitoring storage
    clean_monitoring_storage()
    # Check for any PV/OB/Snapshots still using ODF
    check_odf_storage()
    # Remove Ceph cluster
    remove_storage_cluster()
    disable_console_plugin("odf-console")
    remove_operator_step("odf-operator", lambda: None, namespace="openshift-storage")
    # Remove LSO and all local odf data
    remove_local_storage()
    remove_operator_step(
        "local-storage-operator", lambda: None, namespace="openshift-local-storage"
    )
    with Step("Removing operator namespaces", fatal=True):
        oc.delete_project("openshift-storage", ignore_not_found=True)
        oc.delete_project("openshift-local-storage", ignore_not_found=True)
    remove_nodes_label("cluster.ocs.openshift.io/openshift-storage")


def check_odf_storage():
    with Step("Checking if ODF volumes are in use", fatal=True) as step:
        delete_ok = True
        pvs = oc.selector("pv").objects()
        for pv in pvs:
            if (
                pv.model.spec.storageClassName.startswith("ocs-")
                and "db-noobaa" not in pv.model.spec.claimRef.name
            ):
                step.add_message(f"pv {pv.name()} is using ODF storage class")
                delete_ok = False
        obs = oc.selector("ob").objects()
        for ob in obs:
            step.add_message(f"object storage {ob.name()} is using ODF storage class")
            delete_ok = False
        # Remove all snapshots
        oc.selector(
            "vs",
            all_namespaces=True,
        ).delete()
        oc.selector(
            "vsc",
            all_namespaces=True,
        ).delete()

        if not delete_ok:
            step.add_error("ODF volumes detected. ODF cannot be uninstalled.")
            step.fail()


def remove_local_storage():
    with Step("Removing Local Storage", fatal=True):
        with oc.project("openshift-local-storage"):
            oc.selector("localvolumes").delete()
            oc.selector("localvolumesets").delete()
            oc.selector("localvolumediscoveries").delete()

        # Wipe PVs + rook directory
        # oc debug no/worker02 -- chroot /host /bin/bash -c \
        # "rm -Rf /var/lib/rook/mon*;wipefs -af /dev/vdb /dev/vdc /dev/vdd"
        pvs = oc.selector(
            "pv",
            labels={"storage.openshift.com/owner-namespace": "openshift-local-storage"},
        ).objects()
        host_devices = {}
        for node in oc.selector(
            "nodes", labels={"node-role.kubernetes.io/worker": ""}
        ).objects():
            host_devices[node.name()] = []
        for pv in pvs:
            deviceId = pv.model.metadata.annotations["storage.openshift.com/device-id"]
            host = pv.model.metadata.labels["kubernetes.io/hostname"]
            host_devices[host].append(f"/dev/disk/by-id/{deviceId}")
            logging.debug(
                f"local device {deviceId} flagged for deletion on node {host} [{pv.name()}]"
            )
            pv.delete()
            logging.debug(f"PV {pv.name()} deleted")

        oc.selector(
            "sc",
            labels={
                "local.storage.openshift.io/owner-namespace": "openshift-local-storage"
            },
        ).delete()

        for node, disks in host_devices.items():
            if oc.selector("projects.project.openshift.io/debug").objects():
                cmd = [
                    f"no/{node}",
                    "--to-namespace=debug",
                    "--",
                    "chroot",
                    "/host",
                    "/bin/bash",
                    "-c",
                ]
            else:
                cmd = [
                    f"no/{node}",
                    "--",
                    "chroot",
                    "/host",
                    "/bin/bash",
                    "-c",
                ]
            bashcmd = (
                "rm -Rf /var/lib/rook; rm -Rf /mnt/local-storage; modprobe -r nbd;"
            )
            # TODO: disk detection logic is unreliable, better to wipe all disks everytime instead.
            if disks:
                bashcmd += f"wipefs -af {' '.join(disks)};"

            cmd.append(bashcmd)

            logging.debug(f"Running cmd on node {node}:")
            logging.debug(cmd)
            oc.invoke("debug", cmd)


def remove_storage_cluster():
    with Step("Removing ODF cluster", fatal=True):
        # Remove StorageSystem (Ceph)
        with oc.project("openshift-storage"):
            storageCluster = oc.selector("storageCluster").object()
            # set uninstall annotations
            storageCluster.annotate(
                {
                    "uninstall.ocs.openshift.io/mode": "forced",
                    "uninstall.ocs.openshift.io/cleanup-policy": "delete",
                },
                overwrite=True,
            )
            oc.selector("storageSystem").delete()
            logging.debug("storageSystem removed")
            # Remove stray resources that might block namespace removal
            oc.selector("cm").delete()
            oc.selector("csiaddonsnodes.csiaddons.openshift.io").delete()


def deploy_odf_step():
    odf_install_operators()
    enable_console_plugin("odf-console")
    odf_label_nodes()
    odf_create_local_storage()
    odf_create_storage_cluster()
    enable_ns_monitoring("openshift-storage")


def odf_install_operators():
    install_operator_step(
        name="local-storage-operator",
        channel="stable",
        source="gls-catalog-cs",
        version="v4.16.0-202410242205",
        namespace="openshift-local-storage",
        cleanup_function=lambda: None,
    )
    install_operator_step(
        name="odf-operator",
        channel="stable-4.16",
        source="gls-catalog-cs",
        version="v4.16.1-rhodf",
        namespace="openshift-storage",
        cleanup_function=lambda: None,
    )


def enable_console_plugin(plugin):
    console = oc.selector("consoles.operator.openshift.io/cluster").object()
    if plugin not in console.model.spec.plugins:
        console.model.spec.plugins.append(plugin)
        console.replace()


def disable_console_plugin(plugin):
    console = oc.selector("consoles.operator.openshift.io/cluster").object()
    if plugin in console.model.spec.plugins:
        console.model.spec.plugins.remove(plugin)
        console.replace()


def dns_tolerate_infra():
    with Step("Making dns-default ds tolerate infra taint", fatal=True):
        dns = oc.selector("dns.operator/default").object()
        dns.model.spec.nodePlacement = {"tolerations": [{"operator": "Exists"}]}
        dns.apply()


def remove_dns_tolerate_infra():
    with Step("Removing dns-default infra toleration", fatal=True):
        dns = oc.selector("dns.operator/default").object()
        dns.model.spec.nodePlacement = {"tolerations": []}
        dns.apply()


def make_masters_schedulable():
    with Step("Configuring master nodes to be schedulable", fatal=True):
        scheduler = oc.selector("schedulers.config.openshift.io/cluster").object()
        scheduler.model.spec = {"mastersSchedulable": True}
        scheduler.replace()


def remove_masters_schedulable():
    with Step("Removing master nodes to be schedulable", fatal=True):
        scheduler = oc.selector("schedulers.config.openshift.io/cluster").object()
        scheduler.model.spec = {"mastersSchedulable": False}
        scheduler.replace()


def odf_label_infra_nodes():
    with Step("Labeling worker nodes as infra nodes", fatal=True):
        for node in oc.selector(
            "nodes", labels={"node-role.kubernetes.io/worker": ""}
        ).objects():
            node.label({"node-role.kubernetes.io/infra": ""})


def odf_remove_label_infra_nodes():
    remove_nodes_label("node-role.kubernetes.io/infra")


def odf_label_nodes():
    with Step("Labeling storage nodes", fatal=True):
        for node in oc.selector(
            "nodes", labels={"node-role.kubernetes.io/worker": ""}
        ).objects():
            node.label({"cluster.ocs.openshift.io/openshift-storage": ""})


def taint_infra_nodes():
    with Step("Tainting infrastructure nodes", fatal=True):
        oc.invoke(
            "adm",
            [
                "taint",
                "nodes",
                "-l",
                "node-role.kubernetes.io/infra",
                "node-role.kubernetes.io/infra=reserved:NoSchedule",
                "node-role.kubernetes.io/infra=reserved:NoExecute",
                "--overwrite=true",
            ],
        )


def remove_taint_infra_nodes():
    with Step("Removing taint from infrastructure nodes", fatal=True):
        oc.invoke(
            "adm",
            [
                "taint",
                "nodes",
                "-l",
                "node-role.kubernetes.io/infra",
                "node-role.kubernetes.io/infra:NoSchedule-",
                "node-role.kubernetes.io/infra:NoExecute-",
                "--overwrite=true",
            ],
        )


def create_debug_project():
    with Step("Creating debug project", fatal=True):
        if not oc.selector("projects.project.openshift.io/debug").objects():
            oc.create(
                [
                    {
                        "apiVersion": "project.openshift.io/v1",
                        "kind": "Project",
                        "metadata": {
                            "name": "debug",
                            "annotations": {
                                "scheduler.alpha.kubernetes.io/defaultTolerations": '[{"operator": "Exists"}]',
                            },
                        },
                    }
                ]
            )


def delete_debug_project():
    if oc.selector("projects.project.openshift.io/debug").objects():
        delete_project_step("debug")


def odf_create_local_storage():
    with Step("Configuring Local Storage", fatal=True):
        with oc.project("openshift-local-storage"):
            if not oc.selector("localvolumediscovery").objects():
                # Create LocalVolumeDiscovery
                oc.create(
                    [
                        {
                            "apiVersion": "local.storage.openshift.io/v1alpha1",
                            "kind": "LocalVolumeDiscovery",
                            "metadata": {
                                "name": "auto-discover-devices",
                            },
                            "spec": {
                                "nodeSelector": {
                                    "nodeSelectorTerms": [
                                        {
                                            "matchExpressions": [
                                                {
                                                    "key": "node-role.kubernetes.io/worker",
                                                    "operator": "Exists",
                                                }
                                            ]
                                        }
                                    ]
                                }
                            },
                        }
                    ]
                )
            if not oc.selector("localvolumeset").objects():
                # Create LocalVolumeSet
                oc.create(
                    [
                        {
                            "apiVersion": "local.storage.openshift.io/v1alpha1",
                            "kind": "LocalVolumeSet",
                            "metadata": {
                                "name": "localvolume",
                            },
                            "spec": {
                                "deviceInclusionSpec": {
                                    "deviceTypes": ["disk"],
                                    "minSize": "50Gi",
                                },
                                "maxDeviceCount": 1,
                                "nodeSelector": {
                                    "nodeSelectorTerms": [
                                        {
                                            "matchExpressions": [
                                                {
                                                    "key": "node-role.kubernetes.io/worker",
                                                    "operator": "Exists",
                                                }
                                            ]
                                        }
                                    ]
                                },
                                "storageClassName": "localvolume",
                                "volumeMode": "Block",
                            },
                        }
                    ]
                )
                # Wait until disks are provisioned
                wait_until(
                    lambda: oc.selector("localvolumeset/localvolume")
                    .object()
                    .model.status.totalProvisionedDeviceCount
                    == 3,
                    sleep_seconds=1,
                    max_wait=120,
                )
            # Wait until PV are created
            wait_until(
                lambda: len(
                    oc.selector(
                        "pv",
                        labels={"storage.openshift.com/owner-kind": "LocalVolumeSet"},
                    ).objects()
                )
                >= 3,
                sleep_seconds=1,
                max_wait=120,
            )


def odf_create_storage_cluster():
    with Step("Configuring OpenShift Data Foundation", fatal=True) as step:
        with oc.project("openshift-storage"):
            if not oc.selector("storagecluster").objects():
                # Create StorageCluster
                oc.create(
                    [
                        {
                            "apiVersion": "ocs.openshift.io/v1",
                            "kind": "StorageCluster",
                            "metadata": {
                                "annotations": {
                                    "cluster.ocs.openshift.io/local-devices": "true",
                                    "uninstall.ocs.openshift.io/cleanup-policy": "delete",
                                    "uninstall.ocs.openshift.io/mode": "graceful",
                                },
                                "name": "ocs-storagecluster",
                            },
                            "spec": {
                                "flexibleScaling": True,
                                "monDataDirHostPath": "/var/lib/rook",
                                # "nfs": {"enable": True},
                                "resourceProfile": "lean",
                                "storageDeviceSets": [
                                    {
                                        "count": 3,
                                        "dataPVCTemplate": {
                                            "spec": {
                                                "accessModes": ["ReadWriteOnce"],
                                                "resources": {
                                                    "requests": {"storage": "1"}
                                                },
                                                "storageClassName": "localvolume",
                                                "volumeMode": "Block",
                                            },
                                        },
                                        "name": "localvolume",
                                        "replica": 1,
                                    }
                                ],
                            },
                        }
                    ]
                )
                is_ready = wait_until(
                    lambda: oc.selector("storagecluster/ocs-storagecluster")
                    .object()
                    .model.status.phase
                    == "Ready",
                    sleep_seconds=1,
                    max_wait=60 * 10,
                )
                if not is_ready:
                    step.add_error("Storage Cluster not ready after 6 minutes")


def odf_corrupt_pg():
    """
    This function corrupt one Ceph PG to trigger a HEALTH_ERR status
    """
    with Step("Configuring ODF for this exercise", fatal=True):
        # Auto repair is disabled by default on 4.16 but I'm pretty sure that was not always the case
        # Just to be sure, we disable it here, so the inconsistent PG needs manual fixing by the student.
        logging.debug("Disabling osd auto repair:")
        out, run_status = run_pod_command(
            "openshift-storage",
            {"app": "rook-ceph-operator"},
            [
                "ceph",
                "-c",
                "/var/lib/rook/openshift-storage/openshift-storage.config",
                "tell",
                "osd.*",
                "injectargs",
                "--osd_scrub_auto_repair=false",
            ],
            raise_exception=False,
        )
        logging.debug(out)
        logging.debug("Killing osd 0")
        out, run_status = run_pod_command(
            "openshift-storage",
            {"ceph-osd-id": "0"},
            [
                "bash",
                "-c",
                "killall ceph-osd; sleep 2; ceph-objectstore-tool --data-path \
                    /var/lib/ceph/osd/ceph-0 prometheus-user remove; kill 1",
            ],
            raise_exception=False,
        )
        logging.debug(out)
        logging.debug("Restarting osd 0")
        with oc.project("openshift-storage"):
            oc.selector("pod", {"ceph-osd-id": "0"}).delete()
        wait_for_deployment("rook-ceph-osd-0", "openshift-storage")
        logging.debug("Starting osd deepscrub")
        out, run_status = run_pod_command(
            "openshift-storage",
            {"app": "rook-ceph-operator"},
            [
                "ceph",
                "-c",
                "/var/lib/rook/openshift-storage/openshift-storage.config",
                "osd",
                "deep-scrub",
                "all",
            ],
        )
        logging.debug(out)
        # wait for deep-scrub to complete
        wait_until(
            lambda: oc.selector("cephcluster", all_namespaces=True)
            .object()
            .model.status.ceph.health
            == "HEALTH_ERR",
            sleep_seconds=10,
            max_wait=60 * 5,
        )


def odf_fix_pg():
    """
    This function repair the PG corrupted with odf_corrupt_pg()
    """
    with Step("Fixing cluster health issue", fatal=True) as step:
        cephcluster = oc.selector("cephcluster", all_namespaces=True).object()
        logging.debug(f"Ceph cluster status is {cephcluster.model.status.ceph.health}")
        if cephcluster.model.status.ceph.health == "HEALTH_OK":
            return
        out, run_status = run_pod_command(
            "openshift-storage",
            {"app": "rook-ceph-operator"},
            [
                "ceph",
                "-c",
                "/var/lib/rook/openshift-storage/openshift-storage.config",
                "health",
                "detail",
            ],
        )
        logging.debug(out)
        corrupt_pg = None
        re_match = re.findall(
            r"^\s+pg (.*) is active\+clean\+inconsistent", out, re.MULTILINE
        )
        if re_match:
            corrupt_pg = re_match[0]
            logging.debug(f"PG {corrupt_pg} is inconsistent")
        if not corrupt_pg:
            logging.debug("no corrupt PG ?")
            step.add_error("Not able to fix the cluster")
            return False
        out, run_status = run_pod_command(
            "openshift-storage",
            {"app": "rook-ceph-operator"},
            [
                "ceph",
                "-c",
                "/var/lib/rook/openshift-storage/openshift-storage.config",
                "pg",
                "repair",
                corrupt_pg,
            ],
        )
        wait_until(
            lambda: oc.selector("cephcluster", all_namespaces=True)
            .object()
            .model.status.ceph.health
            == "HEALTH_OK",
            sleep_seconds=10,
            max_wait=60 * 5,
        )


def odf_destroy_disk():
    """
    This function wipes and removes disks from a node to simulate a disk failure.
    Rebooting the node takes the empty disks back.
    """
    with Step("Configuring ODF for this exercise", fatal=True):

        nodes = oc.selector(
            "nodes", labels={"cluster.ocs.openshift.io/openshift-storage": ""}
        ).objects()
        # We pick a random node to delete the OSD to make this exercise a bit more interesting.
        node = random.choice(nodes).name()
        logging.debug(f"Selected node {node} for disks deletion")

        cmd = [
            f"no/{node}",
            "--",
            "chroot",
            "/host",
            "/bin/bash",
            "-c",
        ]
        # The LSO will create PV from any available disks as soon as the old one is removed
        # To avoid that, and to simulate the disk replacement, we remove all disks.
        # Then we ask the student to power off/on the node to replace the disk, which will take back all removed disks.
        # The LSO will then detect the "new" disks, and create the PV.
        bashcmd = (
            "wipefs -af /dev/sdb /dev/sdc /dev/sdd;" "rm /dev/sdb /dev/sdc /dev/sdd;"
        )
        cmd.append(bashcmd)

        logging.debug(f"Running cmd on node {node}:")
        logging.debug(cmd)
        oc.invoke("debug", cmd)

        with oc.project("openshift-storage"):
            osds = oc.selector(
                "deploy", labels={"failure-domain": node, "app": "rook-ceph-osd"}
            ).objects()
            for osd in osds:
                logging.debug(f"Restarting OSD {osd.name()}...")
                result = osd.execute(
                    cmd_to_exec=["/bin/killall", "/bin/bash"], auto_raise=False
                )
                logging.debug(result)


def odf_destroy_node():
    """
    This function remove a node from OCP and prepare it to simulate a node failure/reinstallation.
    Node certificates are deleted.
    ODF drives are wiped.
    Node is then shut down and removed from the OCP cluster.
    Node is still configured in ODF and need to be cleaned up by the student!
    """
    with Step("Configuring nodes for this exercise", fatal=True) as step:

        nodes = oc.selector(
            "nodes", labels={"cluster.ocs.openshift.io/openshift-storage": ""}
        ).objects()
        if len(nodes) <= 2:
            # Abort if there are only 2 nodes in the cluster
            step.add_error("OCP node is missing. Fix the cluster or recreate the lab.")
            step.fail()

        # We pick a random node
        node = random.choice(nodes).name()
        logging.debug(f"Selected node {node} for deletion")

        # Drain the node
        oc.invoke(
            "adm",
            ["drain", node, "--force", "--ignore-daemonsets", "--delete-emptydir-data"],
        )

        cmd = [
            f"no/{node}",
            "--",
            "chroot",
            "/host",
            "/bin/bash",
            "-c",
        ]
        # Wipe ODF drives, remove node certificates, and shutdown the node.
        bashcmd = (
            "wipefs -af /dev/sdb /dev/sdc /dev/sdd;"
            "rm /dev/sdb /dev/sdc /dev/sdd;"
            "rm -R /var/lib/kubelet/pki/ /var/lib/kubelet/kubeconfig;"
            "shutdown;"
        )
        cmd.append(bashcmd)

        logging.debug(f"Running cmd on node {node}:")
        logging.debug(cmd)
        oc.invoke("debug", cmd)

        # Wait until node is NotReady (has the node.kubernetes.io/unreachable taint)
        def node_unreachable():
            node_o = oc.selector(f"node/{node}").object()
            for taint in node_o.model.spec.taints:
                if taint.key == "node.kubernetes.io/unreachable":
                    return True
            return False

        wait_until(node_unreachable, sleep_seconds=1, max_wait=120)

        # Delete the node
        oc.selector(f"node/{node}").delete()


def odf_status(expected_status="HEALTH_OK"):
    """
    Check that Ceph is in the expected_status state

    Args:
        expected_status (str): Expected status for Ceph. Default to HEALTH_OK.

    Step fails if the Ceph cluster is not in the expected state.
    """
    with Step("Checking Ceph cluster status", fatal=True) as step:
        with oc.project("openshift-storage"):
            ceph = oc.selector("cephcluster").object()
            if ceph.model.status.ceph.health != expected_status:
                step.add_error(
                    f"Ceph cluster status is {ceph.model.status.ceph.health} (expecting {expected_status})."
                )
                step.fail()


def odf_wait_status(expected_status="HEALTH_OK"):
    """Wait until Ceph is in the expected status.

    Args:
        expected_status (str, optional): Expected status. Defaults to "HEALTH_OK".
    """

    def cluster_status():
        with oc.project("openshift-storage"):
            ceph = oc.selector("cephcluster").object()
            if ceph.model.status.ceph.health == expected_status:
                return True
        return False

    with Step("Waiting for Ceph cluster to stabilize", fatal=True) as step:
        is_ok = wait_until(cluster_status, sleep_seconds=10, max_wait=60 * 5)
        if not is_ok:
            step.add_error("Storage Cluster not in the expected state after 5 minutes.")
            step.fail()


def odf_enable_toolbox(enable=True):
    """
    Enable/Disable the Rook-Ceph Toolbox.

    Args:
        enable (bool, optional): Enable the toolbox if True, disable with False. Defaults to True.
    """
    with Step("Configuring Ceph Toolbox", fatal=True):
        with oc.project("openshift-storage"):
            sc = oc.selector("storagecluster").object()
            sc.model.spec.enableCephTools = enable
            sc.apply()


def odf_fill_cluster(ratio=80, filler_namespace="troubleshoot-osdfull"):
    """
    Fill the storage cluster up to the desired ratio usage.
    A ratio of 75 triggers a CephClusterNearFull warning.
    A ratio of 80 triggers a CephClusterCriticallyFull alert.
    A ratio of 85 triggers a CephClusterFull alert and set the cluster in read-only mode.

    Args:
        ratio (int, optional): Desired usage ratio. Defaults to 80.
        filler_namespace (str, optional): Namespace for the filler resources. Defaults to "troubleshoot-osdfull".
    """
    with Step("Configuring cluster for this exercise", fatal=True) as step:
        with oc.project("openshift-storage"):
            time.sleep(
                5
            )  # wait 5 seconds to ensure the cephcluster resource is up-to-date
            ceph = oc.selector("cephcluster").object()
            cTotal = ceph.model.status.ceph.capacity.bytesTotal
            cUsed = ceph.model.status.ceph.capacity.bytesUsed
            targetUsage = cTotal * (ratio / 100.0)
            fillerGB = (targetUsage - cUsed) / 3 / 1024 / 1024 / 1024
            if fillerGB <= 0:
                step.add_error(
                    "Not enough space available to continue."
                    "Free some space on the Ceph cluster and try again."
                )
            clrUsage = cTotal * 0.74
        with oc.project(filler_namespace):
            pvcTemplate = {
                "apiVersion": "v1",
                "kind": "PersistentVolumeClaim",
                "metadata": {
                    "name": "filler-1",
                },
                "spec": {
                    "accessModes": [
                        "ReadWriteOnce",
                    ],
                    "resources": {"requests": {"storage": "100Gi"}},
                    "storageClassName": "ocs-storagecluster-ceph-rbd",
                },
            }
            jobTemplate = {
                "apiVersion": "batch/v1",
                "kind": "Job",
                "metadata": {"name": "filler-1"},
                "spec": {
                    "template": {
                        "metadata": {"labels": {"osd-filler": "true"}},
                        "spec": {
                            "containers": [
                                {
                                    "name": "filler",
                                    "image": "image-registry.openshift-image-registry.svc:5000/openshift/tools",
                                    "args": [
                                        "/bin/sh",
                                        "-c",
                                        "rm -Rf /volume/*;"
                                        "dd if=/dev/zero of=/volume/critical_data bs=1M count=60k status=progress;",
                                    ],
                                    "resources": {},
                                    "volumeMounts": [
                                        {"name": "workload", "mountPath": "/volume"}
                                    ],
                                }
                            ],
                            "volumes": [
                                {
                                    "name": "workload",
                                    "persistentVolumeClaim": {
                                        "claimName": "workload-1"
                                    },
                                }
                            ],
                            "restartPolicy": "Never",
                            "terminationGracePeriodSeconds": 0,
                            "affinity": {
                                "podAntiAffinity": {
                                    "requiredDuringSchedulingIgnoredDuringExecution": [
                                        {
                                            "labelSelector": {
                                                "matchExpressions": [
                                                    {
                                                        "key": "osd-filler",
                                                        "operator": "Exists",
                                                    }
                                                ]
                                            },
                                            "topologyKey": "kubernetes.io/hostname",
                                        }
                                    ]
                                }
                            },
                        },
                    }
                },
            }
            permGB = 0
            permRBDGB = 0
            permCephfsGB = 0
            if cUsed < clrUsage:
                # current usage lower than 74%
                permGB = (clrUsage - cUsed) / 3 / 1024 / 1024 / 1024
            tempSizeGB = round(fillerGB - permGB) + 2
            if permGB:
                # use 2 filler jobs: RBD + CephFS for faster throughput
                # CephFS / RBD ratio is 80/20
                permRBDGB = round(permGB * 0.2)
                permCephfsGB = round(permGB - permRBDGB)
            logging.debug(
                f"Filling storage cluster up to {ratio}% using RBD + CephFS (+{fillerGB}GB)"
            )
            logging.debug(f"Target total usage: {targetUsage}")
            logging.debug(f"CephFS file: {permCephfsGB} GB")
            logging.debug(f"RBD file: {permRBDGB} GB")
            logging.debug(f"temp file: {tempSizeGB} GB")
            if permCephfsGB:
                cephFSPvc = pvcTemplate
                cephFSPvc["spec"]["storageClassName"] = "ocs-storagecluster-cephfs"
                cephFSPvc["metadata"]["name"] = "workload-1"
                oc.create(cephFSPvc)
                cephFSJob = jobTemplate
                cephFSJob["spec"]["template"]["spec"]["containers"][0]["args"] = [
                    "/bin/sh",
                    "-c",
                    "rm -Rf /volume/*;"
                    f"dd if=/dev/zero of=/volume/critical_data bs=1M count={permCephfsGB}k status=progress conv=fsync;"
                    "sync;",
                ]
                cephFSJob["spec"]["template"]["spec"]["volumes"][0][
                    "persistentVolumeClaim"
                ]["claimName"] = "workload-1"
                cephFSJob["metadata"]["name"] = "workload-1"
                oc.create(cephFSJob)
            RBDPvc = pvcTemplate
            RBDPvc["spec"]["storageClassName"] = "ocs-storagecluster-ceph-rbd"
            RBDPvc["metadata"]["name"] = "workload-2"
            oc.create(RBDPvc)
            RBDJob = jobTemplate
            RBDJob["spec"]["template"]["spec"]["containers"][0]["args"] = [
                "/bin/sh",
                "-c",
                "rm -Rf /volume/*;"
                f"dd if=/dev/zero of=/volume/critical_data bs=1M count={permRBDGB}k status=progress conv=fsync;"
                f"dd if=/dev/zero of=/volume/temp_data bs=1M count={tempSizeGB}k status=progress conv=fsync;"
                "sync;"
                "rm -f /volume/temp_data;"
                "sync;",
            ]
            RBDJob["spec"]["template"]["spec"]["volumes"][0]["persistentVolumeClaim"][
                "claimName"
            ] = "workload-2"
            RBDJob["metadata"]["name"] = "workload-2"
            oc.create(RBDJob)

        # Wait until OSDs are full and Ceph is in HEALTH_ERR state
        def cluster_full():
            with oc.project("openshift-storage"):
                ceph = oc.selector("cephcluster").object()
                cTotal = ceph.model.status.ceph.capacity.bytesTotal
                cUsed = ceph.model.status.ceph.capacity.bytesUsed
                logging.debug(f"Cluster usage: {cUsed / cTotal * 100}%")
                if ceph.model.status.ceph.health == "HEALTH_ERR":
                    return True
            return False

        wait_until(cluster_full, sleep_seconds=30, max_wait=60 * 15)


def odf_set_full_ratio(ratio=0.85):
    """Set the cluster full-ratio

    Args:
        ratio (float, optional): New full-ratio value. Defaults to 0.85.
    """
    with Step(f"Setting full-ratio to {ratio}", fatal=True):
        out, run_status = run_pod_command(
            "openshift-storage",
            {"app": "rook-ceph-operator"},
            [
                "ceph",
                "-c",
                "/var/lib/rook/openshift-storage/openshift-storage.config",
                "osd",
                "set-full-ratio",
                f"{ratio}",
            ],
        )
        logging.debug(out)


def registry_configure_nfs():
    with Step("Configuring OpenShift internal registry with NFS", fatal=True):
        with oc.project("openshift-image-registry"):
            registry = oc.selector(
                "configs.imageregistry.operator.openshift.io/cluster"
            ).object()
            registry.model.spec.storage = {
                "pvc": {"claim": "registry-claim"},
                "managementState": "Unmanaged",
                "s3": None,
            }
            registry.replace()


def clean_monitoring_storage():
    with Step("Removing OpenShift Monitoring persistent storage", fatal=True):
        with oc.project("openshift-monitoring"):
            if oc.selector("cm/cluster-monitoring-config").objects():
                cm = oc.selector("cm/cluster-monitoring-config").object()
                cm.model.data["config.yaml"] = (
                    "prometheusK8s:\n  retention: 24h\n  retentionSize: 10GB\n"
                )
                cm.apply()
            oc.selector(
                "pvc", labels={"app.kubernetes.io/managed-by": "prometheus-operator"}
            ).delete()


def remove_nodes_label(label):
    with Step(f"Removing {label} label from nodes", fatal=True):
        oc.invoke("label", ["nodes", "-l", label, f"{label}-"])


def clean_registry_storage():
    with Step("Removing internal registry object storage", fatal=True):
        with oc.project("openshift-image-registry"):
            oc.selector("obc").delete()
            oc.selector("secret/image-registry-private-configuration-user").delete()


def is_metallb_deployed():
    with oc.project("metallb-system"):
        deployment = None
        try:
            deployment = oc.selector("deployment").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if deployment:
            return True
    return False


def deploy_metallb_step():
    metallb_install_operator()
    metallb_create_metallb()
    metallb_create_ipaddresspool()
    metallb_create_l2advertisement()


def metallb_install_operator():
    install_operator_step(
        name="metallb-operator",
        channel="stable",
        source="gls-catalog-cs",
        version="v4.16.0-202408081442",
        namespace="openshift-operators-redhat",
        cleanup_function=lambda: None,
    )


def metallb_create_metallb():
    with Step("Configuring MetalLB", fatal=True):
        with oc.project("openshift-operators-redhat"):
            if not oc.selector("metallb").objects():
                # Create MetalLb
                oc.create(
                    [
                        {
                            "apiVersion": "metallb.io/v1beta1",
                            "kind": "MetalLB",
                            "metadata": {
                                "name": "metallb",
                            },
                        }
                    ]
                )


def metallb_create_ipaddresspool():
    with Step("Creating IPAddressPool", fatal=True):
        with oc.project("openshift-operators-redhat"):
            if not oc.selector("ipaddresspool").objects():
                # Create IPAdressPool
                oc.create(
                    [
                        {
                            "apiVersion": "metallb.io/v1beta1",
                            "kind": "IPAddressPool",
                            "metadata": {
                                "labels": {
                                    "zone": "gls",
                                },
                                "name": "gls-metallb-ipaddresspool",
                            },
                            "spec": {
                                "addresses": ["192.168.50.22-192.168.50.40"],
                                "autoAssign": True,
                                "avoidBuggyIPs": False,
                            },
                        }
                    ]
                )


def metallb_create_l2advertisement():
    with Step("Creating L2Advertisement", fatal=True):
        with oc.project("openshift-operators-redhat"):
            if not oc.selector("L2Advertisement").objects():
                # Create L2Advertisement
                oc.create(
                    [
                        {
                            "apiVersion": "metallb.io/v1beta1",
                            "kind": "L2Advertisement",
                            "metadata": {
                                "name": "gls-metallb-l2advertisement",
                            },
                            "spec": {
                                "ipAddressPools": ["gls-metallb-ipaddresspool"],
                            },
                        }
                    ]
                )


def metallb_remove_metallb():
    with Step("Removing MetalLB", fatal=True):
        with oc.project("openshift-operators-redhat"):
            metallb = None
            try:
                metallb = oc.selector("metallb/metallb").object()
            except oc.model.OpenShiftPythonException:
                pass
            if metallb:
                oc.selector("metallb/metallb").delete()


def metallb_remove_ipaddresspool():
    with Step("Removing IPAddressPool", fatal=True):
        with oc.project("openshift-operators-redhat"):
            ipaddresspool = None
            try:
                ipaddresspool = oc.selector(
                    "ipaddresspool/gls-metallb-ipaddresspool"
                ).object()
            except oc.model.OpenShiftPythonException:
                pass
            if ipaddresspool:
                oc.selector("ipaddresspool/gls-metallb-ipaddresspool").delete()


def metallb_remove_l2advertisement():
    with Step("Removing L2Advertisement", fatal=True):
        with oc.project("openshift-operators-redhat"):
            l2advertisement = None
            try:
                l2advertisement = oc.selector(
                    "l2advertisement/gls-metallb-l2advertisement"
                ).object()
            except oc.model.OpenShiftPythonException:
                pass
            if l2advertisement:
                oc.selector("l2advertisement/gls-metallb-l2advertisement").delete()


def remove_nfs_feature():
    with Step("Removing NFS feature from storage cluster", fatal=True):
        with oc.project("openshift-storage"):
            storage_cluster = None
            try:
                storage_cluster = oc.selector(
                    "storageclusters/ocs-storagecluster"
                ).object()
            except oc.model.OpenShiftPythonException:
                pass
            if storage_cluster:
                storage_cluster.model.spec.nfs = {"enable": False}
                storage_cluster.apply()


def clean_metallb():
    metallb_remove_metallb()
    metallb_remove_ipaddresspool()
    metallb_remove_l2advertisement()
    remove_operator_step(
        "metallb-operator", lambda: None, namespace="openshift-operators-redhat"
    )


def wait_for_deployment(deploy: str, namespace: str, kind: str = "deploy"):
    def is_ready():
        with oc.project(namespace):
            deployment = oc.selector(f"{kind}/{deploy}").object()
            if "readyReplicas" not in deployment.model.status:
                return False
            return deployment.model.status.readyReplicas > 0

    return wait_until(is_ready, sleep_seconds=2, max_wait=120)


def enable_ns_monitoring(namespace: str):
    with Step(f"Enabling monitoring on {namespace} namespace"):
        oc.selector(f"ns/{namespace}").label(
            {"openshift.io/cluster-monitoring": "true"}
        )
