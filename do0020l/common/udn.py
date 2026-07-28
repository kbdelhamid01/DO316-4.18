import openshift as oc
import logging
import ipaddress
from labs.ui import Step


def create_udn(name: str, subnet: str):
    """Create a UDN in the current project.

    Args:
        name (str): The name of the UDN.
        subnet (str): The subnet of the UDN in CIDR format.
    """
    # verify subnet is a valid cidr
    try:
        _ = ipaddress.ip_network(subnet)
    except ValueError:
        raise ValueError(f"Subnet {subnet} is not a valid CIDR")

    udn = {
        "apiVersion": "k8s.ovn.org/v1",
        "kind": "UserDefinedNetwork",
        "metadata": {
            "name": name,
        },
        "spec": {
            "topology": "Layer2",
            "layer2": {
                "ipam": {"lifecycle": "Persistent"},
                "role": "Primary",
                "subnets": [subnet],
            },
        },
    }
    oc.create([udn])


def create_udn_namespace(namespace: str, owner: str | None = None):
    """Create a namespace with UDN capabilities.

    Args:
        namespace (str): Namespace name.
        owner (str, optional): Owner of the namespace.
                               If None, the current user is used.
    """
    ns = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": namespace,
            "labels": {
                "k8s.ovn.org/primary-user-defined-network": "",
            },
        },
    }
    oc.create([ns])
    if owner:
        try:
            oc.invoke(
                "policy",
                ["add-role-to-user", "admin", owner, "-n", namespace],
            )
        except Exception as ex:
            logging.error(f"Error adding role to user: {ex}")


def create_udn_namespace_step(namespace: str, owner: str | None = None):
    """Step to create a UDN namespace.

    Args:
        namespace (str): Namespace name.
        owner (str, optional): Owner of the namespace.
                               If None, the current user is used.
    """
    with Step(f"Creating {namespace} UDN namespace", fatal=False):
        create_udn_namespace(namespace, owner)


def delete_udn_step(namespace: str, name: str):
    """Delete a UDN.

    Args:
        namespace (str): The namespace of the UDN.
        name (str): The name of the UDN.
    """
    with Step(f"Deleting UDN {name}", fatal=True):
        with oc.project(namespace):
            udn = oc.selector(f"userdefinednetwork/{name}")
            if udn.objects():
                udn.delete()
            else:
                logging.info(f"UDN {name} not found in namespace {namespace}")


def delete_cudn_step(name: str):
    """Delete a Cluster User Defined Network (CUDN).

    Args:
        name (str): The name of the CUDN.
    """
    with Step(f"Deleting CUDN {name}", fatal=True):
        cudn = oc.selector(f"clusteruserdefinednetwork/{name}")
        if cudn.objects():
            cudn.delete()
        else:
            logging.info(f"CUDN {name} not found")


def create_udn_step(
    namespace: str, name: str = "primary-udn", subnet: str = "10.0.0.0/24"
):
    """Create a User Defined Network (UDN).

    Args:
        namespace (str): The namespace of the UDN.
        name (str): The name of the UDN. Defaults to "primary-udn".
        subnet (str, optional): The subnet of the UDN in CIDR format.
                                Defaults to "10.0.0.0/24".

    """
    with Step(
        f"Creating UDN {name} in namespace {namespace} with subnet {subnet}", fatal=True
    ):
        try:
            with oc.project(namespace):
                create_udn(name, subnet)
        except Exception as e:
            logging.error(f"Error creating UDN {name}: {e}")
            raise e
