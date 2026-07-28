"""
Common backup lab steps
"""

from labs.common.utils import wait_until

from labs.ui import Step

from textwrap import dedent
import openshift as oc
import os
import base64
import uuid
import re


def run_deploy_command(project, deployment, command, raise_exception: bool = True):
    with oc.project(project):
        pod = oc.selector(f"deploy/{deployment}").object()
        result = pod.execute(cmd_to_exec=command, auto_raise=raise_exception)
        return result.out(), result.status() == 0


def clean_oadp_step():
    with Step("Cleaning OADP resources", fatal=True):
        with oc.project("openshift-adp"):
            if oc.selector("deploy/velero").objects():
                velero_delete_all()
            oc.selector("dpa").delete()
            oc.selector("obc").delete()
            oc.selector("backup").delete()
            oc.selector("restore").delete()
            oc.selector("schedule").delete()
            oc.selector("backuprepositories").delete()
            oc.selector("secret/cloud-credentials").delete()
            oc.selector("secret/restic-enc-key").delete()
            oc.selector("secret/velero-repo-credentials").delete()
            oc.selector("jobs").delete()
        # oc.delete_project("openshift-adp", ignore_not_found=True)
    restore_vsclasses_step()
    with Step("Remove s3cmd configuration", fatal=True):
        if os.path.isfile("/home/student/.s3cfg"):
            os.unlink("/home/student/.s3cfg")


def create_backup_storage_step(obc_name: str):
    with Step("Create backup object storage", fatal=True):
        with oc.project("openshift-adp"):
            oc.create(
                [
                    {
                        "apiVersion": "objectbucket.io/v1alpha1",
                        "kind": "ObjectBucketClaim",
                        "metadata": {
                            "name": obc_name,
                            "namespace": "openshift-adp",
                        },
                        "spec": {
                            "storageClassName": "openshift-storage.noobaa.io",
                            "generateBucketName": obc_name,
                        },
                    }
                ]
            )
            wait_until(
                lambda: oc.selector(f"obc/{obc_name}").object().model.status.phase
                == "Bound",
                sleep_seconds=1,
                max_wait=30,
            )
            obc_secret = oc.selector(f"secret/{obc_name}").object()
            obc_access_key = base64.b64decode(
                obc_secret.model.data["AWS_ACCESS_KEY_ID"]
            ).decode()
            obc_secret_key = base64.b64decode(
                obc_secret.model.data["AWS_SECRET_ACCESS_KEY"]
            ).decode()
            create_s3cfg(
                obc_access_key,
                obc_secret_key,
                "s3-openshift-storage.apps.ocp4.example.com",
            )


def create_cloud_credentials(obc_name: str, secret_name: str = "cloud-credentials"):
    with oc.project("openshift-adp"):
        obc_secret = oc.selector(f"secret/{obc_name}").object()
        obc_access_key = base64.b64decode(
            obc_secret.model.data["AWS_ACCESS_KEY_ID"]
        ).decode()
        obc_secret_key = base64.b64decode(
            obc_secret.model.data["AWS_SECRET_ACCESS_KEY"]
        ).decode()

        oc.create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Secret",
                    "metadata": {
                        "name": secret_name,
                    },
                    "stringData": {
                        "cloud": dedent(
                            f"""\
                            [default]
                            aws_access_key_id={obc_access_key}
                            aws_secret_access_key={obc_secret_key}"""
                        )
                    },
                }
            ]
        )


def create_temporary_bsl(bsl_name: str):
    create_backup_storage_step(bsl_name)
    create_cloud_credentials(bsl_name, f"{bsl_name}-credentials")
    with oc.project("openshift-adp"):
        obc_cm = oc.selector(f"cm/{bsl_name}").object()
        obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]

        oc.create(
            [
                {
                    "apiVersion": "velero.io/v1",
                    "kind": "BackupStorageLocation",
                    "metadata": {
                        "name": bsl_name,
                        "namespace": "openshift-adp",
                    },
                    "spec": {
                        "config": {
                            "insecureSkipTLSVerify": "true",
                            "profile": "default",
                            "region": "us-east-1",
                            "s3ForcePathStyle": "true",
                            "s3Url": "https://s3.openshift-storage.svc",
                        },
                        "credential": {
                            "key": "cloud",
                            "name": f"{bsl_name}-credentials",
                        },
                        "objectStorage": {
                            "bucket": obc_bucket_name,
                            "prefix": "oadp",
                        },
                        "provider": "aws",
                    },
                }
            ]
        )


def clean_temporary_bsl(bsl_name: str):
    with oc.project("openshift-adp"):
        oc.selector(f"bsl/{bsl_name}").delete()
        oc.selector(f"secret/{bsl_name}-credentials").delete()
        oc.selector(f"obc/{bsl_name}").delete()


def configure_oadp_step(obc_name: str):
    with Step("Configure OADP", fatal=True):
        create_cloud_credentials(obc_name)
        with oc.project("openshift-adp"):
            obc_cm = oc.selector(f"cm/{obc_name}").object()
            obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]

            oc.create(
                [
                    {
                        "apiVersion": "v1",
                        "kind": "Secret",
                        "metadata": {
                            "name": "restic-enc-key",
                        },
                        "stringData": {"RESTIC_PASSWORD": str(uuid.uuid4())},
                    }
                ]
            )
            oc.create(
                [
                    {
                        "apiVersion": "oadp.openshift.io/v1alpha1",
                        "kind": "DataProtectionApplication",
                        "metadata": {
                            "name": "oadp-backup",
                            "namespace": "openshift-adp",
                        },
                        "spec": {
                            "configuration": {
                                "velero": {
                                    "defaultPlugins": [
                                        "aws",
                                        "openshift",
                                        "csi",
                                        "kubevirt",
                                    ],
                                    "defaultSnapshotMoveData": True,
                                },
                                "nodeAgent": {"enable": True, "uploaderType": "kopia"},
                            },
                            "backupLocations": [
                                {
                                    "velero": {
                                        "config": {
                                            "profile": "default",
                                            "region": "us-east-1",
                                            "s3Url": "https://s3.openshift-storage.svc",
                                            "s3ForcePathStyle": "true",
                                            "insecureSkipTLSVerify": "true",
                                        },
                                        "provider": "aws",
                                        "default": True,
                                        "credential": {
                                            "key": "cloud",
                                            "name": "cloud-credentials",
                                        },
                                        "objectStorage": {
                                            "bucket": obc_bucket_name,
                                            "prefix": "oadp",
                                        },
                                    }
                                }
                            ],
                        },
                    }
                ]
            )
            wait_until(
                lambda: oc.selector("bsl/oadp-backup-1").object().model.status.phase
                == "Available",
                sleep_seconds=1,
                max_wait=30,
            )


def deploy_oadp_step():
    create_backup_storage_step("backup")
    configure_oadp_step("backup")
    configure_vsclasses_step()


def partial_deploy_oadp_step():
    create_backup_storage_step("backup")


def create_s3cfg(aws_access_key, aws_secret_key, url_endpoint):
    s3cfg_c = [
        f"access_key = {aws_access_key}\n",
        f"secret_key = {aws_secret_key}\n",
        f"host_base = {url_endpoint}\n",
        f"host_bucket = {url_endpoint}/%(bucket)s\n",
        "signature_v2 = True\n",
    ]
    with open("/home/student/.s3cfg", "w") as f:
        f.writelines(s3cfg_c)


def is_oadp_deployed():
    with oc.project("openshift-adp"):
        bsls = None
        try:
            bsls = oc.selector("bsl").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if bsls:
            return bsls[0].model.status.phase == "Available"
    return False


def restore_vsclasses_step():
    with Step("Configure Volume Snapshot Classes", fatal=True):
        for sclass in oc.selector("vsclasses"):
            # sclass.model.deletionPolicy = "Delete"
            if "velero.io/csi-volumesnapshot-class" in sclass.model.metadata.labels:
                sclass.model.metadata.labels["velero.io/csi-volumesnapshot-class"] = (
                    None
                )
            sclass.apply()


def configure_vsclasses_step():
    with Step("Configure Volume Snapshot Classes", fatal=True):
        for sclass in oc.selector("vsclasses"):
            # sclass.model.deletionPolicy = "Retain"
            sclass.model.metadata.labels = {
                "velero.io/csi-volumesnapshot-class": "true"
            }
            sclass.apply()


def velero_delete_all():
    run_deploy_command(
        "openshift-adp",
        "velero",
        [
            "./velero",
            "backup",
            "delete",
            "--all",
            "--confirm",
        ],
    )
    wait_until(
        lambda: len(oc.selector("backup").objects()) == 0,
        sleep_seconds=1,
        max_wait=30,
    )
    run_deploy_command(
        "openshift-adp",
        "velero",
        [
            "./velero",
            "restore",
            "delete",
            "--all",
            "--confirm",
        ],
    )
    wait_until(
        lambda: len(oc.selector("restore").objects()) == 0,
        sleep_seconds=1,
        max_wait=30,
    )
    run_deploy_command(
        "openshift-adp",
        "velero",
        [
            "./velero",
            "schedule",
            "delete",
            "--all",
            "--confirm",
        ],
    )
    wait_until(
        lambda: len(oc.selector("schedule").objects()) == 0,
        sleep_seconds=1,
        max_wait=30,
    )


def run_backup_step(namespace: str, labels: dict, bsl: str = "oadp-backup-1"):
    with Step(f"Backup the {namespace} project", fatal=True) as step:
        out, run_status = run_deploy_command(
            "openshift-adp",
            "velero",
            [
                "./velero",
                "backup",
                "create",
                f"backup-{namespace}",
                "--include-namespaces",
                namespace,
                "-l",
                ",".join([f"{k}={v}" for k, v in labels.items()]),
                "--storage-location",
                bsl,
            ],
        )

        backup_name = None
        if run_status:
            re_match = re.findall(
                r'^Backup request "(.*)" submitted', out, re.MULTILINE
            )
            if re_match:
                backup_name = re_match[0]

        if not backup_name:
            step.add_error("Backup cannot start")
            return False

        with oc.project("openshift-adp"):
            backup_complete = wait_until(
                lambda: oc.selector(f"backup/{backup_name}").object().model.status.phase
                in ("Completed", "FailedValidation", "PartiallyFailed", "Failed"),
                sleep_seconds=2,
                max_wait=60 * 10,
            )
            backup_obj = oc.selector(f"backup/{backup_name}").object()
            if not backup_complete or backup_obj.model.status.phase != "Completed":
                step.add_error(f"Backup {backup_name} failed")
            if (
                "errors" in backup_obj.model.status
                or "warnings" in backup_obj.model.status
            ):
                step.add_error(f"Backup {backup_name} has errors or warnings")

        return backup_name
