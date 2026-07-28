"""
OADP (OpenShift API for Data Protection) utility functions.
"""

import base64
import openshift as oc
from labs.ui import Step
from labs.common import utils


def create_obc_step(obc_name, namespace, storage_class, bucket_class):
    """
    Create an Object Bucket Claim (OBC) if it doesn't exist.

    Args:
        obc_name (str): Name of the OBC to create
        namespace (str): Namespace where the OBC will be created
        storage_class (str): Storage class for the OBC
        bucket_class (str): Bucket class for the OBC
    """
    with Step(f"Creating {obc_name} OBC in namespace {namespace}") as step:
        try:
            result = oc.get(name=obc_name, namespace=namespace)
            if result:
                return True
        except Exception:
            # If OBC does not exist, create it
            pass

        try:
            obc_resource = {
                "apiVersion": "objectbucket.io/v1alpha1",
                "kind": "ObjectBucketClaim",
                "metadata": {
                    "name": obc_name,
                    "namespace": namespace,
                },
                "spec": {
                    "generateBucketName": obc_name,
                    "storageClassName": storage_class,
                    "additionalConfig": {
                        "bucketclass": bucket_class,
                    },
                },
            }
            oc.apply(obc_resource)

            # Wait for OBC to be Bound
            wait_for_obc_bound(obc_name, namespace, max_wait_seconds=60)

        except Exception as e:
            step.add_error(f"Failed to create OBC: {e}")


def wait_for_obc_bound(obc_name, namespace, max_wait_seconds=60):
    """
    Wait for the Object Bucket Claim to be in Bound status.

    Args:
        obc_name (str): Name of the OBC to check
        namespace (str): Namespace where the OBC is located
        max_wait_seconds (int): Maximum time to wait in seconds
    """

    def check_obc_status():
        try:
            with oc.project(namespace):
                obc_selector = oc.selector(f"obc/{obc_name}")
                obc_objects = obc_selector.objects()

                if obc_objects:
                    obc = obc_objects[0]
                    if hasattr(obc.model, "status") and hasattr(
                        obc.model.status, "phase"
                    ):
                        status = obc.model.status.phase
                        if status == "Bound":
                            return True
                        elif status == "Failed":
                            raise RuntimeError(f"OBC '{obc_name}' failed to bind")
                return False
        except Exception:
            return False

    utils.wait_until(
        check_obc_status,
        sleep_seconds=2,
        max_wait=max_wait_seconds,
    )


def create_cloud_credentials_secret_step(secret_name, namespace, obc_name):
    """
    Create a cloud-credentials secret with bucket parameters from the OBC.

    Args:
        secret_name (str): Name of the secret to create
        namespace (str): Namespace where the secret will be created
        obc_name (str): Name of the OBC to get credentials from
    """
    with Step(f"Creating {secret_name} secret in namespace {namespace}") as step:
        try:
            # Check if secret already exists and delete it
            with oc.project(namespace):
                secret_selector = oc.selector(f"secret/{secret_name}")
                if secret_selector.objects():
                    secret_selector.delete()

            # Get OBC details for credentials
            with oc.project(namespace):
                obc_selector = oc.selector(f"obc/{obc_name}")
                obc_objects = obc_selector.objects()

                if not obc_objects:
                    step.add_error(f"OBC '{obc_name}' not found")
                    return

                # Extract credentials from the OBC's associated secret
                # The secret has the same name as the OBC
                secret_selector = oc.selector(f"secret/{obc_name}")
                secret_objects = secret_selector.objects()

                if not secret_objects:
                    step.add_error(f"Secret '{obc_name}' not found for OBC")
                    return

                secret = secret_objects[0]

                # Extract credentials from the secret (base64 decoded)
                access_key = base64.b64decode(
                    secret.model.data.AWS_ACCESS_KEY_ID
                ).decode("utf-8")
                secret_key = base64.b64decode(
                    secret.model.data.AWS_SECRET_ACCESS_KEY
                ).decode("utf-8")

                # Create the secret resource
                secret_resource = {
                    "apiVersion": "v1",
                    "kind": "Secret",
                    "metadata": {
                        "name": secret_name,
                        "namespace": namespace,
                    },
                    "type": "Opaque",
                    "stringData": {
                        "cloud": f"[default]\naws_access_key_id = {access_key}\naws_secret_access_key = {secret_key}\n"  # noqa: E501
                    },
                }

                oc.apply(secret_resource)

        except Exception as e:
            step.add_error(f"Failed to create secret: {e}")


def create_dpa_step(dpa_name, namespace, obc_name, secret_name):
    """
    Create a DataProtectionApplication if it doesn't exist.

    Args:
        dpa_name (str): Name of the DPA to create
        namespace (str): Namespace where the DPA will be created
        obc_name (str): Name of the OBC to use for backup storage
        secret_name (str): Name of the secret containing credentials
    """
    with Step(
        f"Creating {dpa_name} DataProtectionApplication in namespace {namespace}"
    ) as step:
        try:
            # Check if DPA already exists
            with oc.project(namespace):
                dpa_selector = oc.selector(f"dpa/{dpa_name}")
                if dpa_selector.objects():
                    step.info(f"DataProtectionApplication '{dpa_name}' already exists")
                    return

            # Get OBC details for configuration
            with oc.project(namespace):
                obc_selector = oc.selector(f"obc/{obc_name}")
                obc_objects = obc_selector.objects()

                if not obc_objects:
                    raise RuntimeError(f"OBC '{obc_name}' not found")

                obc = obc_objects[0]

                # Extract bucket name from OBC
                bucket_name = obc.model.spec.bucketName

                # Get S3 endpoint from the route in openshift-storage namespace
                with oc.project("openshift-storage"):
                    route_selector = oc.selector("route/s3")
                    route_objects = route_selector.objects()

                    if not route_objects:
                        raise RuntimeError(
                            "S3 route not found in openshift-storage namespace"
                        )

                    route = route_objects[0]
                    endpoint = f"https://{route.model.spec.host}"

                # Create the DPA resource
                dpa_resource = {
                    "apiVersion": "oadp.openshift.io/v1alpha1",
                    "kind": "DataProtectionApplication",
                    "metadata": {
                        "name": dpa_name,
                        "namespace": namespace,
                    },
                    "spec": {
                        "configuration": {
                            "nodeAgent": {"enable": True, "uploaderType": "kopia"},
                            "velero": {
                                "defaultPlugins": [
                                    "aws",
                                    "openshift",
                                    "csi",
                                    "kubevirt",
                                ],
                                "defaultSnapshotMoveData": True,
                            },
                        },
                        "backupLocations": [
                            {
                                "velero": {
                                    "config": {
                                        "profile": "default",
                                        "region": "us-east-1",
                                        "s3Url": endpoint,
                                        "s3ForcePathStyle": "true",
                                        "insecureSkipTLSVerify": "true",
                                    },
                                    "provider": "aws",
                                    "default": True,
                                    "credential": {"key": "cloud", "name": secret_name},
                                    "objectStorage": {
                                        "bucket": bucket_name,
                                        "prefix": "oadp",
                                    },
                                }
                            }
                        ],
                    },
                }

                oc.apply(dpa_resource)

        except Exception as e:
            step.add_error(f"Failed to create DataProtectionApplication: {e}")


def delete_cloud_credentials_secret_step(secret_name, namespace):
    """
    Delete the cloud-credentials secret.

    Args:
        secret_name (str): Name of the secret to delete
        namespace (str): Namespace where the secret is located
    """
    with Step(f"Deleting {secret_name} secret from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                secret_selector = oc.selector(f"secret/{secret_name}")
                if secret_selector.objects():
                    secret_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete secret: {e}")


def delete_obc_step(obc_name, namespace):
    """
    Delete the Object Bucket Claim (OBC).

    Args:
        obc_name (str): Name of the OBC to delete
        namespace (str): Namespace where the OBC is located
    """
    with Step(f"Deleting {obc_name} OBC from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                obc_selector = oc.selector(f"obc/{obc_name}")
                if obc_selector.objects():
                    obc_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete OBC: {e}")


def delete_dpa_step(dpa_name, namespace):
    """
    Delete the DataProtectionApplication (DPA).

    Args:
        dpa_name (str): Name of the DPA to delete
        namespace (str): Namespace where the DPA is located
    """
    with Step(
        f"Deleting {dpa_name} DataProtectionApplication from namespace {namespace}"
    ) as step:
        try:
            with oc.project(namespace):
                dpa_selector = oc.selector(f"dpa/{dpa_name}")
                if dpa_selector.objects():
                    dpa_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete DataProtectionApplication: {e}")


def delete_backup_step(backup_name, namespace):
    """
    Delete a Backup resource.

    Args:
        backup_name (str): Name of the backup to delete
        namespace (str): Namespace where the backup is located
    """
    with Step(f"Deleting {backup_name} backup from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                backup_selector = oc.selector(f"backup/{backup_name}")
                if backup_selector.objects():
                    backup_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete backup: {e}")


def delete_backup_repository_step(volume_namespace, namespace):
    """
    Delete BackupRepository resources by volume namespace label.

    Args:
        volume_namespace (str): Volume namespace label value to match
        namespace (str): Namespace where the backup repositories are located
    """
    with Step(
        f"Deleting backup repositories with volume-namespace={volume_namespace} "
        f"from namespace {namespace}"
    ) as step:
        try:
            with oc.project(namespace):
                # Use label selector to find backup repositories with the specific
                # volume-namespace
                backup_repo_selector = oc.selector(
                    "backuprepository",
                    labels={"velero.io/volume-namespace": volume_namespace},
                )
                if backup_repo_selector.objects():
                    backup_repo_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete backup repositories: {e}")


def delete_download_requests_step(namespace):
    """
    Delete all DownloadRequest resources in the specified namespace.

    Args:
        namespace (str): Namespace where the download requests are located
    """
    with Step(f"Deleting all download requests from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                download_request_selector = oc.selector("downloadrequest")
                if download_request_selector.objects():
                    download_request_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete download requests: {e}")


def delete_all_backups_step(namespace):
    """
    Delete all Backup resources in the specified namespace.

    Args:
        namespace (str): Namespace where the backups are located
    """
    with Step(f"Deleting all backups from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                backup_selector = oc.selector("backup")
                if backup_selector.objects():
                    backup_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete backups: {e}")


def delete_all_datauploads_step(namespace):
    """
    Delete all DataUpload resources in the specified namespace.

    Args:
        namespace (str): Namespace where the data uploads are located
    """
    with Step(f"Deleting all data uploads from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                dataupload_selector = oc.selector("dataupload")
                if dataupload_selector.objects():
                    dataupload_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete data uploads: {e}")


def delete_schedule_step(schedule_name, namespace):
    """
    Delete a specific Schedule resource.

    Args:
        schedule_name (str): Name of the schedule to delete
        namespace (str): Namespace where the schedule is located
    """
    with Step(f"Deleting {schedule_name} schedule from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                schedule_selector = oc.selector(f"schedule/{schedule_name}")
                if schedule_selector.objects():
                    schedule_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete schedule: {e}")


def delete_all_restores_step(namespace):
    """
    Delete all Restore resources in the specified namespace.

    Args:
        namespace (str): Namespace where the restores are located
    """
    with Step(f"Deleting all restores from namespace {namespace}") as step:
        try:
            with oc.project(namespace):
                restore_selector = oc.selector("restore")
                if restore_selector.objects():
                    restore_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete restores: {e}")


def delete_all_datadownloads_step(namespace):
    """
    Delete all DataDownload resources in the specified namespace.

    Args:
        namespace (str): Namespace where the data downloads are located
    """
    with Step(
        f"Deleting all DataDownload resources from namespace {namespace}"
    ) as step:
        try:
            with oc.project(namespace):
                datadownload_selector = oc.selector("datadownload")
                if datadownload_selector.objects():
                    datadownload_selector.delete()

        except Exception as e:
            step.add_error(f"Failed to delete DataDownload resources: {e}")
