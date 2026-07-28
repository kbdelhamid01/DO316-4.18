from labs.ui import Step
import openshift as oc


def remove_role_from_sa_step(user, role):
    with Step(f"Removing {role} role from {user} SA", fatal=True):
        bindings = oc.selector("clusterrolebinding")
        for binding in bindings.objects():
            if binding.model.metadata.name.startswith(role):
                if _binding_subject_matches_kind_and_name(
                    binding, "ServiceAccount", user
                ):
                    name = binding.model.metadata.name
                    oc.selector(f"clusterrolebinding/{name}").delete()


def remove_role_from_user_step(user, role, project):
    with Step(f"Removing {role} role from {user} user", fatal=True):
        with oc.project(project):
            bindings = oc.selector("rolebinding")
            for binding in bindings.objects():
                if binding.model.metadata.name.startswith(role):
                    if _binding_subject_matches_kind_and_name(binding, "User", user):
                        name = binding.model.metadata.name
                        oc.selector(f"rolebinding/{name}").delete()


def remove_role_from_group_step(group, role):
    with Step(f"Removing {role} role from {group} group", fatal=True):
        bindings = oc.selector("clusterrolebinding")
        for binding in bindings.objects():
            if binding.model.metadata.name.startswith(role):
                if _binding_subject_matches_kind_and_name(binding, "Group", group):
                    name = binding.model.metadata.name
                    oc.selector(f"clusterrolebinding/{name}").delete()


def _binding_subject_matches_kind_and_name(binding, kind, name: str) -> bool:
    first_subject = binding.model.subjects[0]
    return first_subject.kind == kind and first_subject.name == name


def remove_group_step(name):
    with Step(f"Deleting group {name}", fatal=True):
        oc.selector(f"group/{name}").delete()


def remove_all_users_step():
    with Step("Removing all users", fatal=True):
        oc.selector("users").delete(cmd_args="--all")


def remove_all_identity_step():
    with Step("Removing all identities", fatal=True):
        oc.selector("identity").delete(cmd_args="--all")


def remove_serviceaccount_step(sa_name):
    with Step(f"Removing the {sa_name} service account", fatal=True):
        oc.selector(f"sa/{sa_name}").delete()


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


def _clusterrolebinding_exists(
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


def group_exists(group_name):
    groups = oc.selector(f"group/{group_name}").objects()
    return len(groups) == 1


def ocp_create_group_step(group_name):
    with Step(f"Creating {group_name} group"):
        if not group_exists(group_name):
            oc.invoke("adm", ["groups", "new", group_name])


def ocp_remove_group_step(group_name):
    with Step(f"Deleting {group_name} group"):
        oc.selector(f"group/{group_name}").delete()


def add_user_group_if_exists_step(user, group):
    with Step(f"Adding {user} user to {group} group"):
        oc.invoke("adm", ["groups", "add-users", group, user])


def remove_user_group_if_exists_step(user, group):
    with Step(f"Removing {user} user from {group} group"):
        oc.invoke("adm", ["groups", "remove-users", group, user])
