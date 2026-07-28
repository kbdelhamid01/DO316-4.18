from labs.ui import Step
import openshift as oc
from labs.common.utils import wait_until

from do0008l.common.ocp.ocp_funcs import install_operator_step


def is_kubevirt_deployed():
    with oc.project("openshift-cnv"):
        deployment = None
        try:
            deployment = oc.selector("deployment").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if deployment:
            return True
    return False


def install_kubevirt():
    install_operator_step(
        name="kubevirt-hyperconverged",
        channel="stable",
        # source="gls-catalog-cs", <- Change to this catalog when available in classroom
        source="redhat-operators",
        version="v4.16.1",
        namespace="openshift-cnv",
        cleanup_function=lambda: None,
    )


def kubevirt_create_hyperconverged():
    with Step("Creating HyperConverged", fatal=True) as step:
        with oc.project("openshift-cnv"):
            if not oc.selector("hyperconvergeds").objects():
                # Create HyperConverged
                oc.create(
                    [
                        {
                            "apiVersion": "hco.kubevirt.io/v1beta1",
                            "kind": "HyperConverged",
                            "metadata": {
                                "name": "kubevirt-hyperconverged",
                                "namespace": "openshift-cnv",
                            },
                            "spec": {},
                        }
                    ]
                )
                is_ready = wait_until(
                    lambda: oc.selector("kubevirt/kubevirt-kubevirt-hyperconverged")
                    .object()
                    .model.status.phase
                    == "Deployed",
                    sleep_seconds=1,
                    max_wait=60 * 10,
                )
                if not is_ready:
                    step.add_error("HyperConverged not ready after 6 minutes")


def deploy_kubevirt_step():
    install_kubevirt()
    kubevirt_create_hyperconverged()


def deploy_vm_step(project):
    with Step("Deploying VM", fatal=True) as step:
        with oc.project(project):
            # Create VM
            image_url = "http://utility.lab.example.com:8080/openshift4/images/rhel9-helloworld.qcow2"
            oc.create(
                {
                    "apiVersion": "kubevirt.io/v1",
                    "kind": "VirtualMachine",
                    "metadata": {
                        "labels": {
                            "kubevirt.io/dynamic-credentials-support": "true",
                            "vm.kubevirt.io/template": "rhel9-server-small",
                            "vm.kubevirt.io/template.namespace": "openshift",
                            "vm.kubevirt.io/template.revision": "1",
                            "vm.kubevirt.io/template.version": "v0.29.1",
                        },
                        "name": "rhel9-vm",
                        "namespace": "workloads-nfs",
                    },
                    "spec": {
                        "dataVolumeTemplates": [
                            {
                                "apiVersion": "cdi.kubevirt.io/v1beta1",
                                "kind": "DataVolume",
                                "metadata": {"name": "rhel9-vm"},
                                "spec": {
                                    "source": {"http": {"url": image_url}},
                                    "storage": {
                                        "resources": {"requests": {"storage": "30Gi"}}
                                    },
                                },
                            }
                        ],
                        "runStrategy": "RerunOnFailure",
                        "template": {
                            "metadata": {
                                "annotations": {
                                    "vm.kubevirt.io/flavor": "small",
                                    "vm.kubevirt.io/os": "rhel9",
                                    "vm.kubevirt.io/workload": "server",
                                },
                                "labels": {
                                    "kubevirt.io/domain": "rhel9-vm",
                                    "kubevirt.io/size": "small",
                                },
                            },
                            "spec": {
                                "architecture": "amd64",
                                "domain": {
                                    "cpu": {"cores": 1, "sockets": 1, "threads": 1},
                                    "devices": {
                                        "disks": [
                                            {
                                                "disk": {"bus": "virtio"},
                                                "name": "rootdisk",
                                            },
                                            {
                                                "disk": {"bus": "virtio"},
                                                "name": "cloudinitdisk",
                                            },
                                        ],
                                        "interfaces": [
                                            {"name": "default", "masquerade": {}}
                                        ],
                                        "rng": {},
                                    },
                                    "machine": {"type": "pc-q35-rhel9.4.0"},
                                    "memory": {"guest": "2Gi"},
                                    "resources": {},
                                },
                                "networks": [{"name": "default", "pod": {}}],
                                "terminationGracePeriodSeconds": 180,
                                "volumes": [
                                    {
                                        "dataVolume": {"name": "rhel9-vm"},
                                        "name": "rootdisk",
                                    },
                                    {
                                        "cloudInitNoCloud": {
                                            "userData": "#cloud-config\n"
                                            "ssh_authorized_keys:\n"
                                            "  - ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQDGtUW"
                                            "3ismHyuCW4CDdTVOOOq6aySdtYenXFWWx7HJa4VTepkG00a"
                                            "aLId9ocra10hc+MB0GTJMCyabDv3i8NKdi6GDH/aOLVsp/E"
                                            "wy8DEzZMBlJDCt4v2i4/wU4liw6KgEFkZs+5hnqU8d4Qzld"
                                            "yGJ5onr+AGvFOKG68CS0BBl40Z1twf1HhCyx8k6nzD2ovlk"
                                            "xWRFZKPAFrtPCBVvQDkOfVFZF+lwzaSztgAjbFZ4A9jqQyU"
                                            "Yx4kOJ5DtRef36ucdUdVQale0+8lICl7/gb142SPpYfhxe8"
                                            "8/BJScLPRjvVNeu1TxRmoHtVazqnAoRxQYAn2MoI6AG+w6Q"
                                            "uZf8f7aL LabGradingKey\n"
                                            "user: developer\n"
                                            "password: developer\n"
                                            "chpasswd:\n  expire: false"
                                        },
                                        "name": "cloudinitdisk",
                                    },
                                ],
                            },
                        },
                    },
                }
            )

            is_ready = wait_until(
                lambda: oc.selector("vm/rhel9-vm").object().model.status.ready is True,
                sleep_seconds=1,
                max_wait=60 * 10,
            )
            if not is_ready:
                step.add_error("VM not ready after 6 minutes")


def expose_vm_step(project):
    with Step("Exposing VM", fatal=True):
        with oc.project(project):
            # Create VM service
            oc.create(
                {
                    "apiVersion": "v1",
                    "kind": "Service",
                    "metadata": {
                        "name": "rhel9-vm",
                    },
                    "spec": {
                        "ports": [
                            {
                                "port": 22,
                                "protocol": "TCP",
                                "targetPort": 22,
                            }
                        ],
                        "selector": {
                            "kubevirt.io/domain": "rhel9-vm",
                        },
                        "type": "LoadBalancer",
                    },
                }
            )


def is_vm_deployed(project):
    with oc.project(project):
        vm = None
        try:
            vm = oc.selector("vm/rhel9-vm").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if vm:
            return True
    return False
