# Assisted by Cursor AI

import json
import logging

import openshift as oc
from labs.common.utils import wait_until
from labs.ui.step import Step


def _is_nmstate_webhook_pod_ready():
    """Return True if at least one nmstate-webhook pod is ready."""
    try:
        with oc.project("openshift-nmstate"):
            try:
                pods = oc.selector(
                    "pods",
                    labels={"component": "kubernetes-nmstate-webhook"},
                ).objects()
            except TypeError:
                # Selector may not support labels; get all pods and filter
                def _has_webhook_label(pod):
                    labels = getattr(
                        getattr(pod.model, "metadata", None), "labels", None
                    )
                    if labels is None:
                        return False
                    component = (
                        labels.get("component")
                        if hasattr(labels, "get")
                        else getattr(labels, "component", None)
                    )
                    return component == "kubernetes-nmstate-webhook"

                pods = [
                    p for p in oc.selector("pods").objects() if _has_webhook_label(p)
                ]
            if not pods:
                return False
            for pod in pods:
                conditions = getattr(
                    getattr(pod.model, "status", None), "conditions", None
                )
                if not conditions:
                    continue
                for cond in conditions:
                    if (
                        getattr(cond, "type", None) == "Ready"
                        and getattr(cond, "status", None) == "True"
                    ):
                        return True
            return False
    except Exception as e:
        logging.debug("Error checking nmstate-webhook pod readiness: %s", e)
        return False


def _set_nmstate_webhook_failure_policy_to_ignore():
    """Set failurePolicy to Ignore for all webhooks in nmstate MWC."""
    try:
        mwc_list = oc.selector("mutatingwebhookconfiguration").objects()
        nmstate_mwc = None
        for mwc in mwc_list:
            if (
                "nmstate"
                in getattr(getattr(mwc.model, "metadata", None), "name", "").lower()
            ):
                nmstate_mwc = mwc
                break
        if not nmstate_mwc:
            raise RuntimeError("No MutatingWebhookConfiguration found for nmstate")
        mwc_name = getattr(getattr(nmstate_mwc.model, "metadata", None), "name", None)
        if not mwc_name:
            raise RuntimeError("MutatingWebhookConfiguration has no metadata.name")
        webhooks = getattr(nmstate_mwc.model, "webhooks", None)
        if not webhooks:
            return
        # Use JSON patch to replace only failurePolicy per webhook; merge patch
        # would overwrite required fields (sideEffects, clientConfig, etc.)
        patch = [
            {"op": "replace", "path": f"/webhooks/{i}/failurePolicy", "value": "Ignore"}
            for i in range(len(webhooks))
        ]
        oc.invoke(
            "patch",
            [
                "mutatingwebhookconfiguration",
                mwc_name,
                "--type=json",
                "-p",
                json.dumps(patch),
            ],
        )
    except Exception as e:
        raise RuntimeError(
            f"Failed to set nmstate webhook failurePolicy to Ignore: {e}"
        ) from e


def wait_for_nmstate_webhook_and_set_failure_policy():
    """
    Wait for the nmstate-webhook pod (label component=kubernetes-nmstate-webhook)
    to be ready (5 min timeout), then set failurePolicy to Ignore for all
    webhooks in the nmstate MutatingWebhookConfiguration.
    """
    with Step(
        "Waiting for nmstate-webhook pod and setting webhook failurePolicy to Ignore"
    ):
        wait_until(
            _is_nmstate_webhook_pod_ready,
            max_wait=300,  # 5 minutes
            sleep_seconds=5,
        )
        logging.info("nmstate-webhook pod is ready")
        _set_nmstate_webhook_failure_policy_to_ignore()
        logging.info("Set failurePolicy to Ignore for all nmstate MWC webhooks")


def check_and_setup_nmstate():
    """
    Check if the NNCP CRD exists in the cluster.

    If the CRD exists, return True and exit.
    If the CRD does not exist, create an NMState instance with default settings.

    Returns:
        bool: True if NNCP CRD exists, False if NMState was created
    """
    with Step("Checking for NNCP CRD to confirm NMState is deployed"):
        try:
            # Try to get the NodeNetworkConfiguration CRD
            # This will raise an exception if the CRD doesn't exist
            result = oc.get("crd", "nodenetworkconfigurationpolicies.nmstate.io")
            if result:
                # CRD exists
                return True
        except Exception:
            # CRD doesn't exist or error occurred, proceed to create NMState
            pass

        # CRD doesn't exist, create NMState instance
        try:
            # Define the NMState resource with default settings
            nmstate_resource = {
                "apiVersion": "nmstate.io/v1",
                "kind": "NMState",
                "metadata": {"name": "nmstate"},
                "spec": {},
            }

            # Apply the NMState resource
            oc.apply(nmstate_resource)

        except Exception as e:
            raise RuntimeError(f"Failed to create NMState instance: {e}")


def check_nncp_status(nncp_name: str):
    """
    Check the status of the NNCP.
    """
    nncp = oc.selector("nncp/" + nncp_name)
    if nncp.objects():
        return nncp.objects()[0].model.status.printableStatus
    return None


def delete_all_nncps():
    """
    Delete all NodeNetworkConfigurationPolicy resources found in the OpenShift cluster.

    This function will:
    1. Find all NNCP resources in the cluster
    2. Delete each one individually
    3. Handle any errors gracefully

    Returns:
        int: Number of NNCPs that were successfully deleted
    """
    with Step("Deleting all NodeNetworkConfigurationPolicy resources"):
        deleted_count = 0

        try:
            # Get all NNCP resources in the cluster
            nncp_selector = oc.selector("nncp")
            nncp_objects = nncp_selector.objects()

            if not nncp_objects:
                logging.info(
                    "No NodeNetworkConfigurationPolicy resources found in the cluster"
                )
                return deleted_count

            logging.info(
                f"Found {len(nncp_objects)} NodeNetworkConfigurationPolicy "
                f"resource(s) to delete"
            )

            # Delete each NNCP
            for nncp in nncp_objects:
                try:
                    nncp_name = nncp.model.metadata.name
                    logging.info(f"Deleting NNCP: {nncp_name}")
                    # Use the delete method on the individual object
                    nncp.delete()
                    deleted_count += 1
                    logging.info(f"Successfully deleted NNCP: {nncp_name}")
                except Exception as e:
                    logging.error(f"Failed to delete NNCP {nncp_name}: {e}")
                    continue

            logging.info(
                f"Successfully deleted {deleted_count} NodeNetworkConfigurationPolicy "
                f"resource(s)"
            )
            return deleted_count

        except Exception as e:
            logging.error(f"Error while retrieving or deleting NNCPs: {e}")
            return deleted_count


def check_bridge_and_ens4_configuration():
    """
    Check if an OVS bridge (not named br-ex) or a Linux bridge is configured on
    cluster nodes,
    and verify if the ens4 interface is up with DHCP enabled.

    This function will:
    1. Check all NodeNetworkState resources to examine current network configuration
    2. Look for OVS bridges (excluding br-ex) and Linux bridges
    3. Verify ens4 interface state and DHCP configuration

    Returns:
        dict: A dictionary containing:
            - ovs_bridges: List of OVS bridges found (excluding br-ex)
            - linux_bridges: List of Linux bridges found
            - ens4_up: Boolean indicating if ens4 is up
            - ens4_dhcp: Boolean indicating if ens4 has DHCP enabled
            - nodes_checked: List of node names that were checked
    """
    with Step("Checking bridge configuration and ens4 interface status"):
        result = {
            "ovs_bridges": [],
            "linux_bridges": [],
            "ens4_up": False,
            "ens4_dhcp": False,
            "nodes_checked": [],
        }

        try:
            # Get all NodeNetworkState resources
            nns_selector = oc.selector("nns")  # NodeNetworkState
            nns_objects = nns_selector.objects()

            if not nns_objects:
                logging.info("No NodeNetworkState resources found in the cluster")
                return result

            logging.info(
                f"Found {len(nns_objects)} NodeNetworkState resource(s) to check"
            )

            # Check each node's network state
            for nns in nns_objects:
                try:
                    node_name = nns.model.metadata.name
                    result["nodes_checked"].append(node_name)
                    logging.info(f"Checking node: {node_name}")

                    # Get the current state from the NodeNetworkState
                    current_state = nns.model.status.currentState

                    if current_state and "interfaces" in current_state:
                        interfaces = current_state["interfaces"]

                        # Check each interface
                        for interface in interfaces:
                            interface_name = interface.get("name", "")
                            interface_type = interface.get("type", "")
                            interface_state = interface.get("state", "")

                            # Check for OVS bridges (excluding br-ex)
                            if (
                                interface_type == "ovs-bridge"
                                and interface_name != "br-ex"
                                and interface_state == "up"
                            ):
                                if interface_name not in result["ovs_bridges"]:
                                    result["ovs_bridges"].append(interface_name)
                                    logging.info(
                                        f"Found OVS bridge: {interface_name} on "
                                        f"node {node_name}"
                                    )

                            # Check for Linux bridges
                            elif (
                                interface_type == "linux-bridge"
                                and interface_state == "up"
                            ):
                                if interface_name not in result["linux_bridges"]:
                                    result["linux_bridges"].append(interface_name)
                                    logging.info(
                                        f"Found Linux bridge: {interface_name} on "
                                        f"node {node_name}"
                                    )

                            # Check ens4 interface
                            elif interface_name == "ens4":
                                if interface_state == "up":
                                    result["ens4_up"] = True
                                    logging.info(
                                        f"ens4 interface is up on node {node_name}"
                                    )

                                # Check DHCP configuration
                                ipv4_config = interface.get("ipv4", {})
                                if (
                                    ipv4_config.get("dhcp")
                                    or ipv4_config.get("dhcp") == "true"
                                ):
                                    result["ens4_dhcp"] = True
                                    logging.info(
                                        f"ens4 has DHCP enabled on node {node_name}"
                                    )

                except Exception as e:
                    logging.error(f"Error checking node {node_name}: {e}")
                    continue

            # Summary
            logging.info("\nSummary:")
            logging.info(
                f"OVS bridges found (excluding br-ex): {result['ovs_bridges']}"
            )
            logging.info(f"Linux bridges found: {result['linux_bridges']}")
            logging.info(f"ens4 interface up: {result['ens4_up']}")
            logging.info(f"ens4 DHCP enabled: {result['ens4_dhcp']}")
            logging.info(f"Nodes checked: {result['nodes_checked']}")

            return result

        except Exception as e:
            logging.error(f"Error while checking network configuration: {e}")
            return result


def deploy_ovs_bridge():
    """
    Check for existing OVS bridges (excluding br-ex) and deploy a br0 OVS bridge
    if none are found.

    This function will:
    1. Use check_bridge_and_ens4_configuration() to assess current network state
    2. Create a br0 OVS bridge NNCP if no OVS bridges are found
    3. Wait for the configuration to be successfully applied

    The br0 bridge will be configured with:
    - ens4 as a port
    - IPv4 with DHCP enabled
    - OVN bridge mapping for "br0-network" localnet

    Returns:
        dict: A dictionary containing:
            - bridge_created: Boolean indicating if a new bridge was created
            - existing_bridges: List of existing OVS bridges found
            - deployment_status: String indicating the deployment result
    """
    with Step("Deploying OVS bridge if needed"):
        result = {
            "bridge_created": False,
            "existing_bridges": [],
            "deployment_status": "not_needed",
        }

        try:
            # Check current network configuration
            logging.info("Checking current network configuration...")
            config = check_bridge_and_ens4_configuration()
            result["existing_bridges"] = config["ovs_bridges"]

            # If OVS bridges already exist, no need to deploy
            if config["ovs_bridges"]:
                logging.info(f"OVS bridges already exist: {config['ovs_bridges']}")
                result["deployment_status"] = "existing_bridges_found"
                return result

            logging.info(
                "No OVS bridges found (excluding br-ex). Deploying br0 OVS bridge..."
            )

            # Define the br0 OVS bridge NNCP
            ovs_bridge_nncp = {
                "apiVersion": "nmstate.io/v1",
                "kind": "NodeNetworkConfigurationPolicy",
                "metadata": {"name": "br0-ovs-bridge-policy"},
                "spec": {
                    "desiredState": {
                        "interfaces": [
                            {
                                "bridge": {"options": {}, "port": [{"name": "ens4"}]},
                                "ipv4": {"dhcp": "true", "enabled": "true"},
                                "name": "br0",
                                "state": "up",
                                "type": "ovs-bridge",
                            }
                        ],
                        "ovn": {
                            "bridge-mappings": [
                                {
                                    "bridge": "br0",
                                    "localnet": "br0-network",
                                    "state": "present",
                                }
                            ]
                        },
                    }
                },
            }

            # Apply the NNCP
            logging.info(
                "Applying NodeNetworkConfigurationPolicy for br0 OVS bridge..."
            )
            oc.apply(ovs_bridge_nncp)
            result["bridge_created"] = True

            # Wait for the NNCP to be available
            logging.info("Waiting for br0 OVS bridge configuration to be applied...")
            try:
                wait_until(
                    lambda: check_nncp_status("br0-ovs-bridge-policy") == "Available",
                    max_wait=60,  # Increased timeout for network configuration
                    sleep_seconds=1,
                )
                result["deployment_status"] = "success"
                logging.info("br0 OVS bridge successfully configured on all nodes")

                # Verify the bridge was actually created
                logging.info("Verifying bridge deployment...")
                verification_config = check_bridge_and_ens4_configuration()
                if "br0" in verification_config["ovs_bridges"]:
                    logging.info("Bridge deployment verified: br0 OVS bridge is active")
                    pass
                else:
                    logging.info("Warning: Bridge may not be fully active yet")
                    pass

            except Exception as wait_error:
                result["deployment_status"] = "timeout"
                logging.info(f"Timeout waiting for bridge configuration: {wait_error}")
                logging.info("The NNCP was applied but may still be processing")

            return result

        except Exception as e:
            result["deployment_status"] = "error"
            logging.error(f"Error deploying OVS bridge: {e}")
            return result


def remove_ovs_bridge_policies():
    """
    Find NodeNetworkConfigurationPolicy resources that create OVS bridges and
    update them to remove the bridges by setting them to absent state. Also find
    and delete NNCPs that already have OVS bridges set to absent and ens4 set to
    up. After successful configuration,
    delete the NNCP resources.

    This function will:
    1. Find all NNCP resources that create OVS bridges (state: up)
    2. Find all NNCP resources that set OVS bridges to absent with ens4 up
    3. Delete NNCPs found in step 2 immediately
    4. Update each policy from step 1 to set the OVS bridge to absent
    5. Set bridge-mappings to absent
    6. Configure ens4 interface as ethernet with DHCP
    7. Wait for successful configuration
    8. Verify network state (bridges removed, ens4 up with DHCP)
    9. Delete NNCP resources if verification is successful

    Returns:
        dict: A dictionary containing:
            - policies_updated: List of NNCP names that were updated or deleted
            - policies_deleted: List of NNCP names that were deleted (if successful)
            - removal_status: String indicating the overall result
                - "success_with_cleanup": All successful including NNCP deletion
                - "success_verification_failed": Policies applied but verification
                  failed
                - "partial_success": Some policies may still be processing
                - "deleted_removal_policies_only": Only found and deleted bridge
                  removal policies
                - "no_policies_found": No OVS bridge policies found
                - "error": Error occurred during process
            - verification_result: Dict with final network state
    """
    with Step("Removing OVS bridge policies and restoring ens4"):
        result = {
            "policies_updated": [],
            "removal_status": "no_policies_found",
            "verification_result": {},
        }

        try:
            # Get all NNCP resources
            nncp_selector = oc.selector("nncp")
            nncp_objects = nncp_selector.objects()

            if not nncp_objects:
                logging.info("No NodeNetworkConfigurationPolicy resources found")
                return result

            ovs_bridge_policies = []
            policies_to_delete = []

            # Find NNCPs that create OVS bridges or set them to absent with ens4 up
            for nncp in nncp_objects:
                try:
                    nncp_name = nncp.model.metadata.name
                    spec = nncp.model.spec

                    if (
                        spec
                        and "desiredState" in spec
                        and "interfaces" in spec["desiredState"]
                    ):
                        interfaces = spec["desiredState"]["interfaces"]

                        has_ovs_bridge_up = False
                        has_ovs_bridge_absent = False
                        has_ens4_up = False
                        bridge_name = None

                        # Check interfaces in this NNCP
                        for interface in interfaces:
                            interface_name = interface.get("name", "")
                            interface_type = interface.get("type", "")
                            interface_state = interface.get("state", "")

                            # Check for OVS bridge in up state
                            if (
                                interface_type == "ovs-bridge"
                                and interface_state == "up"
                            ):
                                has_ovs_bridge_up = True
                                bridge_name = interface_name

                            # Check for OVS bridge in absent state
                            elif (
                                interface_type == "ovs-bridge"
                                and interface_state == "absent"
                            ):
                                has_ovs_bridge_absent = True
                                bridge_name = interface_name

                            # Check for ens4 in up state
                            elif interface_name == "ens4" and interface_state == "up":
                                has_ens4_up = True

                        # If NNCP creates an OVS bridge (up state), add to policies to
                        # update
                        if has_ovs_bridge_up:
                            ovs_bridge_policies.append(
                                {
                                    "name": nncp_name,
                                    "object": nncp,
                                    "bridge_name": bridge_name,
                                }
                            )
                            logging.info(
                                f"Found OVS bridge policy: {nncp_name} "
                                f"(bridge: {bridge_name})"
                            )

                        # If NNCP sets OVS bridge to absent and ens4 to up, mark for
                        # deletion
                        elif has_ovs_bridge_absent and has_ens4_up:
                            policies_to_delete.append(
                                {
                                    "name": nncp_name,
                                    "object": nncp,
                                    "bridge_name": bridge_name,
                                }
                            )
                            logging.info(
                                f"Found OVS bridge removal policy to delete: "
                                f"{nncp_name} (bridge: {bridge_name})"
                            )

                except Exception as e:
                    logging.error(f"Error analyzing NNCP {nncp_name}: {e}")
                    continue

            # First, delete any policies that set OVS bridges to absent with ens4 up
            if policies_to_delete:
                logging.info(
                    f"Deleting {len(policies_to_delete)} NNCP(s) that set OVS "
                    f"bridges to absent..."
                )
                for policy_info in policies_to_delete:
                    try:
                        policy_name = policy_info["name"]
                        bridge_name = policy_info["bridge_name"]
                        logging.info(
                            f"Deleting removal policy: {policy_name} "
                            f"(bridge: {bridge_name})"
                        )

                        # Use the delete method on the individual object to avoid
                        # selector error
                        policy_info["object"].delete()
                        result["policies_updated"].append(policy_name)
                        logging.info(f"Successfully deleted NNCP: {policy_name}")

                    except Exception as delete_error:
                        logging.error(
                            f"Error deleting NNCP {policy_name}: {delete_error}"
                        )
                        continue

            # If no bridge creation policies found, check if we only had
            # deletion policies
            if not ovs_bridge_policies:
                if policies_to_delete:
                    result["removal_status"] = "deleted_removal_policies_only"
                    logging.info("Only found and deleted OVS bridge removal policies")
                else:
                    logging.info(
                        "No NodeNetworkConfigurationPolicy resources creating OVS "
                        "bridges found"
                    )
                    result["removal_status"] = "no_policies_found"
                return result

            # Update each OVS bridge policy to remove the bridge
            for policy_info in ovs_bridge_policies:
                try:
                    policy_name = policy_info["name"]
                    bridge_name = policy_info["bridge_name"]

                    logging.info(
                        f"Updating policy {policy_name} to remove {bridge_name} "
                        f"bridge..."
                    )

                    # Create updated NNCP that removes the bridge
                    updated_nncp = {
                        "apiVersion": "nmstate.io/v1",
                        "kind": "NodeNetworkConfigurationPolicy",
                        "metadata": {"name": policy_name},
                        "spec": {
                            "desiredState": {
                                "interfaces": [
                                    {
                                        "name": bridge_name,
                                        "type": "ovs-bridge",
                                        "state": "absent",
                                    },
                                    {
                                        "name": "ens4",
                                        "type": "ethernet",
                                        "state": "up",
                                        "ipv4": {
                                            "dhcp": "true",
                                            "enabled": "true",
                                            "auto-dns": "true",
                                            "auto-gateway": "true",
                                            "auto-routes": "true",
                                        },
                                    },
                                ],
                                "ovn": {
                                    "bridge-mappings": [
                                        {
                                            "bridge": bridge_name,
                                            "localnet": f"{bridge_name}-network",
                                            "state": "absent",
                                        }
                                    ]
                                },
                            }
                        },
                    }

                    # Apply the updated policy
                    oc.apply(updated_nncp)
                    result["policies_updated"].append(policy_name)
                    logging.info(
                        f"Updated policy {policy_name} to remove {bridge_name} bridge"
                    )

                except Exception as e:
                    logging.error(f"Error updating policy {policy_name}: {e}")
                    continue

            if result["policies_updated"]:
                result["removal_status"] = "policies_updated"

                # Wait for all policies to be applied
                logging.info("Waiting for bridge removal policies to be applied...")
                all_available = True

                for policy_name in result["policies_updated"]:
                    try:
                        logging.info(
                            f"Waiting for policy {policy_name} to be available..."
                        )
                        wait_until(
                            lambda name=policy_name: check_nncp_status(name)
                            == "Available",
                            max_wait=30,
                            sleep_seconds=1,
                        )
                        logging.info(f"Policy {policy_name} successfully applied")

                    except Exception as wait_error:
                        logging.error(
                            f"Timeout waiting for policy {policy_name}: {wait_error}"
                        )
                        all_available = False

                if all_available:
                    result["removal_status"] = "success"
                    logging.info("All bridge removal policies successfully applied")

                    # Verify the final network state before deleting policies
                    logging.info("Verifying bridge removal and ens4 configuration...")
                    verification_config = check_bridge_and_ens4_configuration()
                    result["verification_result"] = verification_config

                    verification_successful = True

                    if not verification_config["ovs_bridges"]:
                        logging.info("Verification successful: No OVS bridges found")
                    else:
                        logging.info(
                            f"Warning: Some OVS bridges still exist: "
                            f"{verification_config['ovs_bridges']}"
                        )
                        verification_successful = False

                    if verification_config["ens4_up"]:
                        logging.info("Verification successful: ens4 interface is up")
                    else:
                        logging.info("Warning: ens4 interface may not be up")
                        verification_successful = False

                    if verification_config["ens4_dhcp"]:
                        logging.info("Verification successful: ens4 DHCP is enabled")
                    else:
                        logging.info("Warning: ens4 DHCP may not be enabled")
                        verification_successful = False

                    # Delete the NNCPs if verification is successful
                    if verification_successful:
                        logging.info(
                            "Network verification successful. Deleting NNCP "
                            "resources..."
                        )
                        deleted_policies = []

                        for policy_name in result["policies_updated"]:
                            try:
                                logging.info(f"Deleting NNCP: {policy_name}")
                                # Get the NNCP object and delete it directly to avoid
                                # selector error
                                nncp_selector = oc.selector(f"nncp/{policy_name}")
                                nncp_objects = nncp_selector.objects()
                                if nncp_objects:
                                    # Use the delete method on the individual object
                                    nncp_objects[0].delete()
                                    deleted_policies.append(policy_name)
                                    logging.info(
                                        f"Successfully deleted NNCP: {policy_name}"
                                    )
                                else:
                                    logging.info(
                                        f"NNCP {policy_name} not found for deletion"
                                    )

                            except Exception as delete_error:
                                logging.error(
                                    f"Error deleting NNCP {policy_name}: {delete_error}"
                                )
                                continue

                        if deleted_policies:
                            result["policies_deleted"] = deleted_policies
                            result["removal_status"] = "success_with_cleanup"
                            logging.info(
                                f"Successfully deleted {len(deleted_policies)} NNCP "
                                f"resource(s)"
                            )
                        else:
                            logging.info("Warning: No NNCP resources were deleted")
                    else:
                        logging.info(
                            "Network verification failed. Keeping NNCP resources "
                            "for troubleshooting."
                        )
                        result["removal_status"] = "success_verification_failed"

                else:
                    result["removal_status"] = "partial_success"
                    logging.info("Some policies may still be processing")

                    # Still perform verification even if not all policies are available
                    logging.info("Verifying bridge removal and ens4 configuration...")
                    verification_config = check_bridge_and_ens4_configuration()
                    result["verification_result"] = verification_config

                    if not verification_config["ovs_bridges"]:
                        logging.info("Verification successful: No OVS bridges found")
                    else:
                        logging.info(
                            f"Warning: Some OVS bridges still exist: "
                            f"{verification_config['ovs_bridges']}"
                        )

                    if verification_config["ens4_up"]:
                        logging.info("Verification successful: ens4 interface is up")
                    else:
                        logging.info("Warning: ens4 interface may not be up")

                    if verification_config["ens4_dhcp"]:
                        logging.info("Verification successful: ens4 DHCP is enabled")
                    else:
                        logging.info("Warning: ens4 DHCP may not be enabled")

            return result

        except Exception as e:
            result["removal_status"] = "error"
            logging.error(f"Error removing OVS bridge policies: {e}")
            return result


def wait_for_nns_ens4_interface(max_wait: int = 180):
    """
    Wait for NodeNetworkState (NNS) to be updated with ens4 interface on master nodes.

    This function checks NodeNetworkState resources on master01, master02, and master03
    to ensure that the ens4 interface appears after an NNCP deployment.

    Args:
        max_wait (int): Maximum time to wait in seconds (default: 180 = 3 minutes)

    Returns:
        bool: True if ens4 interface is found on all master nodes, False if timeout

    Raises:
        Exception: If there's a critical error or timeout occurs
    """
    with Step("Waiting for NodeNetworkState to show ens4 interface on master nodes"):
        logging.info("Waiting for ens4 interface to appear in NNS on master nodes...")

        target_nodes = ["master01", "master02", "master03"]

        def check_ens4_in_master_nodes():
            """Check if ens4 interface exists on all master nodes."""
            try:
                nodes_with_ens4 = []

                for node_name in target_nodes:
                    try:
                        # Get specific NodeNetworkState for this master node
                        nns_selector = oc.selector(f"nns/{node_name}")
                        nns_objects = nns_selector.objects()

                        if not nns_objects:
                            logging.debug(f"NodeNetworkState not found for {node_name}")
                            continue

                        nns = nns_objects[0]
                        current_state = nns.model.status.currentState

                        if current_state and "interfaces" in current_state:
                            interfaces = current_state["interfaces"]

                            # Look for ens4 interface
                            for interface in interfaces:
                                if interface.get("name") == "ens4":
                                    nodes_with_ens4.append(node_name)
                                    logging.debug(
                                        f"Found ens4 interface on {node_name}"
                                    )
                                    break

                    except Exception as node_error:
                        logging.debug(f"Error checking {node_name}: {node_error}")
                        continue

                found_count = len(nodes_with_ens4)
                total_count = len(target_nodes)

                logging.debug(
                    f"ens4 interface found on {found_count}/{total_count} "
                    f"master nodes: {nodes_with_ens4}"
                )

                # Return True only if ens4 is found on all master nodes
                return found_count == total_count

            except Exception as e:
                logging.debug(f"Error checking NNS for ens4: {e}")
                return False

        try:
            # Wait for ens4 to appear on all master nodes
            wait_until(
                check_ens4_in_master_nodes,
                max_wait=max_wait,
                sleep_seconds=5,
            )
            logging.info("ens4 interface successfully found in NNS on all master nodes")
            return True

        except Exception as wait_error:
            error_msg = (
                f"Timeout after {max_wait} seconds waiting for ens4 interface "
                "on master nodes"
            )
            logging.error(error_msg)
            raise Exception(error_msg) from wait_error


def reinstall_nmstate_instance():
    """
    Reinstall the NMState instance.
    This is due to this bug: https://access.redhat.com/solutions/7113740
    """
    with Step("Reinstalling the NMState instance"):
        try:
            oc.delete("nmstate", "nmstate")
        except Exception as e:
            logging.error(f"No NMState instance exists: {e}")
            pass

        try:
            # Define the NMState resource with default settings
            nmstate_resource = {
                "apiVersion": "nmstate.io/v1",
                "kind": "NMState",
                "metadata": {"name": "nmstate"},
                "spec": {},
            }

            # Apply the NMState resource
            oc.apply(nmstate_resource)

        except Exception as e:
            raise RuntimeError(f"Failed to create NMState instance: {e}")
