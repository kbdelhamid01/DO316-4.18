import base64
import datetime
import os
import subprocess
import logging
from typing import Dict, List, Callable

import openshift as oc
from labs.common.tasks import task, TaskFailure, TaskSuccess
from openshift import APIObject
import yaml

from do0008l.common import utils
from do0008l.common.ocp import ocp_funcs
from do0008l.common.ocp.ocp_funcs import (
    clusterrolebinding_exists,
    rolebinding_exists,
    project_exists,
)


@task
def create_project(name: str):
    if oc.selector(f"project/{name}").count_existing() > 0:
        return TaskFailure(msgs=[f"Project {name} already exists"])
    oc.new_project(name)
    return TaskSuccess()


@task
def create_project_if_not_exist(name: str):
    oc.new_project(name=name, ok_if_exists=True)
    return TaskSuccess()


@task
def delete_project(name):
    oc.delete_project(name)
    return TaskSuccess(msgs=[f"Project {name} deleted"])


@task
def delete_project_if_exists(name):
    oc.selector(f"ns/{name}").delete()


@task
def remove_cluster_admin_role():
    bindings = oc.selector("clusterrolebinding")
    for binding in bindings.objects():
        if binding.model.metadata.name.startswith("cluster-admin"):
            if _binding_subject_matches_kind_and_name(
                binding, "User", "cluster-admin:new_admin"
            ):
                name = binding.model.metadata.name
                oc.selector(f"clusterrolebinding/{name}").delete()


def _binding_subject_matches_kind_and_name(binding, kind, name: str) -> bool:
    first_subject = binding.model.subjects[0]
    return first_subject.kind == kind and first_subject.name == name


@task
def remove_role_from_group(group, role):
    if clusterrolebinding_exists(role, "ClusterRole", group, "Group"):
        oc.selector(f"clusterrolebinding/{role}").delete()


@task
def verify_cluster_uses_HTPasswd():
    cluster_oauth = oc.selector("oauth/cluster").object()
    for idp in cluster_oauth.model.spec.identityProviders:
        if idp.type == "HTPasswd":
            return TaskSuccess()
    return TaskFailure(msgs=["Cluster does not use HTPasswd identity provider"])


@task
def verify_user_not_in_HTPasswd_secret(user):
    with oc.project("openshift-config"):
        secret = oc.selector("secret/auth-review").object()
        secret_base64_string = secret.model.data.htpasswd
        secret_base64_bytes = secret_base64_string.encode("ascii")
        secret_string_bytes = base64.b64decode(secret_base64_bytes)
        secret_string = secret_string_bytes.decode("ascii")
        if user not in secret_string:
            return TaskSuccess()
        else:
            return TaskFailure()


@task
def verify_user_login(username, password):
    if ocp_funcs.try_login(username, password):
        return TaskSuccess()
    else:
        return TaskFailure(
            msgs=[
                f"Login unsuccessful with username {username} and {password} password"
            ]
        )


@task
def verify_clusterrolebinding_for_user_with_cluster_role(user, role):
    return _verify_clusterrole_clusterrolebinding_exists(role, user, "User")


@task
def verify_clusterrolebinding_for_serviceaccount_with_cluster_role(
    subject_namespace, service_account, role
):
    return _verify_clusterrole_clusterrolebinding_exists(
        role, service_account, "ServiceAccount", subject_namespace
    )


@task
def verify_rolebinding_for_serviceaccount_with_cluster_role(
    subject_namespace, service_account, role, binding_namespace
):
    if rolebinding_exists(
        binding_namespace=binding_namespace,
        role_name=role,
        role_kind="ClusterRole",
        subject_name=service_account,
        subject_kind="ServiceAccount",
        subject_namespace=subject_namespace,
    ):
        return TaskSuccess()
    return TaskFailure()


@task
def verify_clusterrolebinding_for_group_with_cluster_role(group, role):
    return _verify_clusterrole_clusterrolebinding_exists(
        role=role, subject_name=group, subject_kind="Group"
    )


def _verify_clusterrole_clusterrolebinding_exists(
    role, subject_name, subject_kind, subject_namespace=None
):
    if clusterrolebinding_exists(
        role_name=role,
        role_kind="ClusterRole",
        subject_name=subject_name,
        subject_kind=subject_kind,
        subject_namespace=subject_namespace,
    ):
        return TaskSuccess()
    return TaskFailure()


def _verify_clusterrole_rolebinding_exists(
    role, subject_name, subject_kind, subject_namespace=None
):
    if rolebinding_exists(
        role_name=role,
        role_kind="ClusterRole",
        subject_name=subject_name,
        subject_kind=subject_kind,
        subject_namespace=subject_namespace,
    ):
        return TaskSuccess()
    return TaskFailure()


@task
def verify_clusterrolebinding_for_group_with_cluster_role_not_exists(group, role):
    if not clusterrolebinding_exists(role, "ClusterRole", group, "Group"):
        return TaskSuccess()
    return TaskFailure()


@task
def restore_selfprovisioner_clusterrole():
    oc.apply(
        [
            {
                "apiVersion": "rbac.authorization.k8s.io/v1",
                "kind": "ClusterRoleBinding",
                "metadata": {
                    "annotations": {
                        "rbac.authorization.kubernetes.io/autoupdate": "true"
                    },
                    "name": "self-provisioners",
                },
                "roleRef": {
                    "apiGroup": "rbac.authorization.k8s.io",
                    "kind": "ClusterRole",
                    "name": "self-provisioner",
                },
                "subjects": [
                    {
                        "apiGroup": "rbac.authorization.k8s.io",
                        "kind": "Group",
                        "name": "system:authenticated:oauth",
                    }
                ],
            }
        ]
    )
    return TaskSuccess()


@task
def group_exists(group_name):
    groups = oc.selector(f"group/{group_name}").objects()
    return (
        TaskSuccess()
        if len(groups) == 1
        else TaskFailure(f"Group {group_name} does not exist")
    )


@task
def verify_user_exists_in_group(user, group_name):
    groups = oc.selector(f"group/{group_name}").objects()
    if len(groups) != 1:
        return TaskFailure(f"Group {group_name} does not exist")

    group = groups[0]
    if group.model.users and user in group.model.users:
        return TaskSuccess()
    else:
        return TaskFailure(f"User {user} not found in {group_name}")


@task
def verify_project_exists(project_name, labels=None):
    exists = project_exists(project_name=project_name, labels=labels)
    return TaskSuccess() if exists else TaskFailure()


@task
def remove_all_HTPasswd_secrets():
    cluster_oauth = oc.selector("oauth/cluster").object()
    secrets = [
        idp.htpasswd.fileData.name
        for idp in cluster_oauth.model.spec.identityProviders
        if idp.kind == "HTPasswd"
    ]
    with oc.project("openshift-config"):
        for name in secrets:
            oc.selector(f"secret/{name}").delete()


@task
def remove_group(group):
    oc.selector(f"group/{group}").delete()


@task
def remove_all_users():
    oc.selector("users").delete(cmd_args="--all")


@task
def remove_all_identity():
    oc.selector("identity").delete(cmd_args="--all")


@task
def remove_authentication_pods():
    with oc.project("openshift-authentication"):
        oc.selector("pods").delete(cmd_args="--all")


@task
def waiting_for_authentication_to_work():
    utils.wait_until(ocp_funcs.is_authentication_up, 5, datetime.timedelta(minutes=7))


@task
def apply_lab_manifest(lab_name, file_name):
    resource_file_path = _get_resource_path(lab_name, file_name)
    if _consume_api_object(resource_file_path, lambda x: oc.apply(x)):
        return TaskSuccess()
    return TaskFailure()


@task
def delete_lab_manifest(lab_name, file_name):
    resource_file_path = _get_resource_path(lab_name, file_name)
    if _consume_api_object(resource_file_path, lambda x: oc.delete(x)):
        return TaskSuccess()
    return TaskFailure()


@task
def replace_lab_manifest(lab_name, file_name):
    resource_file_path = _get_resource_path(lab_name, file_name)
    if _consume_api_object(resource_file_path, lambda x: oc.replace(x)):
        return TaskSuccess()
    return TaskFailure()


def _get_resource_path(lab_name, file_name):
    file_path = os.path.join(utils.get_packaged_materials_dir(), "labs", lab_name)
    return os.path.join(file_path, file_name)


def _consume_api_object(
    resource_file_path, method: Callable[[APIObject], None]
) -> bool:
    success = True
    with open(resource_file_path) as resource_file:
        resource = APIObject(None, resource_file.read())
        try:
            method(resource)
        except Exception as ex:
            logging.error(f"Error consuming {resource_file_path}: {ex}")
            success = False
        finally:
            return success


@task
def ocp_apply_resources(lab_name: str):
    """
    Task to apply YAML resources in the materials/labs/<lab-name>/lab-start dir
    """
    start_manifests = _get_lab_start_manifest_dir(lab_name)

    with oc.project(lab_name):
        for yaml_resource in sorted(os.listdir(start_manifests)):
            resource_path = os.path.join(start_manifests, yaml_resource)
            _consume_api_object(resource_path, lambda x: oc.apply(x))
            # TODO: we could add name of the resource applied
            #  to the TaskSuccess messages

    return TaskSuccess()


@task
def ocp_apply_yaml(lab_name: str):
    """
    Task to apply YAML resources in the materials/labs/<lab-name>/lab-start dir
    """
    start_manifests = _get_lab_start_manifest_dir(lab_name)

    with oc.project(lab_name):
        for yaml_resource in sorted(os.listdir(start_manifests)):
            resource_path = os.path.join(start_manifests, yaml_resource)
            with open(resource_path) as res:
                for obj in yaml.safe_load_all(res):
                    oc.apply(obj)

    return TaskSuccess()


@task
def ocp_delete_yaml(lab_name: str):
    """
    Task to delete YAML resources in the materials/labs/<lab-name>/lab-start dir
    """
    start_manifests = _get_lab_start_manifest_dir(lab_name)

    with oc.project(lab_name):
        for yaml_resource in sorted(os.listdir(start_manifests)):
            resource_path = os.path.join(start_manifests, yaml_resource)
            with open(resource_path) as res:
                for obj in yaml.safe_load_all(res):
                    oc.delete(obj, ignore_not_found=True)

    return TaskSuccess()


@task
def add_user_to_idm(user: str):
    renew_kerberos_ticket()
    result = find_idm_user(user)
    if result.returncode == 1:
        p1 = subprocess.Popen(["echo", "redhat"], stdout=subprocess.PIPE)
        p2 = subprocess.run(
            [
                "sudo",
                "-u",
                "student",
                "ssh",
                "idm.ocp4.example.com",
                "ipa",
                "user-add",
                user,
                "--first",
                user,
                "--last",
                user,
                "--password",
            ],
            stdin=p1.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        logging.debug("Adding user to idm; stdout %s stderr %s", p2.stdout, p2.stderr)


@task
def delete_user_from_idm(user: str):
    renew_kerberos_ticket()
    result = find_idm_user(user)
    if result.returncode == 0:
        p1 = subprocess.Popen(["echo", "redhat"], stdout=subprocess.PIPE)
        p2 = subprocess.run(
            [
                "sudo",
                "-u",
                "student",
                "ssh",
                "idm.ocp4.example.com",
                "ipa",
                "user-del",
                user,
            ],
            stdin=p1.stdout,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        logging.debug(
            "Deleting user from idm; stdout %s stderr %s", p2.stdout, p2.stderr
        )


def find_idm_user(user):
    return subprocess.run(
        [
            "sudo",
            "-u",
            "student",
            "ssh",
            "idm.ocp4.example.com",
            "ipa",
            "user-find",
            user,
        ],
        stdout=subprocess.DEVNULL,
    )


def renew_kerberos_ticket():
    p1 = subprocess.Popen(["echo", "redhatocp"], stdout=subprocess.PIPE)
    p2 = subprocess.run(
        ["sudo", "-u", "student", "ssh", "idm.ocp4.example.com", "kinit", "admin"],
        stdin=p1.stdout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    logging.debug("Renew kerberos ticket; stdout %s stderr %s", p2.stdout, p2.stderr)


def _get_lab_start_manifest_dir(lab_name) -> str:
    return os.path.join(
        utils.get_packaged_materials_dir(),
        "labs",
        lab_name,
        "lab-start",
    )


@task
def check_service(project: str, service: str, annotations: Dict = None):
    if not ocp_funcs.service_exists(project=project, svc_name=service):
        return TaskFailure(msgs=[f"Service {service} does not exist"])
    if annotations and not ocp_funcs.service_exists(
        project=project, svc_name=service, annotations=annotations
    ):
        return TaskFailure(msgs=[f"Service {service} is missing needed annotations"])
    return TaskSuccess()


@task
def check_deployment_ready(project, deployment):
    if not ocp_funcs.deployment_exists(project, deployment):
        return TaskFailure(
            msgs=f"Could not find deployment {deployment} in project {project}"
        )
    if not ocp_funcs.is_deployment_available(project, deployment):
        return TaskFailure(
            msgs=f"Deployment {deployment} in project {project} is not ready"
        )
    return TaskSuccess()


@task
def check_deployment_container(
    project: str,
    deployment: str,
    container: str,
    env_vars: Dict = None,
):
    if not ocp_funcs.deployment_exists(project, deployment):
        return TaskFailure(
            msgs=f"Could not find deployment {deployment} in project {project}"
        )
    if not ocp_funcs.deployment_container_exists(
        project, deployment, container, env_vars
    ):
        return TaskFailure(
            msgs=f"The {container} container does not have the required configuration"
        )

    return TaskSuccess()


@task
def check_pod_command(
    project: str,
    pod_labels: Dict,
    command: List[str],
    condition: Callable,
    raise_exception: bool = None,
):
    output, ok = ocp_funcs.run_pod_command(
        project, pod_labels, command, raise_exception=raise_exception
    )
    if not ok:
        return TaskFailure(msgs=["Command failed"])
    elif not condition(output):
        return TaskFailure(msgs=["Command did not return expected response"])
    return TaskSuccess()


@task
def check_oc_command(
    subcommand: str,
    arguments: List[str],
    raise_exception=True,
    condition: Callable = None,
):
    output, ok = ocp_funcs.run_oc_command(
        subcommand=subcommand, arguments=arguments, raise_exception=raise_exception
    )
    # TODO this needs to be reworked. There may be a need for checking  ok == False as an expected result
    if condition and condition(output, ok):
        return TaskSuccess()
    return TaskFailure()


@task
def delete_scc_from_sa(project: str, scc: str, service_account: str):
    """
    Delete the scc from the service account since this assignment persists SA's namespace deletion
    Arguments:
        project: the project name
        scc: name of the OpenShift security context constraint
        service_account: fully qualified name of the service account.
                i.e. system:serviceaccount:_project_:_service-account_
    Returns:
        A tuple (`oc` command output,   `oc` command status)
    """
    scc_role = f"system:openshift:scc:{scc}"
    fq_service_account = f"system:serviceaccount:{project}:{service_account}"
    if clusterrolebinding_exists(
        role_name=scc_role,
        role_kind="ClusterRole",
        subject_name=service_account,
        subject_kind="ServiceAccount",
        subject_namespace=project,
    ):
        _, ok = ocp_funcs.run_oc_command(
            subcommand="adm",
            arguments=["policy", "remove-scc-from-user", scc, fq_service_account],
        )
        return TaskSuccess() if ok else TaskFailure()
    else:
        return TaskFailure()
