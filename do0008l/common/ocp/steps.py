import datetime
import logging
import string
import random
from typing import Dict, List, Callable

import openshift as oc
from labs.core import LabStep
from labs.core.task import task
from labs.ui import Step
from openshift import Selector

from do0008l.common import utils
from do0008l.common.ocp import tasks, ocp_funcs


def create_project(name: str) -> LabStep:
    return LabStep(
        label=f"Creating {name} project",
        task=tasks.create_project(name),
        fatal=False,
    )


def create_project_if_not_exist(name: str) -> LabStep:
    return LabStep(
        label=f"Creating {name} project if not exist",
        task=tasks.create_project_if_not_exist(name),
        fatal=False,
    )


def delete_project(name: str) -> LabStep:
    return LabStep(
        label=f"Deleting {name} project",
        task=tasks.delete_project(name),
        fatal=True,
    )


def delete_project_if_exists(name: str) -> LabStep:
    return LabStep(
        label=f"Removing {name} project", task=tasks.delete_project_if_exists(name)
    )


def remove_cluster_admin_role() -> LabStep:
    return LabStep(
        label="Removing cluster admin role", task=tasks.remove_cluster_admin_role()
    )


def remove_role_from_group(group, role) -> LabStep:
    return LabStep(
        label=f"Removing {role} role from {group} group",
        task=tasks.remove_role_from_group(group, role),
    )


def remove_group(name) -> LabStep:
    return LabStep(label=f"Deleting group {name}", task=tasks.remove_group(name))


def verify_cluster_uses_HTPasswd() -> LabStep:
    return LabStep(
        label="Verifying cluster uses HTPasswd",
        task=tasks.verify_cluster_uses_HTPasswd(),
    )


def verify_user_not_in_HTPasswd_secret(user) -> LabStep:
    return LabStep(
        label=f"User {user} does not exist in the HTPasswd secret",
        task=tasks.verify_user_not_in_HTPasswd_secret(user),
    )


def verify_user_login(username, password) -> LabStep:
    return LabStep(
        label=f"Verifying {username} user can login with a password of {password}",
        task=tasks.verify_user_login(username, password),
    )


def verify_project_exists(project_name, labels=None) -> LabStep:
    return LabStep(
        label=f"The {project_name} project exists"
        + ("" if not labels else f" and has the following labels: {labels}"),
        task=tasks.verify_project_exists(project_name, labels),
    )


def verify_clusterrolebinding_for_user_with_cluster_role(user, role) -> LabStep:
    return LabStep(
        label=f"The {user} user has the {role} cluster role",
        task=tasks.verify_clusterrolebinding_for_user_with_cluster_role(user, role),
    )


def verify_clusterrolebinding_for_serviceaccount_with_cluster_role(
    subject_namespace,
    service_account,
    role,
) -> LabStep:
    return LabStep(
        label=f"The {service_account} service account has the {role} cluster role",
        task=tasks.verify_clusterrolebinding_for_serviceaccount_with_cluster_role(
            subject_namespace, service_account, role
        ),
    )


def verify_rolebinding_for_serviceaccount_with_cluster_role(
    subject_namespace, service_account, role, binding_namespace
) -> LabStep:
    return LabStep(
        label=f"The {service_account} service account has the {role} cluster role in the {binding_namespace} namespace",
        task=tasks.verify_rolebinding_for_serviceaccount_with_cluster_role(
            subject_namespace=subject_namespace,
            service_account=service_account,
            role=role,
            binding_namespace=binding_namespace,
        ),
    )


def verify_clusterrolebinding_for_group_with_clusterrole(group, role):
    return LabStep(
        label=f"Verifying the {group} group has a cluster role binding with the {role} role",
        task=tasks.verify_clusterrolebinding_for_group_with_cluster_role(
            role=role, group=group
        ),
    )


def verify_clusterrolebinding_for_group_with_clusterrole_not_exists(
    group, role
) -> LabStep:
    return LabStep(
        label=f"The {role} cluster role has been removed from the {group} group",
        task=tasks.verify_clusterrolebinding_for_group_with_cluster_role_not_exists(
            group, role
        ),
    )


def restore_selfprovisioner_clusterrole() -> LabStep:
    return LabStep(
        label="Restoring project creation privileges",
        task=tasks.restore_selfprovisioner_clusterrole(),
    )


def group_exists(group):
    return LabStep(
        label=f"Verifying {group} group exists", task=tasks.group_exists(group)
    )


def verify_user_exists_in_group(user, group):
    return LabStep(
        label=f"The {group} group contains the {user} user",
        task=tasks.verify_user_exists_in_group(user, group),
    )


def remove_all_HTPasswd_secrets() -> LabStep:
    return LabStep(
        label="Removing HTPasswd secret", task=tasks.remove_all_HTPasswd_secrets()
    )


def apply_lab_manifest(lab_name: str, file_name: str) -> LabStep:
    return LabStep(
        label=f"Applying manifest file {file_name}",
        task=tasks.apply_lab_manifest(lab_name, file_name),
    )


def delete_lab_manifest(lab_name: str, file_name: str) -> LabStep:
    return LabStep(
        label=f"Deleting objects from manifest file {file_name}",
        task=tasks.delete_lab_manifest(lab_name, file_name),
    )


def remove_all_users() -> LabStep:
    return LabStep(label="Removing all users", task=tasks.remove_all_users())


def remove_all_identity() -> LabStep:
    return LabStep(label="Removing all identities", task=tasks.remove_all_identity())


def remove_authentication_pods() -> LabStep:
    return LabStep(
        label="Removing authentication pods", task=tasks.remove_authentication_pods()
    )


def waiting_for_authentication_to_work() -> LabStep:
    return LabStep(
        label="Waiting for authentication to work",
        task=tasks.waiting_for_authentication_to_work(),
    )


def replace_manifest(lab_name: str, file_name: str, label: str = None) -> LabStep:
    return LabStep(
        label=label or f"Replacing manifest file {file_name}",
        task=tasks.replace_lab_manifest(lab_name, file_name),
    )


def check_project_exists(project):
    def _task(step):
        if not oc.selector(f"ns/{project}").objects():
            step.fail()

    return LabStep(
        label=f"Project {project} exists",
        task=_task,
    )


def delete_scc_from_sa(project, scc, service_account):
    return LabStep(
        label=f"Removing {service_account} service account from {scc} SCC",
        task=tasks.delete_scc_from_sa(
            project=project, scc=scc, service_account=service_account
        ),
    )


def validate_role_binding(project, name, role, kind, subject, label=None):
    def _task(step):
        with oc.project(project):
            bindings = oc.selector(f"rolebinding/{name}")
            if not bindings.objects():
                step.add_message("Not found")
                step.fail()
                return
            binding = bindings.object().model
            if binding.roleRef.name != role:
                step.add_message(f"Binds {binding.roleRef.name} instead of {role}")
                step.fail()
            if binding.subjects[0].kind != kind:
                step.add_message(
                    f"Binds to a {binding.subjects[0].kind} instead of a {kind}"
                )
                step.fail()
            if binding.subjects[0].name != subject:
                step.add_message(
                    f"Binds to {binding.subjects[0].name} instead of {subject}"
                )
                step.fail()

    return LabStep(
        label=f"Validating {name} role binding" if label is None else label,
        task=_task,
    )


def apply_lab_manifests(lab_name: str) -> LabStep:
    return LabStep(
        label=f"Deploying lab manifests for the {lab_name} exercise",
        task=tasks.ocp_apply_resources(lab_name),
        fatal=False,
    )


def apply_lab_yaml(lab_name: str) -> LabStep:
    return LabStep(
        label=f"Deploying lab manifests for the {lab_name} exercise",
        task=tasks.ocp_apply_yaml(lab_name),
        fatal=False,
    )


def delete_lab_yaml(lab_name: str) -> LabStep:
    return LabStep(
        label=f"Deleting lab manifests for the {lab_name} exercise",
        task=tasks.ocp_delete_yaml(lab_name),
        fatal=False,
    )


def add_user_to_idm(user: str) -> LabStep:
    return LabStep(
        label=f"Creating {user} in IdM",
        task=tasks.add_user_to_idm(user),
    )


def delete_user_from_idm(user: str) -> LabStep:
    return LabStep(
        label=f"Deleting {user} in IdM",
        task=tasks.delete_user_from_idm(user),
    )


@task
def wait_cluster_task():
    # if tweaking the timeouts...
    #
    # ... ensure that you account for 3-4 minutes at the beginning of lab start
    # ... ensure you add some % (10-20%?) to the time you see in a wait
    # ... do not put much bigger times than what you observe
    logging.debug("Waiting for API to be online...")
    utils.wait_until(ocp_funcs.is_api_online, 5, datetime.timedelta(minutes=4))
    logging.debug("Waiting for router to be up...")
    utils.wait_until(ocp_funcs.is_router_up, 5, datetime.timedelta(minutes=14))
    logging.debug("Waiting for authentication to be up...")
    utils.wait_until(ocp_funcs.is_authentication_up, 5, datetime.timedelta(minutes=7))
    logging.debug("Waiting for operators to stop progressing...")
    utils.wait_until(
        lambda: not ocp_funcs.are_operators_progressing(),
        5,
        datetime.timedelta(minutes=6),
    )
    logging.debug("Waiting for machine config pools to stop updating...")
    utils.wait_until(
        lambda: not ocp_funcs.are_machine_config_pools_updating(),
        5,
        datetime.timedelta(minutes=2),
    )


def wait_cluster(fatal=True):
    return {
        "label": "Waiting for cluster",
        "task": wait_cluster_task(),
        "fatal": fatal,
    }


def wait_cluster_main():
    logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(message)s")
    oc.set_default_kubeconfig_path("/home/student/.auth/ocp4-kubeconfig")
    wait_cluster_task()(None)


HTPASSWD = {
    "htpasswd": {
        "fileData": {
            "name": "localusers",
        },
    },
    "mappingMethod": "claim",
    "name": "localusers",
    "type": "HTPasswd",
}


@task
def add_htpasswd_task():
    with oc.project("openshift-config"):
        if not oc.selector("secret/localusers").objects():
            htpasswd = "bGVhZGVyOiQyeSQwNSQvVGVLU3RwamJGaVRrQ2h6U3NCZmhlYWh3bGI1QTdvOVZkT3RFMWcvQk9ENkZNZTg4T1RXLgo="
            oc.create(
                {
                    "apiVersion": "v1",
                    "data": {
                        # leader/redhat
                        # leader:$2y$05$/TeKStpjbFiTkChzSsBfheahwlb5A7o9VdOtE1g/BOD6FMe88OTW.
                        "htpasswd": htpasswd
                    },
                    "kind": "Secret",
                    "metadata": {
                        "name": "localusers",
                        "namespace": "openshift-config",
                    },
                    "type": "Opaque",
                }
            )
    oauth = oc.selector("oauth/cluster").object()
    if len(oauth.model.spec.identityProviders) == 1:
        oauth.model.spec.identityProviders.append(HTPASSWD)
        oauth.apply()
        ocp_funcs.rollout_auth()


def add_htpasswd():
    return {
        "label": "Adding htpasswd authentication",
        "task": add_htpasswd_task(),
        "fatal": True,
    }


@task
def remove_htpasswd_task():
    with oc.project("openshift-config"):
        oc.selector("secret/localusers").delete()
    oauth = oc.selector("oauth/cluster").object()
    if len(oauth.model.spec.identityProviders) == 2:
        oauth.model.spec.identityProviders.remove(HTPASSWD)
        oauth.apply()
        ocp_funcs.rollout_auth()


def remove_htpasswd():
    return {
        "label": "Removing htpasswd authentication",
        "task": remove_htpasswd_task(),
        "fatal": True,
    }


def check_service(project: str, service: str, annotations: Dict) -> LabStep:
    return LabStep(
        label=f"Checking the {service} service annotations",
        task=tasks.check_service(project, service, annotations),
    )


def check_deployment_ready(project, deployment):
    return LabStep(
        label=f"Checking the {deployment} deployment is ready",
        task=tasks.check_deployment_ready(project, deployment),
    )


def check_deployment_container(
    project: str, deployment: str, container: str, env_vars: Dict = None
):
    return LabStep(
        label=f"Checking the {container} container definition in the {deployment} deployment",
        task=tasks.check_deployment_container(project, deployment, container, env_vars),
    )


def check_pod_command(
    project: str,
    pod_labels: Dict,
    command: List[str],
    condition: Callable,
    label: str = None,
    raise_exception: bool = None,
):
    return LabStep(
        label=label
        or f"Verifying output for the '{' '.join(command)}' command on pod labeled {pod_labels}",
        task=tasks.check_pod_command(
            project, pod_labels, command, condition, raise_exception
        ),
    )


def check_oc_command(
    label: str,
    subcommand: str,
    arguments: List[str],
    raise_exception=True,
    condition: Callable = None,
):
    return LabStep(
        label=label,
        task=tasks.check_oc_command(
            subcommand=subcommand,
            arguments=arguments,
            raise_exception=raise_exception,
            condition=condition,
        ),
    )


def delete_htpasswd_steps(lab_name) -> List[LabStep]:
    return [
        remove_cluster_admin_role(),
        remove_all_HTPasswd_secrets(),
        replace_manifest(
            label="Resetting identity provider",
            lab_name=lab_name,
            file_name="oauth.yaml",
        ),
        remove_all_users(),
        remove_all_identity(),
        remove_authentication_pods(),
        waiting_for_authentication_to_work(),
    ]


def _fail_if_not_found(selector: Selector, step: LabStep):
    if not selector.objects():
        step.add_message("Not found")
        step.fail()


def verify_resource_exists(project: str, kind_and_name: str):
    assert len(kind_and_name.split("/")) == 2
    _kind, _name = kind_and_name.split("/")

    def _task(step: LabStep):
        with oc.project(project):
            _fail_if_not_found(oc.selector(kind_and_name), step)

    return LabStep(
        label=f"Verifying {_name} {_kind} exists in {project}",
        task=_task,
    )


def delete_clusterrolebinding(name):
    binding = {
        "apiVersion": "rbac.authorization.k8s.io/v1",
        "kind": "ClusterRoleBinding",
        "metadata": {"name": f"{name}"},
    }

    def _task(step: LabStep):
        oc.delete(binding, ignore_not_found=True)

    return LabStep(
        label=f"Deleting {name} cluster role binding",
        task=_task,
    )


def verify_existing_cron_job_step(project, cron_name, schedule, service_account):
    with Step(f"Verifying {cron_name} cronjob configuration", fatal=False) as step:
        with oc.project(project):
            cron_objects = oc.selector(f"cronjob/{cron_name}").objects()
            if not len(cron_objects) > 0:
                step.add_message(f"Cron job {cron_name} not found")
                step.fail()
                return
            cronjob = cron_objects[0]
            # Verify correct timing
            if cronjob.model.spec.schedule != schedule:
                step.add_message("Cron job should run every minute")
                step.fail()

            # Verify cron has completed jobs
            job_pods = _get_job_pods(cron_name)
            if len(job_pods) == 0:
                step.add_message("Cron job has not completed jobs yet")
                step.fail()
            else:
                # Verify last job is using the service account that has the required permissions
                last_job = _get_last_job_pod(job_pods)

                if last_job.model.spec.serviceAccount != service_account:
                    step.add_message(
                        f"Cron job should create jobs with the {service_account} service account"
                    )
                    step.fail()


def _get_job_pods(cron):
    def _pods_from_lab_cronjob(apiobj) -> bool:
        job_name_label = apiobj.model.metadata.labels["job-name"]
        return bool(job_name_label) and job_name_label.startswith(cron)

    job_pods = oc.selector("pods").narrow(_pods_from_lab_cronjob).objects()
    return [] if len(job_pods) == 0 else job_pods


def _get_last_job_pod(job_pods):
    def _by_start_time(apiobj):
        return apiobj.model.status.startTime

    sorted_pods = sorted(job_pods, key=_by_start_time)
    return sorted_pods[-1]


def random_name(length: int):
    return "".join([random.choice(string.ascii_lowercase) for _ in range(length)])


def grade_project_template_step():
    project_template_name = None
    with Step("Validating project configuration", fatal=False) as step:
        project_config = (
            oc.selector("projects.config.openshift.io/cluster").object().model
        )
        if "projectRequestTemplate" not in project_config.spec:
            step.add_error(
                "Project configuration does not have the projectRequestTemplate key"
            )
        elif "name" not in project_config.spec["projectRequestTemplate"]:
            step.add_error("The projectRequestTemplate key does not have a name key")
        else:
            project_template_name = project_config.spec["projectRequestTemplate"][
                "name"
            ]

    if project_template_name:
        with Step(f"Validating the {project_template_name} template exists") as step:
            with oc.project("openshift-config"):
                if not oc.selector(f"template/{project_template_name}").objects():
                    step.add_error(
                        f"No {project_template_name} template found in the openshift-config namespace"
                    )


def grade_new_project_template_step(
    test_project_name: str,
    quota_def=None,
    limitrange_def=None,
    networkpolicy_def=None,
    project_labels: Dict = None,
):
    try:
        # We grade all the resources in one function to avoid having
        # to create and delete a project for testing each resource
        oc.new_project(test_project_name)
        if project_labels:
            grade_project_label_step(test_project_name, project_labels)
        if quota_def:
            grade_project_quota_step(test_project_name, quota_def)
        if limitrange_def:
            grade_project_limitrange_step(test_project_name, limitrange_def)
        if networkpolicy_def:
            grade_networkpolicy_step(test_project_name, networkpolicy_def)
    finally:
        oc.delete_project(test_project_name)


def grade_project_label_step(project_name, expected_labels: Dict[str, str]):
    with Step(
        f"Validating that test project {project_name} has the {expected_labels} labels",
        fatal=False,
    ) as step:
        if not ocp_funcs.project_exists(
            project_name=project_name, labels=expected_labels
        ):
            step.add_error(
                f"Project {project_name} not found or missing {expected_labels} required labels"
            )


def grade_project_quota_step(project_name, quota_def: Dict):
    with Step(
        f"Validating the quota in the {project_name} project", fatal=False
    ) as step:
        if not ocp_funcs.project_exists(project_name=project_name):
            step.add_error(f"Project {project_name} not found")
            return

        with oc.project(project_name):
            quota_name = quota_def["name"]
            objects = oc.selector(f"quota/{quota_name}").objects()
            if len(objects) != 1:
                step.add_error(
                    f"Could not find {quota_name} quota in {project_name} project"
                )
            else:
                _grade_quota_step(objects[0], quota_def, step)


def _grade_networkpolicy(network_policy, networkpolicy_def, step):
    policy_pod_selector = network_policy.model.spec.get("podSelector")
    expected_pod_selector = networkpolicy_def.get("podSelector")
    if not policy_pod_selector.can_match(expected_pod_selector):
        step.add_error(
            f"The workshop network policy should have the {expected_pod_selector} pod selector"
        )
        return

    if len(network_policy.model.spec.get("ingress")) != 1:
        step.add_error("The workshop network policy should have one ingress stanza")
        return

    ingress = network_policy.model.spec.get("ingress")[0]

    ingress_froms = ingress.get("from")
    if len(ingress_froms) == 0:
        step.add_error("The workshop network policy should have a from stanza")
        return

    expected_ingress_selectors = networkpolicy_def.get("ingress").get("from")
    if len(ingress_froms) != len(expected_ingress_selectors):
        expected_sels = len(expected_ingress_selectors)
        step.add_error(
            f"The workshop network policy should have {expected_sels} from selectors, found {len(ingress_froms)}"
        )
        return

    for expected_selector in expected_ingress_selectors:
        if not ingress_froms.can_match(expected_selector):
            step.add_error(f"Expected ingress selector not found: {expected_selector}")


def _grade_quota_step(quota, quota_def: Dict, step):
    # Grade limits
    limits_memory = quota.model.status.hard.get("limits.memory")
    expected_quota_def = quota_def.get("limits.memory")
    if not limits_memory or not (limits_memory == expected_quota_def):
        step.add_error(
            f"Memory limit {limits_memory} does not match expected {expected_quota_def}"
        )

    limits_cpu = quota.model.status.hard.get("limits.cpu")
    expected_quota_def = quota_def.get("limits.cpu")
    if not limits_cpu or not (limits_cpu == expected_quota_def):
        step.add_error(
            f"CPU limit {limits_cpu} does not match expected {expected_quota_def}"
        )

    # Grade requests
    requests_cpu = quota.model.status.hard.get("requests.cpu")
    expected_quota_def = quota_def.get("requests.cpu")
    if not requests_cpu or not (requests_cpu == expected_quota_def):
        step.add_error(
            f"CPU request {requests_cpu} does not match expected {expected_quota_def}"
        )

    requests_memory = quota.model.status.hard.get("requests.memory")
    expected_quota_def = quota_def.get("requests.memory")
    if not requests_memory or not (requests_memory == expected_quota_def):
        step.add_error(
            f"CPU request {requests_memory} does not match expected {expected_quota_def}"
        )


def grade_project_limitrange_step(project_name, limitrange_def):
    limitrange_name = limitrange_def.get("name")
    with Step(
        f"Validating the {limitrange_name} limit range in the {project_name} project",
        fatal=False,
    ) as step:
        if not ocp_funcs.project_exists(project_name=project_name):
            step.add_error(f"Project {project_name} not found")
            return
        with oc.project(project_name):
            objects = oc.selector(f"limitrange/{limitrange_name}").objects()
            if len(objects) != 1:
                step.add_error(
                    f"Could not find {limitrange_name} limit range in {project_name} project"
                )
            else:
                limit_range = objects[0]
                limits = limit_range.model.spec.limits
                if len(limits) != 1:
                    step.add_error("Limit range should define a single limit")
                else:
                    _grade_limitrange(limits[0], limitrange_def, step)


def _grade_limitrange(limitrange, limitrange_def, step):
    for kind in ["default", "defaultRequest", "min", "max"]:
        if limitrange_def.get(kind) is None:
            continue
        if limitrange.get(kind) is None:
            step.add_error(f"Expected limit kind {kind} not found in limit range")

        for kind_type in ["cpu", "memory"]:
            actual = limitrange.get(kind).get(kind_type)
            expected = limitrange_def.get(kind).get(kind_type)
            if expected != actual:
                step.add_error(
                    f"Limit kind {kind} expected a {kind_type} of {expected} but found {actual}"
                )


def grade_networkpolicy_step(project_name, networkpolicy_def):
    with Step(
        f"Validating the network policy in the {project_name} project", fatal=False
    ) as step:
        if not ocp_funcs.project_exists(project_name=project_name):
            step.add_error(f"Project {project_name} not found")
            return

        with oc.project(project_name):
            networkpolicy_name = networkpolicy_def["name"]
            objects = oc.selector(f"networkpolicy/{networkpolicy_name}").objects()
            if len(objects) != 1:
                step.add_error(
                    f"Could not find {networkpolicy_name} network policy in {project_name} project"
                )
            else:
                _grade_networkpolicy(objects[0], networkpolicy_def, step)


def verify_user_create_project_fails(user, password):
    with Step(
        f"User {user} should not be able to create projects", fatal=False
    ) as step:
        project_name = "proj-" + user + random_name(3)
        # TODO verify the user exists in ocp
        if ocp_funcs.run_as_oc_user(
            username=user,
            password=password,
            method=lambda: _create_and_remove_project(project_name),
        ):
            step.add_error(f"User {user} can create projects")


def _create_and_remove_project(project_name):
    try:
        oc.new_project(project_name)
    finally:
        oc.invoke(
            verb="delete",
            cmd_args=[
                "project",
                project_name,
                "--ignore-not-found",
                "--wait=true",
                "--force=false",
                "--now=true",
                "--cascade=foreground",
                "--timeout=0s",
            ],
        )


def add_role_to_user_step(user, role, namespace):
    with Step(
        f"Adding {role} role to {user} in {namespace} project", fatal=False
    ) as step:
        try:
            oc.invoke(
                verb="policy",
                cmd_args=["add-role-to-user", role, user, "-n", namespace],
            )
        except Exception as ex:
            logging.error(f"Error adding role to user: {ex}")
            step.add_error(f"Failed to add {role} role to {user} user")


def add_role_to_group_step(group, role, namespace):
    with Step(
        f"Adding {role} role to {group} group in {namespace} project", fatal=False
    ) as step:
        try:
            oc.invoke(
                verb="policy",
                cmd_args=["add-role-to-group", role, group, "-n", namespace],
            )
        except Exception as ex:
            logging.error(f"Error adding role to group: {ex}")
            step.add_error(f"Failed to add {role} role to {group} group")


def delete_role_from_group_step(group, role, namespace):
    with Step(
        f"Removing {role} role from {group} group in {namespace} project", fatal=False
    ) as step:
        try:
            with oc.project(namespace):
                # this is not entirely good, but sufficient for the purposes
                if not [
                    rb
                    for rb in oc.selector("rolebinding").objects()
                    if rb.model.roleRef.name == role
                    and rb.model.subjects[0].name == group
                ]:
                    return
            oc.invoke(
                verb="policy",
                cmd_args=["remove-role-from-group", role, group, "-n", namespace],
            )
        except Exception as ex:
            logging.error(f"Error removing role from group: {ex}")
            step.add_error(f"Failed to remove {role} role from {group} group")


def delete_group_clusterrole_step(group, clusterrole):
    with Step(
        f"Removing {clusterrole} cluster role from {group} group", fatal=False
    ) as step:
        try:
            oc.invoke(
                verb="adm",
                cmd_args=[
                    "policy",
                    "remove-cluster-role-from-group",
                    clusterrole,
                    group,
                ],
            )
        except Exception as ex:
            logging.error(f"Error removing cluster role from group: {ex}")
            step.add_error(
                f"Failed to remove {clusterrole} cluster role from {group} group"
            )


def delete_serviceaccount_clusterrole_step(sa, clusterrole):
    user = f"system:serviceaccount:workshop-support:{sa}"
    with Step(
        f"Removing {clusterrole} cluster role from {sa} service account", fatal=False
    ) as step:
        try:
            oc.invoke(
                verb="adm",
                cmd_args=[
                    "policy",
                    "remove-cluster-role-from-user",
                    clusterrole,
                    user,
                ],
            )
        except Exception as ex:
            logging.error(f"Error removing cluster role from service account: {ex}")
            step.add_error(
                f"Failed to remove {clusterrole} cluster role from {sa} service account"
            )


def delete_project_template_step(name, namespace):
    with Step(f"Deleting project template {name} from  {namespace} namespace"):
        oc.invoke(
            verb="delete",
            cmd_args=[
                "template",
                name,
                "-n",
                namespace,
                "--ignore-not-found",
            ],
        )


def delete_clusterrole_step(name):
    with Step(f"Deleting cluster role {name}"):
        oc.invoke(
            verb="delete",
            cmd_args=[
                "clusterrole",
                name,
                "--ignore-not-found",
            ],
        )


def enable_project_template(template_name):
    project_config = oc.selector("projects.config.openshift.io/cluster").object()
    if "projectRequestTemplate" not in project_config.model.spec:
        with Step(
            "Enabling project template configuration. This can take a few minutes to complete."
        ):
            apiserver_generation = ocp_funcs.get_apiserver_generation()
            project_config.model.spec = {
                "projectRequestTemplate": {"name": template_name}
            }
            project_config.apply()
            utils.wait_until(
                lambda: ocp_funcs.get_apiserver_generation() > apiserver_generation,
                5,
                datetime.timedelta(seconds=120),
            )
            utils.wait_until(
                ocp_funcs.is_apiserver_available, 5, datetime.timedelta(seconds=240)
            )
