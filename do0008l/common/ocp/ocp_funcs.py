import base64
import contextlib
import datetime
import json
import logging
import os
import os.path
import shutil
import sys
import subprocess
import tempfile
from typing import Dict, Tuple, List, Callable

import openshift as oc
import requests

from labs.ui import Step

from do0008l.common import utils


def get_api_server():
    current_clusters = [
        cl
        for cl in oc.config.get_kubeconfig()["clusters"]
        if cl["name"] == oc.config.get_kubeconfig_current_cluster_name()
    ]
    assert len(current_clusters) == 1
    current_cluster = current_clusters[0]
    return current_cluster["cluster"]["server"]


def is_router_up():
    console_url = (
        get_api_server()
        .replace("api.", "console-openshift-console.apps.")
        .replace(":6443", "")
    )
    # this seems to return 503 in some cases, but it seems it's OK if we wait until we get a response
    requests.get(console_url, verify=_verify_ssl())
    return True


def is_api_online():
    api_server = get_api_server()
    api_server_json = requests.get(
        f"{api_server}/version?timeout=10s", verify=_verify_ssl()
    ).json()
    assert api_server_json["major"], f"API not online: {api_server_json}"
    return True


def _verify_ssl():
    if os.environ.get("LOCAL_DEV") == "True":
        from urllib3 import disable_warnings
        from urllib3.exceptions import InsecureRequestWarning

        disable_warnings(InsecureRequestWarning)
        return False
    else:
        return "/etc/ssl/certs/ca-bundle.crt"


def is_authentication_up():
    oauth_url = (
        get_api_server().replace("api.", "oauth-openshift.apps.").replace(":6443", "")
    )
    oauth_json = requests.get(f"{oauth_url}", verify=_verify_ssl()).json()
    assert oauth_json["apiVersion"], f"Authentication not up: {oauth_json}"
    return True


def are_operators_progressing():
    for co in oc.selector("clusteroperators").objects():
        if co.model.status.conditions.can_match(
            {
                "type": "Progressing",
                "status": "True",
            }
        ):
            return True
    return False


def are_operators_available():
    for co in oc.selector("clusteroperators").objects():
        if co.model.status.conditions.can_match(
            {
                "type": "Available",
                "status": "False",
            }
        ):
            return False
    return True


def are_machine_config_pools_updating():
    for mcp in oc.selector("machineconfigpools").objects():
        if mcp.model.status.conditions.can_match(
            {
                "type": "Updating",
                "status": "True",
            }
        ):
            return True
    return False


def rollout_auth():
    with oc.project("openshift-authentication"):
        oc.selector("pod").delete()
    utils.wait_until(are_operators_available, 5, datetime.timedelta(minutes=5))


def try_login(username, password):
    api_server = get_api_server()
    with tempfile.NamedTemporaryFile() as temp_file:
        with oc.api_server(api_server, kubeconfig_path=temp_file.name):
            try:
                oc.login(username, password)
                return True
            except Exception:
                return False


def run_as_oc_user(username: str, password: str, method: Callable) -> bool:
    api_server = get_api_server()
    # Uncomment oc.set_default_skip_tls_verify(True) for developing locally
    # oc.set_default_skip_tls_verify(True)
    lab_exec_kubeconfig = os.environ.get("LAB_KUBECONFIG", "~/.auth/ocp4-kubeconfig")
    kube_config_file = os.path.expanduser(lab_exec_kubeconfig)
    with tempfile.NamedTemporaryFile() as temp_file:
        shutil.copy(kube_config_file, temp_file.name)
        with oc.api_server(api_server, kubeconfig_path=temp_file.name):
            try:
                oc.login(username, password)
                method()
                return True
            except Exception as ex:
                logging.debug(
                    f"Failed running command as user {username} with password {password}: {ex}"
                )
                return False


def install_operator_step(
    name,
    channel,
    source,
    version,
    cleanup_function,
    namespace="openshift-operators",
    pre_cleanup_function=None,
):
    if not oc.selector(f"ns/{namespace}").objects():
        # create operator namespace
        oc.create(
            [
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {
                        "name": namespace,
                    },
                }
            ]
        )
    with oc.project(namespace):
        if not oc.selector("operatorgroup").objects():
            # create operator group
            if namespace not in ("openshift-operators", "openshift-operators-redhat"):
                # single namespace install mode
                oc.create(
                    [
                        {
                            "apiVersion": "operators.coreos.com/v1",
                            "kind": "OperatorGroup",
                            "metadata": {
                                "name": f"{namespace}-operators",
                                "namespace": namespace,
                            },
                            "spec": {"targetNamespaces": [namespace]},
                        }
                    ]
                )
            else:
                oc.create(
                    [
                        {
                            "apiVersion": "operators.coreos.com/v1",
                            "kind": "OperatorGroup",
                            "metadata": {
                                "name": f"{namespace}-operators",
                                "namespace": namespace,
                            },
                        }
                    ]
                )
    # Check for operator
    with oc.project("openshift-marketplace"):
        package = oc.selector("packagemanifests", labels={"catalog": source}).narrow(
            lambda pkg: pkg.model.metadata.name == name
        )
        if package.objects():
            # You can get multiple packagemanifests with the same name but different catalog,
            # which mess up with the API and returns a random manifest with that name instead.
            # Only solution I have is to request the API until I get the object I'm looking for.
            while pkg := package.object():
                if pkg.model.metadata.labels.catalog == source:
                    break

            pkg_channels = pkg.model.status.channels
            desired_csv = None
            for pkg_channel in pkg_channels:
                if (
                    pkg_channel.name == channel
                    and f"v{pkg_channel.currentCSVDesc.version}" == version
                ):
                    desired_csv = pkg_channel.currentCSV
            if not desired_csv:
                raise Exception(
                    f"Operator version {version} in channel {channel} from catalog {source} not found."
                )
        else:
            raise Exception(f"Operator {name} not found.")

    with oc.project(namespace):
        subscription = oc.selector(f"subscription/{name}")
        if subscription.objects():
            if subscription.object().model.status.installedCSV == desired_csv:
                logging.debug(f"operator {name} is already at version {version}")
                return
            logging.debug(
                f"found {subscription.object().model.status.installedCSV}, we wanted {version}, uninstalling"
            )
            remove_operator_step(
                name,
                cleanup_function,
                namespace=namespace,
                pre_cleanup_function=pre_cleanup_function,
            )

    with oc.project(namespace):
        with Step(f"Installing {name}"):
            oc.create(
                [
                    {
                        "apiVersion": "operators.coreos.com/v1alpha1",
                        "kind": "Subscription",
                        "metadata": {
                            "name": name,
                            "namespace": namespace,
                        },
                        "spec": {
                            "channel": channel,
                            "installPlanApproval": "Manual",
                            "name": name,
                            "source": source,
                            "sourceNamespace": "openshift-marketplace",
                            "startingCSV": desired_csv,
                        },
                    },
                ]
            )

            logging.debug("Waiting for install plan name")
            installplan_name = utils.wait_until(
                lambda: oc.selector(f"subscription/{name}")
                .object()
                .model.status.installplan.name,
                5,
                datetime.timedelta(minutes=5),
            )
            logging.debug(f"Install plan name is {installplan_name}")

            def approve_and_wait_install_plan():
                installplan = oc.selector(f"installplan/{installplan_name}").object()
                if not installplan.model.spec.approved:
                    logging.debug("Plan not approved, approving")
                    installplan.model.spec.approved = True
                    installplan.replace()
                phase = (
                    oc.selector(f"installplan/{installplan_name}")
                    .object()
                    .model.status.phase
                )
                assert phase != "Failed", "Install plan failed"
                if phase != "Complete":
                    logging.debug(f"Install plan phase is {phase}, waiting")
                    return False
                return True

            logging.debug("Waiting for install plan")
            utils.wait_until(
                approve_and_wait_install_plan, 5, datetime.timedelta(minutes=5)
            )
            logging.debug("Waiting for all CSVs to succeed")
            utils.wait_until(all_csvs_succeeded, 5, datetime.timedelta(minutes=5))


def all_csvs_succeeded():
    for csv in oc.selector("csv").objects():
        phase = csv.model.status.phase
        if phase != "Succeeded":
            name = csv.model.metadata.name
            logging.debug(f"CSV {name} in phase {phase}")
            return False
    return True


def web_terminal_cleanup_step():
    with Step("Removing web-terminal extra resources"):
        # https://access.redhat.com/documentation/en-us/openshift_container_platform/4.11/html/web_console/odc-about-web-terminal#odc-uninstalling-web-terminal_odc-about-web-terminal
        if oc.selector(
            "customresourcedefinitions.apiextensions.k8s.io/devworkspaces.workspace.devfile.io"
        ).objects():
            logging.debug("removing devworkspaces")
            try:
                oc.selector(
                    "devworkspaces.workspace.devfile.io",
                    all_namespaces=True,
                    labels={"console.openshift.io/terminal": True},
                ).delete()
            except Exception as e:
                logging.error(
                    "Error removing devworkspaces.workspace.devfile.io resources. This seems to happen sometimes %s",
                    e,
                )
        if oc.selector(
            "customresourcedefinitions.apiextensions.k8s.io/devworkspacetemplates.workspace.devfile.io"
        ).objects():
            logging.debug("Removing devworkspacetemplates")
            oc.selector(
                "devworkspacetemplates.workspace.devfile.io",
                all_namespaces=True,
                labels={"console.openshift.io/terminal": True},
            ).delete()
        # this is the same as a previous step, without a label filter...
        if oc.selector(
            "customresourcedefinitions.apiextensions.k8s.io/devworkspaces.workspace.devfile.io"
        ).objects():
            logging.debug("removing devworkspaces")
            try:
                oc.selector(
                    "devworkspaces.workspace.devfile.io", all_namespaces=True
                ).delete()
            except Exception as e:
                logging.error(
                    "Error removing devworkspaces.workspace.devfile.io resources. This seems to happen sometimes %s",
                    e,
                )
        if oc.selector(
            "customresourcedefinitions.apiextensions.k8s.io/devworkspaceroutings.controller.devfile.io"
        ).objects():
            logging.debug("removing devworkspaceroutings")
            oc.selector(
                "devworkspaceroutings.controller.devfile.io", all_namespaces=True
            ).delete()

        crds = [
            "devworkspaceroutings.controller.devfile.io",
            "devworkspaces.workspace.devfile.io",
            "devworkspacetemplates.workspace.devfile.io",
            "devworkspaceoperatorconfigs.controller.devfile.io",
        ]
        for crd in crds:
            logging.debug(f"Removing crd {crd}")
            # note, those are sometimes left over. I suppose that is what causes
            # the above crd removals to fail :(
            oc.selector(
                f"customresourcedefinitions.apiextensions.k8s.io/{crd}"
            ).delete()

        with oc.project("openshift-operators"):
            logging.debug("Removing webhook server")
            oc.selector("deployment/devworkspace-webhook-server").delete()

        logging.debug("Removing mutating web hook configurations")
        oc.selector("mutatingwebhookconfigurations/controller.devfile.io").delete()
        logging.debug("Removing validating web hook configurations")
        oc.selector("validatingwebhookconfigurations/controller.devfile.io").delete()

        with oc.project("openshift-operators"):
            logging.debug("Removing components of devworkspace operator")
            oc.selector(
                "all",
                labels={
                    "app.kubernetes.io/part-of": "devworkspace-operator",
                    "app.kubernetes.io/name": "devworkspace-webhook-server",
                },
            ).delete()
            logging.debug("Removing service account")
            oc.selector("serviceaccounts/devworkspace-webhook-server").delete()
            logging.debug("Removing config map")
            oc.selector("configmap/devworkspace-controller").delete()

        logging.debug("removing cluster role")
        oc.selector("clusterrole/devworkspace-webhook-server").delete()
        logging.debug("removing cluster binding")
        oc.selector("clusterrolebinding/devworkspace-webhook-server").delete()

    remove_operator_step(
        "devworkspace-operator-fast-gls-catalog-redhat-openshift-marketplace",
        lambda: None,
    )


def remove_operator_step(
    name, cleanup_function, namespace="openshift-operators", pre_cleanup_function=None
):
    with Step(f"Removing {name}"):
        with oc.project(namespace):
            if oc.selector(f"subscription/{name}").objects():
                if pre_cleanup_function:
                    pre_cleanup_function()
                logging.debug(f"Removing subscription for {name}")
                subscription = oc.selector(f"subscription/{name}")
                csv = subscription.object().model.status.installedCSV
                subscription.delete()
                if oc.selector(f"csv/{csv}").objects():
                    logging.debug(f"Removing csv {csv}")
                    oc.selector(f"csv/{csv}").object().delete()
            else:
                logging.debug(
                    f"Subscription for {name} not found, so no need to remove"
                )

    cleanup_function()


def clean_install_plans_step(operator_name):
    with Step(f"Cleaning up {operator_name} install plans"):
        with oc.project("openshift-operators"):
            for install_plan in oc.selector("installplan").objects():
                if any(
                    [
                        csv_name.startswith(f"{operator_name}.")
                        for csv_name in install_plan.model.spec.clusterServiceVersionNames
                    ]
                ):
                    install_plan.delete()


def remove_operator_crs(namespace, csv):
    """Be careful with this. What happens if two operators share a CRD?"""
    with oc.project(namespace):
        for crd in csv.model.spec.customresourcedefinitions.owned:
            resources = oc.selector(crd.name)
            logging.debug(
                "removing %s instances of %s", len(resources.objects()), crd.name
            )
            resources.delete()


def remove_argocd_apps():
    if not oc.selector("crd/applications.argoproj.io").objects():
        # ArgoCD's CR is not present
        return
    # delete all apps, forcing a cascade delete. this can remove an operator cleanly
    for app in oc.selector("app", all_namespaces=True).objects():
        app.patch(
            {"metadata": {"finalizers": ["resources-finalizer.argocd.argoproj.io"]}},
            strategy="merge",
        )
        app.delete()


def argocd_cleanup_function():
    remove_argocd_apps()
    if oc.selector("crd/gitopsservices.pipelines.openshift.io").objects():
        oc.selector("gitopsservice").delete()
    if oc.selector("crd/argocds.argoproj.io").objects():
        oc.selector("argocd").delete()
    oc.selector("ns/openshift-gitops").delete()
    oc.selector("ns/openshift-gitops-operator").delete()


def argocd_precleanup_function():
    pass


def install_argocd_operator_step():
    install_operator_step(
        "openshift-gitops-operator",
        "latest",
        "gls-catalog-cs",
        "v1.10.1",
        cleanup_function=argocd_cleanup_function,
        pre_cleanup_function=argocd_precleanup_function,
    )


def remove_argocd_operator_step():
    remove_operator_step(
        "openshift-gitops-operator",
        cleanup_function=argocd_cleanup_function,
        pre_cleanup_function=argocd_precleanup_function,
    )


def compliance_operator_precleanup_function():
    namespace = "openshift-compliance"

    with oc.project(namespace):
        csvs = (
            oc.selector("csv")
            .narrow(
                lambda csv: csv.model.metadata.name.startswith("compliance-operator")
            )
            .objects()
        )
        if csvs:
            with Step(
                "Removing operator custom resources (this can take about three minutes to complete)"
            ):
                remove_operator_crs(namespace, csvs[0])


def remove_compliance_operator():
    namespace = "openshift-compliance"

    with oc.project("openshift-compliance"):
        csvs = oc.selector("csv/compliance-operator.v1.3.1").objects()
        assert len(csvs) < 2, f"Found {len(csvs)} compliance operator csvs"
        if len(csvs) > 0:
            csv = csvs[0]
            crd_names = [
                crd.name for crd in csv.model.spec.customresourcedefinitions.owned
            ]
        else:
            crd_names = []

        def cleanup():
            oc.selector(f"ns/{namespace}").delete()
            for crd_name in crd_names:
                oc.selector(f"crd/{crd_name}").delete()

        remove_operator_step(
            name="compliance-operator",
            namespace=namespace,
            cleanup_function=cleanup,
            pre_cleanup_function=compliance_operator_precleanup_function,
        )


def service_exists(
    project: str, svc_name: str, annotations: Dict = None, ports: Dict = None
) -> bool:
    def _annotations_exist(apiobj) -> bool:
        return apiobj.model.metadata.annotations.can_match(annotations)

    def _ports_exist(apiobj) -> bool:
        return apiobj.model.spec.ports.can_match(ports)

    with oc.project(project):
        selector = oc.selector(f"service/{svc_name}")

        if annotations is not None:
            selector = selector.narrow(_annotations_exist)

        if ports is not None:
            selector = selector.narrow(_ports_exist)

        return len(selector.objects()) > 0


def deployment_exists(project, deployment) -> bool:
    with oc.project(project):
        return oc.selector(f"deployment/{deployment}").count_existing() == 1


def is_deployment_available(project, deployment) -> int:
    with oc.project(project):
        depl = oc.selector(f"deployment/{deployment}").object()
        status = depl.model.status
        return status.conditions.can_match({"type": "Available", "status": "True"})


def deployment_container_exists(
    project: str, deployment: str, container_name: str, expected_env_vars: Dict = None
) -> bool:
    def _with_env_vars(container):
        for name, value in expected_env_vars.items():
            if not container.env.can_match({"name": name, "value": value}):
                return False
        return True

    def _select_container(apiobj) -> bool:
        select = filter(
            lambda c: c.name == container_name,
            apiobj.model.spec.template.spec.containers,
        )

        if expected_env_vars is not None:
            select = filter(_with_env_vars, select)

        return len(list(select)) > 0

    with oc.project(project):
        selector = oc.selector(f"deployment/{deployment}").narrow(_select_container)
        return len(selector.objects()) > 0


def run_pod_command(
    project, labels: Dict, command, raise_exception: bool = True
) -> Tuple[str, bool]:
    with oc.project(project):
        pod = oc.selector("pod", labels=labels).object()
        result = pod.execute(cmd_to_exec=command, auto_raise=raise_exception)
        return result.out(), result.status() == 0


def run_oc_command(
    subcommand: str, arguments: List[str], raise_exception=True
) -> Tuple[str, bool]:
    result = oc.invoke(
        verb=subcommand,
        cmd_args=arguments,
        auto_raise=raise_exception,
    )
    return result.out(), result.status() == 0


def connect_olm(new_pull_secret):
    with oc.project("openshift-config"):
        pull_secret = oc.selector("secret/pull-secret").object()
        docker_config_json = json.loads(
            base64.b64decode(pull_secret.model.data[".dockerconfigjson"])
        )
        docker_config_json["auths"].update(new_pull_secret["auths"])
        pull_secret.model.data[".dockerconfigjson"] = base64.b64encode(
            json.dumps(docker_config_json).encode("utf8")
        ).decode("utf8")
        pull_secret.apply()

    oh = oc.selector("operatorhub/cluster").object()
    oh.model.spec.disableAllDefaultSources = False
    oh.apply()

    with oc.project("openshift-operator-lifecycle-manager"):
        oc.selector("pod").delete()


def connect_olm_main():
    from labs.activities import Lab

    Lab()

    print(
        "go to https://console.redhat.com/openshift/install/pull-secret and copy the pull secret"
    )
    new_pull_secret_raw = input("paste copied pull secret> ")
    new_pull_secret = json.loads(new_pull_secret_raw)
    connect_olm(new_pull_secret)


def disconnect_olm():
    with oc.project("openshift-config"):
        pull_secret = oc.selector("secret/pull-secret").object()
        docker_config_json = json.loads(
            base64.b64decode(pull_secret.model.data[".dockerconfigjson"])
        )
        for registry in [
            "cloud.openshift.com",
            "quay.io",
            "registry.connect.redhat.com",
            "registry.redhat.io",
        ]:
            docker_config_json["auths"].pop(registry, 0)
        pull_secret.model.data[".dockerconfigjson"] = base64.b64encode(
            json.dumps(docker_config_json).encode("utf8")
        ).decode("utf8")
        pull_secret.apply()

    oh = oc.selector("operatorhub/cluster").object()
    oh.model.spec.disableAllDefaultSources = True
    oh.apply()

    with oc.project("openshift-operator-lifecycle-manager"):
        oc.selector("pod").delete()


def disconnect_olm_main():
    from labs.activities import Lab

    Lab()

    disconnect_olm()


def login_to_registries():
    subprocess.run(
        [
            "ssh",
            "registry.ocp4.example.com",
            "podman",
            "login",
            "registry.ocp4.example.com:8443",
            "--tls-verify=false",
            "-u",
            "developer",
            "-p",
            "developer",
        ],
        check=True,
    )
    print("if prompted, input your customer portal credentials")
    subprocess.run(
        [
            "ssh",
            "-t",
            "registry.ocp4.example.com",
            "podman",
            "login",
            "registry.redhat.io",
        ],
        check=True,
    )


def registry_mirror():
    print(
        "ssh to student@registry.ocp4.example.com, then sudo, and edit "
        "/local/registry/mirror/imageset-config.yaml to change the "
        "mirror definition"
    )
    login_to_registries()

    subprocess.run(
        ["ssh", "registry.ocp4.example.com", "mkdir", "-p", "/home/student/.local/bin"],
        check=True,
    )
    subprocess.run(
        [
            "ssh",
            "registry.ocp4.example.com",
            "tee",
            "/home/student/.local/bin/oc-mirror-wrapper",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        input="""
#!/bin/sh

# this script must be run as root!

cd /local/registry/mirror
XDG_RUNTIME_DIR=/run/user/1000 oc-mirror \
        --config imageset-config.yaml \
        docker://registry.ocp4.example.com:8443 \
        --dest-skip-tls --continue-on-error
tar -czvf /tmp/mirror-results.tar.gz -C $(ls -d oc-mirror-workspace/results-* | tail -1) .
""".lstrip().encode(
            "utf8"
        ),
    )
    subprocess.run(
        [
            "ssh",
            "registry.ocp4.example.com",
            "chmod",
            "+x",
            "/home/student/.local/bin/oc-mirror-wrapper",
        ],
        check=True,
    )

    print(
        "you'll be prompted with the password for student@registry.ocp4.example.com (same as workstation)"
    )
    subprocess.run(
        [
            "ssh",
            "-t",
            "registry.ocp4.example.com",
            "sudo",
            "/home/student/.local/bin/oc-mirror-wrapper",
        ],
        check=False,
    )
    print(
        "the previous command probably printed a lot of errors deleting manifests,"
        "but after that it should render catalog images, write some stuff, "
        "and print that some errors happened"
    )
    input("if that looks good, press enter to continue, ctrl+c to abort")

    with tempfile.TemporaryDirectory() as tempdir:
        subprocess.run(
            "ssh registry.ocp4.example.com cat /tmp/mirror-results.tar.gz | tar -xzv",
            shell=True,
            cwd=tempdir,
            check=True,
        )
        subprocess.run(
            ["/usr/local/bin/oc", "apply", "-f", tempdir],
            check=True,
            env={"KUBECONFIG": os.path.expanduser("~/.auth/ocp4-kubeconfig")},
        )

    with oc.project("openshift-marketplace"):
        # these are generated by oc mirror, but the lab environment has "copies" gls-catalog-*
        oc.selector("catalogsource/community-operator-index").delete()
        oc.selector("catalogsource/redhat-operator-index").delete()
        # force restart
        oc.selector("pod").delete()

    print(
        "openshift-marketplace pods deleted. operatorhub might take a minute to be available again."
    )


def registry_mirror_main():
    from labs.activities import Lab

    Lab()

    registry_mirror()


def mirror_image(image: str):
    # see:
    # https://github.com/RedHatTraining/dle.ocp/blob/62a94317339e489eefa807834bc3fcd7900c7088/roles/configure_registry/templates/oc-mirror-tp.sh.j2
    # https://github.com/RedHatTraining/dle.ocp/blob/62a94317339e489eefa807834bc3fcd7900c7088/roles/configure_registry/templates/oc-mirror-ga.sh.j2
    KNOWN_REGISTRIES = [
        "registry.connect.redhat.com",
        "registry.redhat.io",
        "registry.access.redhat.com",
        "quay.io",
    ]

    target_image = None

    for known_registry in KNOWN_REGISTRIES:
        if known_registry in image:
            target_image = image.replace(
                known_registry, "registry.ocp4.example.com:8443"
            )
            break

    assert (
        target_image
    ), f"image {image} not one of the known registries {KNOWN_REGISTRIES}"

    subprocess.run(
        [
            "ssh",
            "registry.ocp4.example.com",
            "oc",
            "image",
            "mirror",
            "--insecure=true",
            image,
            target_image,
        ],
        check=True,
    )


def mirror_images_main():
    from labs.activities import Lab

    Lab()

    login_to_registries()

    for image in sys.argv[1:]:
        mirror_image(image)


@contextlib.contextmanager
def oc_proxy():
    PROXY_ADDRESS = "http://localhost:8001"

    with subprocess.Popen(
        ["oc", "proxy", f"--kubeconfig={oc.context.default_kubeconfig_path}"]
    ) as p:
        try:
            while True:
                try:
                    requests.get(f"{PROXY_ADDRESS}/api/v1/").json()
                    break
                except Exception:
                    pass
            yield PROXY_ADDRESS
        finally:
            p.terminate()


def delete_project_disabling_finalizers(project):
    with oc_proxy() as proxy:
        p = oc.selector(f"ns/{project}").object()
        p.model.spec.finalizers = []
        r = requests.put(
            f"{proxy}/api/v1/namespaces/{project}/finalize",
            data=p.as_json(),
        )
        assert r.status_code == 200


def delete_projects_disabling_finalizers_main():
    from labs.activities import Lab

    Lab()

    for project in sys.argv[1:]:
        delete_project_disabling_finalizers(project)


def _binding_exists(
    role_name,
    role_kind,
    subject_name,
    subject_kind,
    subject_namespace=None,
    binding_type="rolebinding",
):
    bindings = oc.selector(binding_type)
    return any(
        _binding_matches_role(binding, role_kind, role_name)
        and _binding_matches_subject(
            binding, subject_kind, subject_name, subject_namespace
        )
        for binding in bindings.objects()
    )


def rolebinding_exists(
    role_name,
    role_kind,
    subject_name,
    subject_kind,
    binding_namespace,
    subject_namespace=None,
):
    with oc.project(binding_namespace):
        return _binding_exists(
            role_name=role_name,
            role_kind=role_kind,
            subject_name=subject_name,
            subject_kind=subject_kind,
            subject_namespace=subject_namespace,
            binding_type="rolebinding",
        )


def clusterrolebinding_exists(
    role_name, role_kind, subject_name, subject_kind, subject_namespace=None
):
    return _binding_exists(
        role_name,
        role_kind,
        subject_name,
        subject_kind,
        subject_namespace,
        binding_type="clusterrolebinding",
    )


def _binding_matches_role(binding, role_kind, role_name):
    role_ref = binding.model.roleRef
    return role_ref.kind == role_kind and role_ref.name == role_name


def _binding_matches_subject(binding, kind, name: str, namespace: str = None) -> bool:
    return any(
        subject.kind == kind
        and subject.name == name
        and (namespace is None or namespace == subject.namespace)
        for subject in binding.model.subjects
    )


def restore_project_template_step():
    project_config = oc.selector("projects.config.openshift.io/cluster").object()
    if "projectRequestTemplate" in project_config.model.spec:
        with Step(
            "Restoring project template configuration. This can take a few minutes to complete."
        ):
            apiserver_generation = get_apiserver_generation()
            # this cannot be done by modifying the model (!)
            oc.invoke(
                "patch",
                [
                    "projects.config.openshift.io/cluster",
                    "--type=json",
                    '--patch=[{"op": "remove", "path": "/spec/projectRequestTemplate"}]',
                ],
            )
            utils.wait_until(
                lambda: get_apiserver_generation() > apiserver_generation,
                5,
                datetime.timedelta(seconds=120),
            )
            utils.wait_until(is_apiserver_available, 5, datetime.timedelta(seconds=240))


def get_apiserver_generation():
    with oc.project("openshift-apiserver"):
        return oc.selector("deployment").object().model.status.observedGeneration


def is_apiserver_available():
    with oc.project("openshift-apiserver"):
        status = oc.selector("deployment").object().model.status
        return status.availableReplicas == status.replicas


def project_exists(project_name, labels: Dict = None) -> bool:
    selector = oc.selector(f"project/{project_name}")

    def _with_labels(apiobj):
        return apiobj.model.metadata.labels.can_match(labels)

    if labels is not None:
        selector = selector.narrow(_with_labels)

    return len(selector.objects()) > 0
