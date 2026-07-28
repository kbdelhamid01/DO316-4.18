import logging

import openshift as oc
from labs.ui import Step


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
        oc.selector(f"clusterrole/{name}").delete(ignore_not_found=True)
