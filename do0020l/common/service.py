"""Service management functions for DO0020L labs."""
# Assisted by Cursor

from pathlib import Path
from typing import Dict, Optional
import logging

import openshift as oc
from openshift import OpenShiftPythonException
from labs.ui import Step


def create_service_object_from_template(
    name: str,
    namespace: str = "default",
    selector: Optional[Dict[str, str]] = None,
    port: int = 80,
    target_port: Optional[int] = None,
    protocol: str = "TCP",
    service_type: str = "ClusterIP",
) -> oc.APIObject:
    """
    Create a Kubernetes Service APIObject from template.

    Args:
        name: Name of the service
        namespace: Namespace where the service will be created
        selector: Dictionary of labels to select pods/VMs (defaults to {"app": name})
        port: Service port (defaults to 80)
        target_port: Target port on the pod/VM (defaults to port if not specified)
        protocol: Protocol - TCP or UDP (defaults to TCP)
        service_type: Type of service (defaults to ClusterIP)

    Returns:
        oc.APIObject: Service object that can be applied with oc.apply()

    Raises:
        FileNotFoundError: If the service template file is not found
        Exception: If there's an error creating the service object

    Example:
        service = create_service_object_from_template(
            name="mariadb",
            namespace="network-policy",
            selector={"app": "mariadb-server"},
            port=3306
        )
        oc.apply(service)
    """
    try:
        # Load the service template from the resources directory
        service_manifest = Path(__file__).parent / "resources" / "service_template.yaml"

        if not service_manifest.exists():
            raise FileNotFoundError(f"Service template not found at {service_manifest}")

        with open(service_manifest) as f:
            service_obj = oc.APIObject(string_to_model=f.read())

        # Set default values
        if selector is None:
            selector = {"app": name}
        if target_port is None:
            target_port = port

        # Update the service object with provided values
        service_obj.model.metadata.name = name
        service_obj.model.metadata.namespace = namespace
        service_obj.model.spec.type = service_type
        service_obj.model.spec.selector = selector

        # Update port configuration
        port_config = service_obj.model.spec.ports[0]
        port_config.name = f"port-{port}"
        port_config.protocol = protocol
        port_config.port = port
        port_config.targetPort = target_port

        logging.debug(f"Created service object '{name}' in namespace '{namespace}'")
        return service_obj

    except FileNotFoundError as e:
        logging.error(f"Template file error: {e}")
        raise
    except Exception as e:
        logging.error(f"Error creating service object '{name}': {e}")
        raise Exception(f"Failed to create service object '{name}': {str(e)}")


def create_service_step(
    name: str,
    namespace: str = "default",
    selector: Optional[Dict[str, str]] = None,
    port: int = 80,
    target_port: Optional[int] = None,
    protocol: str = "TCP",
    service_type: str = "ClusterIP",
) -> None:
    """
    Create a Kubernetes Service with a Step wrapper for lab activities.

    Args:
        name: Name of the service
        namespace: Namespace where the service will be created
        selector: Dictionary of labels to select pods/VMs
        port: Service port
        target_port: Target port on the pod/VM (defaults to port if not specified)
        protocol: Protocol (TCP or UDP)
        service_type: Type of service (ClusterIP, NodePort, LoadBalancer)

    Raises:
        Exception: If there's an error creating or applying the service

    Example:
        create_service_step(
            name="mariadb",
            namespace="my-project",
            selector={"app": "mariadb-server"},
            port=3306
        )
    """
    with Step(f"Create service '{name}' in namespace '{namespace}'") as step:
        try:
            service = create_service_object_from_template(
                name=name,
                namespace=namespace,
                selector=selector,
                port=port,
                target_port=target_port,
                protocol=protocol,
                service_type=service_type,
            )
            oc.apply(service)
            logging.info(
                f"Successfully created service '{name}' in namespace '{namespace}'"
            )

        except OpenShiftPythonException as e:
            error_msg = f"Failed to apply service '{name}': {e.msg}"
            logging.error(error_msg)
            step.add_error(error_msg)
            raise
        except Exception as e:
            error_msg = f"Error creating service '{name}': {str(e)}"
            logging.error(error_msg)
            step.add_error(error_msg)
            raise


def delete_service(name: str, namespace: str = "default") -> None:
    """
    Delete a Kubernetes Service.

    Args:
        name: Name of the service to delete
        namespace: Namespace where the service exists

    Raises:
        Exception: If the service doesn't exist or cannot be deleted
    """
    try:
        with oc.project(namespace):
            service = oc.selector(f"service/{name}")
            if not service.objects():
                raise Exception(
                    f"Service '{name}' not found in namespace '{namespace}'"
                )

            service.delete()
            logging.info(
                f"Successfully deleted service '{name}' from namespace '{namespace}'"
            )

    except OpenShiftPythonException as e:
        error_msg = f"OpenShift error while deleting service '{name}': {e.msg}"
        logging.error(error_msg)
        raise Exception(error_msg)
    except Exception as e:
        logging.error(f"Error deleting service '{name}': {e}")
        raise


def delete_service_step(name: str, namespace: str = "default") -> None:
    """
    Delete a Kubernetes Service with a Step wrapper.

    Args:
        name: Name of the service to delete
        namespace: Namespace where the service exists

    Raises:
        Exception: If the service cannot be deleted
    """
    with Step(f"Delete service '{name}' from namespace '{namespace}'") as step:
        try:
            delete_service(name, namespace)

        except Exception as e:
            error_msg = f"Failed to delete service '{name}': {str(e)}"
            logging.error(error_msg)
            step.add_error(error_msg)
            # Don't re-raise here as it's often used in cleanup


def service_exists(name: str, namespace: str = "default") -> bool:
    """
    Check if a service exists.

    Args:
        name: Name of the service
        namespace: Namespace to check

    Returns:
        True if the service exists, False otherwise
    """
    try:
        with oc.project(namespace):
            service = oc.selector(f"service/{name}")
            exists = bool(service.objects())
            logging.debug(
                f"Service '{name}' exists in namespace '{namespace}': {exists}"
            )
            return exists

    except OpenShiftPythonException as e:
        logging.warning(f"Error checking if service '{name}' exists: {e.msg}")
        return False
    except Exception as e:
        logging.warning(f"Unexpected error checking service existence: {e}")
        return False
