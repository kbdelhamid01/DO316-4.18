"""
Common backup lab steps
"""

from do0008l.common.ocp import tasks as ocp_tasks
from do0008l.common.ocp.ocp_funcs import (
    remove_operator_step,
    install_operator_step,
    run_oc_command,
    run_pod_command,
    _verify_ssl,
)
from do0008l.common.mw_api import mw_api
from do0008l.common.config import WORKDIR

from labs.common.utils import wait_until

from labs.ui import Step, GradingStep

from textwrap import dedent
import openshift as oc
import subprocess
import logging
import yaml
import requests
import os
import base64
import uuid
import time
import re

REMOTE_IMAGE = "registry.ocp4.example.com:8443/redhattraining/etherpad"


def deploy_etherpad_step(namespace: str):
    with Step(f"Deploying application in {namespace} project", fatal=True):
        create_registry_route()
        wait_for_registry()
        create_application_imagestream(namespace)
        push_image(REMOTE_IMAGE, ("1.9.1", "1.8.18"), namespace)
        delete_registry_route()
        apply_yaml("backup-export", "deploy-etherpad.yml", namespace)
        wait_for_deployment("etherpad", namespace)


def deploy_mariadb_step(namespace: str):
    with Step(f"Deploying application in {namespace} project", fatal=True):
        apply_yaml("backup-restore", "mariadb.yml", namespace)
        wait_for_deployment("mariadb", namespace)


def deploy_dbloader_step(namespace: str):
    with Step(f"Deploying application in {namespace} project", fatal=True):
        apply_yaml("backup-restore", "application.yml", namespace)
        wait_for_deployment("db-loader", namespace)


def deploy_mediawiki_step(namespace: str):
    with Step(f"Deploying application in {namespace} project", fatal=True) as step:
        apply_yaml("backup-review", "mediawiki.yml", namespace)
        if not wait_for_deployment("mediawiki", namespace):
            step.add_error("Application failed to deploy")
    with Step(f"Configuring application in {namespace} project", fatal=True):
        config_mediawiki(namespace)


def create_application_imagestream(namespace: str):
    with oc.project(namespace):
        oc.create(
            [
                {
                    "apiVersion": "image.openshift.io/v1",
                    "kind": "ImageStream",
                    "metadata": {
                        "name": "etherpad",
                    },
                    "spec": {"tags": [{"name": "1.8.18"}, {"name": "1.9.1"}]},
                }
            ]
        )


def create_registry_route():
    with oc.project("openshift-image-registry"):
        oc.selector("route/labsetup").delete()
        oc.create(
            [
                {
                    "apiVersion": "route.openshift.io/v1",
                    "kind": "Route",
                    "metadata": {
                        "name": "labsetup",
                    },
                    "spec": {
                        "port": {"targetPort": "5000-tcp"},
                        "tls": {"termination": "passthrough"},
                        "to": {"kind": "Service", "name": "image-registry"},
                    },
                }
            ]
        )


def wait_for_deployment(deploy: str, namespace: str, kind: str = "deploy"):
    def is_ready():
        with oc.project(namespace):
            deployment = oc.selector(f"{kind}/{deploy}").object()
            if "readyReplicas" not in deployment.model.status:
                return False
            return deployment.model.status.readyReplicas > 0

    return wait_until(is_ready, sleep_seconds=2, max_wait=120)


def apply_yaml(labname: str, filename: str, namespace: str):
    with oc.project(namespace):
        filepath = ocp_tasks._get_resource_path(labname, filename)
        with open(filepath) as res:
            for obj in yaml.safe_load_all(res):
                oc.apply(obj)


def skopeo_login(registry: str, user: str, password: str, tls_verify: bool = True):
    login_args = [
        "login",
        "-u",
        user,
        "-p",
        password,
        f"--tls-verify={tls_verify}",
        registry,
    ]
    p_login = subprocess.run(
        ["skopeo"] + login_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if p_login.returncode > 0:
        logging.error(
            f"Login to internal registry; stdout {p_login.stdout} stderr {p_login.stderr}"
        )
        raise Exception(f"Error login to registry {registry}")


def skopeo_logout(registry: str):
    logout_args = ["logout", registry]
    p_logout = subprocess.run(
        ["skopeo"] + logout_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    logging.debug(f"Remove internal registry credentials for {registry}")
    logging.debug(f"stdout {p_logout.stdout} stderr {p_logout.stderr}")


def push_image(image: str, tags: list, namespace: str):
    with oc.project(namespace):
        tokenrequest = oc.invoke("create", ["token", "builder"])
        token = tokenrequest.out().strip()
    with oc.project("openshift-image-registry"):
        route = oc.selector("route/labsetup").object()
    registry = route.model.spec.host

    # login
    skopeo_login(registry, user="admin", password=token, tls_verify=False)
    skopeo_login(image.split("/")[0], user="developer", password="developer")

    # copy
    for tag in tags:
        copy_args = [
            "copy",
            "--dest-tls-verify=false",
            f"docker://{image}:{tag}",
            f"docker://{registry}/{namespace}/etherpad:{tag}",
        ]
        p_copy = subprocess.run(
            ["skopeo"] + copy_args, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
        if p_copy.returncode > 0:
            logging.error(
                f"Copy image to internal registry; stdout {p_copy.stdout} stderr {p_copy.stderr}"
            )
            raise Exception("Error pushing image to internal registry")

    # logout
    skopeo_logout(registry)
    skopeo_logout(image.split("/")[0])


def wait_for_registry():
    requests.packages.urllib3.disable_warnings()

    def is_ready():
        with oc.project("openshift-image-registry"):
            route = oc.selector("route/labsetup").object()
            registry = route.model.spec.host
            r = requests.get(f"https://{registry}/healthz", verify=False)
            return r.status_code == 200

    wait_until(is_ready, sleep_seconds=1, max_wait=30)


def delete_registry_route():
    with oc.project("openshift-image-registry"):
        oc.selector("route/labsetup").delete()


def clean_oadp_step():
    remove_operator_step(
        "redhat-oadp-operator", lambda: None, namespace="openshift-adp"
    )
    with Step("Cleaning OADP resources", fatal=True):
        with oc.project("openshift-adp"):
            oc.selector("obc").delete()
        oc.delete_project("openshift-adp", ignore_not_found=True)
    restore_vsclasses_step()
    with Step("Remove s3cmd configuration", fatal=True):
        if os.path.isfile("/home/student/.s3cfg"):
            os.unlink("/home/student/.s3cfg")


def install_oadp_operators():
    install_operator_step(
        name="redhat-oadp-operator",
        channel="stable-1.4",
        source="gls-catalog-cs",
        version="v1.4.1",
        namespace="openshift-adp",
        cleanup_function=lambda: None,
    )


def create_backup_storage_step():
    with Step("Create backup object storage", fatal=True):
        with oc.project("openshift-adp"):
            oc.create(
                [
                    {
                        "apiVersion": "objectbucket.io/v1alpha1",
                        "kind": "ObjectBucketClaim",
                        "metadata": {
                            "name": "backup",
                            "namespace": "openshift-adp",
                        },
                        "spec": {
                            "storageClassName": "openshift-storage.noobaa.io",
                            "generateBucketName": "backup",
                        },
                    }
                ]
            )
            wait_until(
                lambda: oc.selector("obc/backup").object().model.status.phase
                == "Bound",
                sleep_seconds=1,
                max_wait=30,
            )
            obc_secret = oc.selector("secret/backup").object()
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


def configure_oadp_step():
    with Step("Configure OADP", fatal=True):
        with oc.project("openshift-adp"):
            obc_secret = oc.selector("secret/backup").object()
            obc_cm = oc.selector("cm/backup").object()
            obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]
            obc_cacert = base64.b64encode(
                oc.selector("cm/openshift-service-ca.crt")
                .object()
                .model.data["service-ca.crt"]
                .encode()
            ).decode()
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
                            "name": "cloud-credentials",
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
                                            "caCert": obc_cacert,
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


def generate_config_template_step(labname):
    with Step("Generate OADP configuration files", fatal=True):
        filepath = ocp_tasks._get_resource_path("backup-review", "oadp-config.yml")
        with open(filepath) as res:
            oadpcfg = yaml.safe_load(res)

        with oc.project("openshift-adp"):
            obc_secret = oc.selector("secret/backup").object()
            obc_cm = oc.selector("cm/backup").object()
            obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]
            obc_cacert = base64.b64encode(
                oc.selector("cm/openshift-service-ca.crt")
                .object()
                .model.data["service-ca.crt"]
                .encode()
            ).decode()
            obc_access_key = base64.b64decode(
                obc_secret.model.data["AWS_ACCESS_KEY_ID"]
            ).decode()
            obc_secret_key = base64.b64decode(
                obc_secret.model.data["AWS_SECRET_ACCESS_KEY"]
            ).decode()

        oadpcfg["spec"]["backupLocations"][0]["velero"]["objectStorage"][
            "bucket"
        ] = obc_bucket_name
        oadpcfg["spec"]["backupLocations"][0]["velero"]["objectStorage"][
            "caCert"
        ] = obc_cacert

        destpath = os.path.join(WORKDIR, "labs", labname, "oadp-config.yml")
        with open(destpath, "w") as res:
            yaml.dump(oadpcfg, res)

        destpath = os.path.join(WORKDIR, "labs", labname, "credentials-velero")
        with open(destpath, "w") as res:
            res.writelines(
                [
                    "[default]\n",
                    f"aws_access_key_id={obc_access_key}\n",
                    f"aws_secret_access_key={obc_secret_key}\n",
                ]
            )


def deploy_oadp_step():
    install_oadp_operators()
    create_backup_storage_step()
    configure_oadp_step()
    configure_vsclasses_step()


def partial_deploy_oadp_step():
    install_oadp_operators()
    create_backup_storage_step()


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


def config_mediawiki(namespace):
    with oc.project(namespace):
        mw_secret = oc.selector("secret/mediawiki").object()
        mw_route = oc.selector("route/mediawiki").object()
        mw_url = f"https://{mw_route.model.spec.host}"
        _, ok = run_oc_command(
            subcommand="set",
            arguments=["env", "deploy/mediawiki", f"MEDIAWIKI_SITE_SERVER={mw_url}"],
        )

    wait_for_deployment("mediawiki", namespace)
    mw_api_url = f"https://{mw_route.model.spec.host}/api.php"
    mw_user = base64.b64decode(mw_secret.model.data["admin-user"])
    mw_pass = base64.b64decode(mw_secret.model.data["admin-password"])

    index_content = dedent(
        """
    Welcome to the <strong>DO380 team Wiki</strong>.

    == List of SOPs ==
    * [[Team Wiki Installation]]
    * [[Team Wiki Upgrade]]
    * [[Team Wiki Backup & Restore]]
    """
    )

    sop_content = dedent(
        """
    Work In Progress
    """
    )

    mw = mw_api(mw_api_url, mw_user, mw_pass)
    csrf = mw.get_csrf()
    mw.post(
        {
            "action": "edit",
            "title": "Main_Page",
            "format": "json",
            "text": index_content,
            "token": csrf,
        }
    )

    filepath = ocp_tasks._get_resource_path("backup-review", "mw_logo.png")
    mw.post(
        {
            "action": "upload",
            "filename": "mw_logo.png",
            "format": "json",
            "token": csrf,
            "ignorewarnings": 1,
        },
        files={"file": ("mw_logo.png", open(filepath, "rb"), "multipart/form-data")},
    )

    for page in (
        "Team Wiki Installation",
        "Team Wiki Upgrade",
        "Team Wiki Backup & Restore",
    ):
        mw.post(
            {
                "action": "edit",
                "title": page,
                "format": "json",
                "text": sop_content,
                "token": csrf,
            }
        )


def grade_oadp_config_step():
    with GradingStep("Verify OADP configuration") as step:
        with oc.project("openshift-adp"):
            dpa = None
            try:
                dpa = oc.selector("dpa").objects()
            except oc.model.OpenShiftPythonException:
                step.add_error("OADP is not installed")
                return
            if not dpa:
                step.add_error("OADP is not configured")
                return
            # if dpa[0].model.spec.configuration.restic.enable is not True:
            #     step.add_error("Restic not enabled")
            if dpa[0].model.spec.configuration.nodeAgent.enable is not True:
                step.add_error("OADP nodeAgent not enabled")
            if not all(
                x in dpa[0].model.spec.configuration.velero.defaultPlugins
                for x in ("openshift", "aws", "csi")
            ):
                step.add_error("Velero plugins are missing")

            if (
                dpa[0].model.spec.configuration.velero.defaultSnapshotMoveData
                is not True
            ):
                step.add_error("OADP defaultSnapshotMoveData is not enabled")


def grade_oadp_bsl_step():
    with GradingStep("Verify OADP Backup Storage Location") as step:
        with oc.project("openshift-adp"):
            bsl = None
            try:
                bsl = oc.selector("bsl").objects()
            except oc.model.OpenShiftPythonException:
                step.add_error("OADP is not installed")
                return
            if not bsl:
                step.add_error("No Backup Storage Location")
            elif bsl[0].model.status.phase != "Available":
                step.add_error("Backup Storage Location is not available")


def grade_storage_class_step(vsclassname):
    with GradingStep(f"Verify {vsclassname} configuration") as step:
        sclass = oc.selector(f"vsclasses/{vsclassname}").object()
        # if sclass.model.deletionPolicy != "Retain":
        #     step.add_error("Volume Snapshot Class deletion policy is incorrect")
        if (
            "velero.io/csi-volumesnapshot-class" not in sclass.model.metadata.labels
            and sclass.model.metadata.labels["velero.io/csi-volumesnapshot-class"]
            != "true"
        ):
            step.add_error("Volume Snapshot Class is missing the velero label")


def grade_backup_schedule_step():
    with GradingStep("Verify Backup Schedule") as step:
        with oc.project("openshift-adp"):
            schedules = oc.selector("schedule").objects()
        if not schedules:
            step.add_error("Schedule resource is missing")
            return
        if schedules[0].model.spec.schedule != "0 23 * * *":
            step.add_error("Schedule is incorrect")
        if "wiki" not in schedules[0].model.spec.template.includedNamespaces:
            step.add_error("Wiki namespace is not included")

        has_db_prehook = False
        has_app_posthook = False
        has_app_prehook = False
        for hook in schedules[0].model.spec.template.hooks.resources:
            for pre in hook.pre:
                if pre.exec.container == "mediawiki":
                    has_app_prehook = True
                if pre.exec.container == "postgresql":
                    has_db_prehook = True
            for post in hook.post:
                if post.exec.container == "mediawiki":
                    has_app_posthook = True
        if not has_app_prehook:
            step.add_error("Pre-hook is missing for the mediawiki container")
        if not has_db_prehook:
            step.add_error("Pre-hook is missing for the postgresql container")
        if not has_app_posthook:
            step.add_error("Post-hook is missing for the mediawiki container")


def grade_restic_annotation_step():
    with GradingStep(
        "Verify Mediawiki deployment is configured for File System Backup"
    ) as step:
        with oc.project("wiki"):
            deploy = oc.selector("deploy/mediawiki").object()
        if (
            deploy.model.spec.template.metadata.annotations[
                "backup.velero.io/backup-volumes"
            ]
            != "mediawiki"
        ):
            step.add_error("backup-volumes annotation is missing")


def grade_run_backup_step():
    with GradingStep("Verify Backup completes successfully") as step:
        with oc.project("openshift-adp"):
            schedules = oc.selector("schedule").objects()
        if not schedules:
            step.add_error("Schedule resource is missing")
            return
        out, run_status = run_pod_command(
            "openshift-adp",
            {"app.kubernetes.io/name": "velero"},
            [
                "./velero",
                "backup",
                "create",
                "--from-schedule",
                schedules[0].model.metadata.name,
                "--labels",
                "grade=true",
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
                max_wait=60 * 5,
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


def grade_restore_backup_step(backup_name, target_namespace):
    with GradingStep(
        f"Verify Restore completes successfully on {target_namespace} project"
    ) as step:
        if not backup_name:
            step.add_error("No backup to restore")
            return

        oc.delete_project(target_namespace, ignore_not_found=True)
        with oc.project("openshift-adp"):
            restore_name = f"{target_namespace}-{int(time.time())}"
            oc.create(
                [
                    {
                        "apiVersion": "velero.io/v1",
                        "kind": "Restore",
                        "metadata": {
                            "name": restore_name,
                            "namespace": "openshift-adp",
                            "labels": {"grade": "true"},
                        },
                        "spec": {
                            "backupName": backup_name,
                            "namespaceMapping": {"wiki": target_namespace},
                        },
                    }
                ]
            )
            restore_complete = wait_until(
                lambda: oc.selector(f"restore/{restore_name}")
                .object()
                .model.status.phase
                in ("Completed", "FailedValidation", "PartiallyFailed", "Failed"),
                sleep_seconds=2,
                max_wait=60 * 5,
            )
            restore_obj = oc.selector(f"restore/{restore_name}").object()
            if not restore_complete or restore_obj.model.status.phase != "Completed":
                step.add_error(f"Restore {restore_name} failed")
            elif (
                "errors" in restore_obj.model.status
                or "warnings" in restore_obj.model.status
            ):
                step.add_error(f"Restore {restore_name} has errors or warnings")
            else:
                with oc.project("wiki-grade"):
                    mw_route = oc.selector("route/mediawiki").object()
                    mw_url = f"https://{mw_route.model.spec.host}"
                    _, ok = run_oc_command(
                        subcommand="set",
                        arguments=[
                            "env",
                            "deploy/mediawiki",
                            f"MEDIAWIKI_SITE_SERVER={mw_url}",
                        ],
                    )
                wait_for_deployment("mediawiki", "wiki-grade")


def grade_mw_is_restored_step(namespace, expected_name):
    with GradingStep(f"Verify restored resources on {namespace} project") as step:
        try:
            with oc.project("wiki"):
                og_mw_pod = oc.selector(
                    "pod", labels={"app.kubernetes.io/name": "mediawiki"}
                ).object()

            if not oc.selector(f"project/{namespace}").objects():
                step.add_error(f"{namespace} project is missing")
                return
            with oc.project(namespace):
                if not oc.selector("deploy/mediawiki").objects():
                    step.add_error(
                        f"Mediawiki deployment on {namespace} project is missing"
                    )
                    return
                if not oc.selector("sts/postgresql").objects():
                    step.add_error(
                        f"PostgreSQL statefulSet on {namespace} project is missing"
                    )
                    return

            mw_deploy = wait_for_deployment("mediawiki", namespace, kind="deploy")
            if not mw_deploy:
                step.add_error(f"Mediawiki deployment on {namespace} is not ready")
            pg_deploy = wait_for_deployment("postgresql", namespace, kind="sts")
            if not pg_deploy:
                step.add_error(f"PostgreSQL statefulSet on {namespace} is not ready")

            with oc.project(namespace):
                mw_route = oc.selector("route/mediawiki").object()
                mw_url = f"https://{mw_route.model.spec.host}"
                mw_deploy = oc.selector("deploy/mediawiki").object()
                mw_env = mw_deploy.model.spec.template.spec.containers[0].env
                if {
                    "name": "MEDIAWIKI_SITE_NAME",
                    "value": expected_name,
                } not in mw_env:
                    step.add_error(f"Incorrect Mediawiki site name on {namespace}")
                if {"name": "MEDIAWIKI_SITE_SERVER", "value": mw_url} not in mw_env:
                    step.add_error(f"Incorrect Mediawiki site server on {namespace}")

                res_mw_pod = oc.selector(
                    "pod", labels={"app.kubernetes.io/name": "mediawiki"}
                ).object()
                if og_mw_pod.model.status.podIP == res_mw_pod.model.status.podIP:
                    oc.selector(
                        "pod", labels={"app.kubernetes.io/name": "mediawiki"}
                    ).delete()
                    wait_for_deployment("mediawiki", namespace)

        except Exception as e:
            logging.exception(e)
            step.fail()


def grade_mw_in_maintenance_step(readonly, namespace):
    with GradingStep(
        f"Verify Mediawiki instance on {namespace} project is in read-only"
    ) as step:
        try:
            if not oc.selector(f"project/{namespace}").objects():
                step.add_error(f"{namespace} project is missing")
                return
            with oc.project(namespace):
                mw_route = oc.selector("route/mediawiki").object()

            mw_api_url = f"https://{mw_route.model.spec.host}/api.php"

            mw = mw_api(mw_api_url)
            csrf = mw.get_csrf()
            ret = mw.post(
                {
                    "action": "edit",
                    "title": "test_page",
                    "format": "json",
                    "text": "this is a write test",
                    "token": csrf,
                }
            )
            if readonly:
                if "error" not in ret:
                    # write is successful
                    step.add_error("Mediawiki is not in read-only")
                elif ret["error"]["code"] == "readonly" and not ret["error"][
                    "readonlyreason"
                ].startswith("backup in progress"):
                    step.add_error("Read-only message is incorrect")
            else:
                if "error" in ret:
                    step.add_error("Mediawiki is in read-only")

        except Exception as e:
            logging.exception(e)
            step.fail()


def grade_mw_has_content_step(namespace):
    with GradingStep(f"Verify volumes on {namespace} project are restored") as step:
        try:
            if not oc.selector(f"project/{namespace}").objects():
                step.add_error(f"{namespace} project is missing")
                return
            with oc.project(namespace):
                mw_route = oc.selector("route/mediawiki").object()

            mw_api_url = f"https://{mw_route.model.spec.host}/api.php"

            mw = mw_api(mw_api_url)
            ret = mw.get(
                {
                    "action": "query",
                    "prop": "revisions",
                    "rvprop": "timestamp|user|comment|content",
                    "rvslots": "main",
                    "titles": "Team Wiki Upgrade",
                    "format": "json",
                }
            )
            if "-1" in ret["query"]["pages"]:
                step.add_error("PostgreSQL data are not restored")

            ret = requests.get(
                f"https://{mw_route.model.spec.host}/images/c/ca/Mw_logo.png",
                verify=_verify_ssl(),
                allow_redirects=False,
            )
            if ret.status_code != 200:
                step.add_error("Mediawiki data are not restored")
        except Exception as e:
            logging.exception(e)
            step.fail()


def clean_grade_backup_step():
    with Step("Cleaning grading backup and restore", fatal=True):
        with oc.project("openshift-adp"):
            backups = oc.selector("backup", labels={"grade": "true"}).objects()
            restores = oc.selector("restore", labels={"grade": "true"}).objects()
        if backups:
            out, run_status = run_pod_command(
                "openshift-adp",
                {"app.kubernetes.io/name": "velero"},
                [
                    "./velero",
                    "delete",
                    "backup",
                    "--selector",
                    "grade=true",
                    "--confirm",
                ],
            )
            with oc.project("openshift-adp"):
                wait_until(
                    lambda: len(
                        oc.selector("backup", labels={"grade": "true"}).objects()
                    )
                    == 0,
                    sleep_seconds=1,
                    max_wait=30,
                )
            with oc.project("openshift-adp"):
                obc_cm = oc.selector("cm/backup").object()
                obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]

            for restore in restores:
                oc.selector(
                    "vs",
                    labels={"velero.io/restore-name": restore.model.metadata.name},
                    all_namespaces=True,
                ).delete()
                oc.selector(
                    "vsc",
                    labels={"velero.io/restore-name": restore.model.metadata.name},
                    all_namespaces=True,
                ).delete()

            for backup in backups:
                subprocess.run(
                    [
                        "s3cmd",
                        "rm",
                        "-r",
                        f"s3://{obc_bucket_name}/openshift-adp/{backup.model.metadata.name}",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )


def grade_backup_cleaned_step():
    with GradingStep("Verify old backups and restores are cleaned up") as step:
        with oc.project("openshift-adp"):
            backups = oc.selector("backup").objects()
            restores = oc.selector("restore").objects()
        if backups or restores:
            step.add_error("Backups and Restores resources are not cleaned up")

        with oc.project("openshift-adp"):
            obc_cm = oc.selector("cm/backup").object()
            obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]

        s3cmd = subprocess.run(
            ["s3cmd", "ls", "-r", f"s3://{obc_bucket_name}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for line in s3cmd.stdout.splitlines():
            if re.findall(r"/oadp/backups/.+", line.decode()):
                step.add_error("Backups are not removed from object storage")
                break
            if re.findall(r"/oadp/restores/.+", line.decode()):
                step.add_error("Restores are not removed from object storage")
                break
            if re.findall(r"/openshift-adp/.+", line.decode()):
                step.add_error("Snapshots are not removed from object storage")
                break


def grade_dataupload_step():
    with GradingStep("Verify that dataupload resources are created") as step:
        with oc.project("openshift-adp"):
            du = None
            try:
                du = oc.selector("datauploads").objects()
            except oc.model.OpenShiftPythonException:
                step.add_error("OADP is not installed")
                return
            if (
                not du
                or len(du) != 2
                or du[0].model.status.phase != "Completed"
                or du[1].model.status.phase != "Completed"
            ):
                step.add_error("Snapshots not uploaded to object storage")
