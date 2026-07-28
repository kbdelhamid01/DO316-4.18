"""
Common logging lab steps
"""

from do0008l.common.config import WORKDIR
from do0008l.common.ocp import tasks as ocp_tasks
from do0008l.common.ocp.ocp_funcs import (
    remove_operator_step,
    install_operator_step,
    get_api_server,
)
from do0008l.common.loki_api import loki_api

from labs.common.utils import wait_until

from labs.ui import Step, GradingStep

import openshift as oc
import yaml
import subprocess
import base64
import os
import logging
import tempfile
import time


def deploy_fakeapp_step(
    namespace: str, app_name: str, labels: dict = {}, wait: bool = True
):
    with Step(f"Deploying {app_name} application in {namespace} project", fatal=True):
        with oc.project(namespace):
            oc.create(
                [
                    {
                        "apiVersion": "apps/v1",
                        "kind": "Deployment",
                        "metadata": {
                            "name": app_name,
                        },
                        "spec": {
                            "replicas": 1,
                            "selector": {
                                "matchLabels": {
                                    "app": app_name,
                                }
                            },
                            "template": {
                                "metadata": {"labels": {"app": app_name, **labels}},
                                "spec": {
                                    "containers": [
                                        {
                                            "image": "registry.ocp4.example.com:8443/redhattraining/access-logger:v0.1",
                                            "name": app_name,
                                        }
                                    ]
                                },
                            },
                        },
                    }
                ]
            )
            if wait:
                wait_for_deployment(app_name, namespace)


def is_ready(namespace: str, name: str, kind: str = "deploy"):
    with oc.project(namespace):
        s = oc.selector(f"{kind}/{name}")
        if not s.objects():
            return False
        obj = s.object()
        if obj.model.kind == "DaemonSet":
            if "numberReady" not in obj.model.status:
                return False
            return (
                obj.model.status.numberReady == obj.model.status.desiredNumberScheduled
            )

        else:
            if "readyReplicas" not in obj.model.status:
                return False
            return obj.model.status.readyReplicas == obj.model.status.replicas


def wait_for_deployment(deploy: str, namespace: str, kind: str = "deploy"):
    return wait_until(
        is_ready,
        args={"namespace": namespace, "name": deploy, "kind": kind},
        sleep_seconds=2,
        max_wait=60,
    )


def apply_yaml(labname: str, filename: str, namespace: str):
    with oc.project(namespace):
        filepath = ocp_tasks._get_resource_path(labname, filename)
        with open(filepath) as res:
            for obj in yaml.safe_load_all(res):
                oc.apply(obj)


def create_backup_storage_step():
    with Step("Create Loki object storage", fatal=True):
        with oc.project("openshift-logging"):
            oc.create(
                [
                    {
                        "apiVersion": "objectbucket.io/v1alpha1",
                        "kind": "ObjectBucketClaim",
                        "metadata": {
                            "name": "loki-bucket-odf",
                            "namespace": "openshift-logging",
                        },
                        "spec": {
                            "storageClassName": "openshift-storage.noobaa.io",
                            "generateBucketName": "loki-bucket-odf",
                        },
                    }
                ]
            )
            wait_until(
                lambda: oc.selector("obc/loki-bucket-odf").object().model.status.phase
                == "Bound",
                sleep_seconds=1,
                max_wait=30,
            )


def generate_s3_env_file_step(labname):
    with Step("Generate object storage credential file", fatal=True):
        with oc.project("openshift-logging"):
            obc_secret = oc.selector("secret/loki-bucket-odf").object()
            obc_cm = oc.selector("cm/loki-bucket-odf").object()
            obc_bucket_name = obc_cm.model.data["BUCKET_NAME"]
            obc_endpoint = f"https://{obc_cm.model.data['BUCKET_HOST']}"
            obc_access_key = base64.b64decode(
                obc_secret.model.data["AWS_ACCESS_KEY_ID"]
            ).decode()
            obc_secret_key = base64.b64decode(
                obc_secret.model.data["AWS_SECRET_ACCESS_KEY"]
            ).decode()

        destpath = os.path.join(WORKDIR, "labs", labname, "s3bucket.env")
        with open(destpath, "w") as res:
            res.writelines(
                [
                    f"access_key_id={obc_access_key}\n",
                    f"access_key_secret={obc_secret_key}\n",
                    f"bucketnames={obc_bucket_name}\n",
                    f"endpoint={obc_endpoint}\n",
                ]
            )


def clean_ol_step():
    with Step("Cleaning OpenShift Logging resources", fatal=True) as step:
        try:
            # Remove namespaced Cluster Log Forwarders (multi log forwarder feature)
            oc.selector("clf", all_namespaces=True).delete()
            with oc.project("openshift-logging"):
                oc.selector("cl").delete()
        except oc.model.OpenShiftPythonException:
            step.add_message("OpenShift Logging CRDs not installed")
        try:
            with oc.project("openshift-logging"):
                oc.selector("lokistack").delete()
        except oc.model.OpenShiftPythonException:
            step.add_message("Loki CRDs not installed")

        console = oc.selector("consoles.operator.openshift.io/cluster").object()
        if "logging-view-plugin" in console.model.spec.plugins:
            console.model.spec.plugins.remove("logging-view-plugin")
            console.apply()

    remove_operator_step("cluster-logging", lambda: None, namespace="openshift-logging")
    remove_operator_step(
        "loki-operator", lambda: None, namespace="openshift-operators-redhat"
    )
    oc.delete_project("openshift-logging", ignore_not_found=True)


def install_ol_operator():
    install_operator_step(
        name="cluster-logging",
        channel="stable-5.9",
        source="redhat-operators",
        version="v5.9.7",
        namespace="openshift-logging",
        cleanup_function=lambda: None,
    )


def install_loki_operator():
    install_operator_step(
        name="loki-operator",
        channel="stable-5.9",
        source="redhat-operators",
        version="v5.9.7",
        namespace="openshift-operators-redhat",
        cleanup_function=lambda: None,
    )


def is_ol_deployed():
    with oc.project("openshift-logging"):
        cl = None
        try:
            cl = oc.selector("cl").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if cl:
            return True
    return False


def is_loki_deployed():
    with oc.project("openshift-logging"):
        lokiStack = None
        try:
            lokiStack = oc.selector("lokiStack").objects()
        except oc.model.OpenShiftPythonException:
            return False
        if lokiStack:
            return True
    return False


def configure_syslog_step():
    with Step("Configuring Rsyslog on utility", fatal=True):
        syslog_conf_file = ocp_tasks._get_resource_path(
            "logging-forward", "011-ocp.conf"
        )
        rotate_script_file = ocp_tasks._get_resource_path(
            "logging-forward", "rotate.sh"
        )
        # Copy rsyslog conf
        subprocess.run(
            [
                "scp",
                syslog_conf_file,
                "root@utility.lab.example.com:/etc/rsyslog.d/",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        # Copy rotate script
        subprocess.run(
            [
                "scp",
                rotate_script_file,
                "root@utility.lab.example.com:/usr/local/bin/",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        # Create openshift log dir
        subprocess.run(
            [
                "ssh",
                "root@utility.lab.example.com",
                "mkdir",
                "-p",
                "/var/log/openshift",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        # SELinux
        """
        subprocess.run(
            [
                "ssh",
                "root@utility.lab.example.com",
                "restorecon",
                "-rFv",
                "/var/log/openshift",
                "/usr/local/bin/",
                "/etc/rsyslog.d/",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        """
        # Restart Rsyslog
        subprocess.run(
            ["ssh", "root@utility.lab.example.com", "systemctl", "restart", "rsyslog"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )


def clean_syslog_step():
    with Step("Configuring Rsyslog on utility", fatal=True):
        subprocess.run(
            [
                "ssh",
                "root@utility.lab.example.com",
                "rm",
                "-Rf",
                "/etc/rsyslog.d/11-ocp.conf",
                "/usr/local/bin/rotate.sh",
                "/var/log/openshift",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        # Restart Rsyslog
        subprocess.run(
            ["ssh", "root@utility.lab.example.com", "systemctl", "restart", "rsyslog"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )


def grade_ol_config_step():
    with GradingStep("Verify OpenShift Logging configuration") as step:
        with oc.project("openshift-logging"):
            s = oc.selector("cl/instance")
            try:
                if not s.objects():
                    step.add_error("No ClusterLogging instance")
                    return
                cl = s.object()

                if cl.model.spec.collection.type != "vector":
                    step.add_error("Vector is not enabled")
                if cl.model.spec.visualization.type != "ocp-console":
                    step.add_error("Log Console plug-in is not enabled")
                if cl.model.spec.logStore.type != "lokistack":
                    step.add_error("LokiStack is not enabled")

            except oc.model.OpenShiftPythonException:
                step.add_error("OpenShift Logging is not installed")

            except Exception as e:
                logging.exception(e)
                step.fail()


def grade_ol_forward_step():
    with GradingStep("Verify OpenShift Logging forwarder configuration") as step:
        with oc.project("openshift-logging"):
            s = oc.selector("clf/instance")
            try:
                if not s.objects():
                    step.add_error("No ClusterLogForwarder instance")
                    return
                clf = s.object()

                inputs = clf.model.spec.inputs
                has_prod_label = has_ci_ns = False
                for input in inputs:
                    if (
                        input.application.selector.matchLabels.environment
                        == "production"
                    ):
                        has_prod_label = True
                    if "build-ci" in input.application.namespaces:
                        has_ci_ns = True
                if not has_prod_label or not has_ci_ns:
                    step.add_error("Missing application log filters")

                has_syslog = False
                for output in clf.model.spec.outputs:
                    if (
                        output.type == "syslog"
                        and output.url == "tcp://utility.lab.example.com:514"
                    ):
                        has_syslog = True
                if not has_syslog:
                    step.add_error("Missing syslog configuration")

            except oc.model.OpenShiftPythonException:
                step.add_error("OpenShift Logging is not installed")
                return

            except Exception as e:
                logging.exception(e)
                step.fail()


def grade_ol_components_step():
    with GradingStep("Verify OpenShift Logging components") as step:
        if not is_ready("openshift-logging", "logging-view-plugin"):
            step.add_error("view-plugin not ready")
        if not is_ready("openshift-logging", "collector", "ds"):
            step.add_error("collectors not ready")


def grade_loki_step():
    with GradingStep("Verify LokiStack configuration") as step:
        with oc.project("openshift-logging"):
            try:
                lokis = oc.selector("lokistack").objects()
            except oc.model.OpenShiftPythonException:
                step.add_error("Loki Operator is not installed")
                return
            if not lokis:
                step.add_error("No LokiStack instance")
                return
            try:
                if lokis[0].model.spec.tenants.mode != "openshift-logging":
                    step.add_error("Incorrect tenants mode")
                stream_retention = False
                for stream in lokis[0].model.spec.limits["global"].retention.streams:
                    if (
                        stream.selector == '{kubernetes_namespace_name="build-ci"}'
                        and stream.days == 7
                    ):
                        stream_retention = True
                if not stream_retention:
                    step.add_error("Incorrect log retention setting")

            except Exception as e:
                logging.exception(e)
                step.fail()


def grade_console_plugin_step():
    with GradingStep("Verify Logging console plug-in") as step:
        console = oc.selector("consoles.operator.openshift.io/cluster").object()
        if "logging-view-plugin" not in console.model.spec.plugins:
            step.add_error("Logging console plug-in is not enabled")


def grade_loki_components_step():
    with GradingStep("Verify LokiStack components") as step:
        if not is_ready("openshift-logging", "logging-loki-distributor"):
            step.add_error("loki-distributor not ready")
        if not is_ready("openshift-logging", "logging-loki-gateway"):
            step.add_error("loki-gateway not ready")
        if not is_ready("openshift-logging", "logging-loki-querier"):
            step.add_error("loki-querier not ready")
        if not is_ready("openshift-logging", "logging-loki-query-frontend"):
            step.add_error("loki-query-frontend not ready")
        if not is_ready("openshift-logging", "logging-loki-compactor", "sts"):
            step.add_error("loki-compactor not ready")
        if not is_ready("openshift-logging", "logging-loki-index-gateway", "sts"):
            step.add_error("loki-index-gateway not ready")
        if not is_ready("openshift-logging", "logging-loki-ingester", "sts"):
            step.add_error("loki-ingester not ready")


def grade_syslog_step():
    with GradingStep("Verify logs on Syslog server") as step:
        subprocess.run(
            [
                "ssh",
                "root@utility.lab.example.com",
                "rm",
                "-f",
                "/var/log/openshift/audit.log",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        # Restart Rsyslog
        subprocess.run(
            ["ssh", "root@utility.lab.example.com", "systemctl", "restart", "rsyslog"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )

        time.sleep(3)

        r = subprocess.run(
            [
                "ssh",
                "root@utility.lab.example.com",
                "ls",
                "/var/log/openshift/audit.log",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if r.returncode > 0:
            step.add_error("Audit log not forwarded to Syslog")


def grade_loki_log_step():
    with GradingStep("Verify logs in Log Store") as step:
        with oc.project("openshift-logging"):
            s = oc.selector("route/logging-loki")
            if not s.objects():
                step.add_error("LokiStack not deployed")
                return
            route = s.object()
            loki_endpoint = route.model.spec.host

        api_server = get_api_server()
        with tempfile.NamedTemporaryFile() as temp_file:
            with oc.api_server(api_server, kubeconfig_path=temp_file.name):
                oc.login("admin", "redhatocp")
                loki_token = oc.get_auth_token()
        loki = loki_api(loki_endpoint, loki_token)

        # Check log type
        # We check only the last 5 minutes to make sure we didn't catch any logs from a previous incorrect configuration
        try:
            q = loki.query(
                "infrastructure", '{log_type="infrastructure"}|json', since=5 * 60
            )
            if len(q["data"]["result"]) == 0:
                step.add_error("No infrastructure logs in Loki")

            q = loki.query("audit", '{log_type="audit"}|json', since=5 * 60)
            if len(q["data"]["result"]) > 0:
                step.add_error("Audit logs found in Loki")

            q = loki.query("application", '{log_type="application"}|json', since=60)
            if len(q["data"]["result"]) < 1:
                step.add_error("No application logs in Loki")
        except Exception:
            step.fail()

        # now with developer user
        with tempfile.NamedTemporaryFile() as temp_file:
            with oc.api_server(api_server, kubeconfig_path=temp_file.name):
                oc.login("developer", "developer")
                loki_dev_token = oc.get_auth_token()
        loki.set_token(loki_dev_token)

        # Check log access
        try:
            if loki.query("infrastructure", '{log_type="infrastructure"}|json'):
                step.add_error("developer user has access to infrastructure logs")
            if loki.query("audit", '{log_type="audit"}|json'):
                step.add_error("developer user has access to audit logs")
            if not loki.query("application", '{log_type="application"}|json'):
                step.add_error("developer user has no access to application logs")

            # Check application logs
            q = loki.query(
                "application", '{kubernetes_namespace_name="build-ci"}|json', since=60
            )
            if len(q["data"]["result"]) == 0:
                step.add_error("logs from build-ci namespace are not collected")

            q = loki.query(
                "application", '{kubernetes_namespace_name="shop-dev"}|json', since=60
            )
            if len(q["data"]["result"]) > 0:
                step.add_error("logs from shop-dev project are collected")

            q = loki.query(
                "application", '{kubernetes_namespace_name="shop-stg"}|json', since=60
            )
            if len(q["data"]["result"]) > 0:
                step.add_error("logs from shop-stg project are collected")

            q = loki.query(
                "application", '{kubernetes_namespace_name="shop-prod"}|json', since=60
            )
            if len(q["data"]["result"]) == 0:
                step.add_error("logs from shop-prod project are not collected")
        except Exception:
            step.fail()
