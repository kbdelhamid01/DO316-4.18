# Assisted by Cursor AI

from labs.activities import Lab

from rht_labs_ocpcli.projects import (
    create_project_step,
    delete_project_step,
    _project_exists,
)

from do0029l.common.utils import (
    copy_materials_step_simplified,
    delete_workdir_step_simplified,
)

from rht_labs_ocpvirt.operator import wait_for_bootsource_step
from rht_labs_ocpvirt.vm import (
    create_vm_object_from_datasource,
    wait_for_vm_status,
    delete_all_vms_step,
)
from labs.ui.step import Step

import openshift as oc

from do0029l.prefunctions import prestart, prestart_virt, prefinish


class SchedulingReview(Lab):
    __LAB__ = "scheduling-review"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        # Copy the materials
        copy_materials_step_simplified(self.__LAB__)

        # Ensure required bootsources are available
        wait_for_bootsource_step("rhel10-helloworld")
        wait_for_bootsource_step("rhel10-mariadb")

        # Clean up any existing project and recreate
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        create_project_step(self.__LAB__)

        # Create 2 hello-world VMs
        with Step("Create the web servers VMs"):
            web1 = create_vm_object_from_datasource(
                vmname="web1",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            web2 = create_vm_object_from_datasource(
                vmname="web2",
                namespace=self.__LAB__,
                datasource="rhel10-helloworld",
            )
            web1.model.spec.template.metadata.labels = {
                "app": "webapp",
            }
            web2.model.spec.template.metadata.labels = {
                "app": "webapp",
            }
            oc.apply(web1)
            oc.apply(web2)

            # Create a MariaDB VM
        with Step("Create the MariaDB VM"):
            mariadb = create_vm_object_from_datasource(
                vmname="mariadb-server",
                namespace=self.__LAB__,
                datasource="rhel10-mariadb",
            )
            mariadb.model.spec.template.metadata.labels = {
                "app": "database",
            }
            # mariadb.model.spec.runStrategy = "Halted"
            oc.apply(mariadb)

        # Wait for the VMs to be running
        with Step("Wait for the VMs to be ready"):
            wait_for_vm_status("web1", self.__LAB__, "Running")
            wait_for_vm_status("web2", self.__LAB__, "Running")
            wait_for_vm_status("mariadb-server", self.__LAB__, "Running")

        # label the nodes
        with Step("Label the nodes"):
            oc.selector("node/master01").label({"node-type": "critical"})
            oc.selector("node/master02").label({"node-type": "general"})
            oc.selector("node/master03").label({"node-type": "general"})

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        # Set kubedescheduler mode to predictive and delete it
        self._manage_kubedescheduler()

        # Delete all VMs
        delete_all_vms_step()

        # Delete the lab directories
        delete_workdir_step_simplified(self.__LAB__)

        # Clean up the project
        if _project_exists(self.__LAB__):
            delete_project_step(self.__LAB__)

        # Remove node-type labels from the nodes
        with Step("Remove node-type labels from the nodes"):
            oc.selector("node/master01").label({"node-type": None})
            oc.selector("node/master02").label({"node-type": None})
            oc.selector("node/master03").label({"node-type": None})

    def grade(self):
        """Grade the lab exercise"""
        # Check if kube descheduler is correctly configured
        with Step(
            "KubeDescheduler is correctly configured",
            grading=True,
            fatal=False,
        ) as step:
            self._check_descheduler_config(step)

        # Check if the mariadb-server VM has preferred node affinity rule
        with Step(
            "The 'mariadb-server' VM has preferred node affinity rule",
            grading=True,
            fatal=False,
        ) as step:
            self._check_mariadb_preferred_node_affinity(step)

        # Check if the mariadb-server VM has descheduler evictions enabled
        with Step(
            "The 'mariadb-server' VM has descheduler evictions enabled",
            grading=True,
            fatal=False,
        ) as step:
            self._check_mariadb_descheduler_eviction(step)

        # Check if the web1 and web2 VMs have node selector set to the general node
        for vm_name in ["web1", "web2"]:
            with Step(
                f"The '{vm_name}' VM has node selector set to the general node",
                grading=True,
                fatal=False,
            ) as step:
                self._check_vm_node_selector(step, vm_name)

        # Check if the web1 and web2 VMs have required workload anti affinity rule
        for vm_name in ["web1", "web2"]:
            with Step(
                f"The '{vm_name}' VM has required workload "
                f"anti-affinity rule configured",
                grading=True,
                fatal=False,
            ) as step:
                self._check_vm_pod_anti_affinity(step, vm_name)

    def _check_descheduler_config(self, step):
        """Check if KubeDescheduler is correctly configured."""
        try:
            # Get the kubedescheduler resource from the specific namespace
            with oc.project("openshift-kube-descheduler-operator"):
                kubedescheduler_sel = oc.selector("kubedescheduler")
                kubedeschedulers = kubedescheduler_sel.objects()

                if not kubedeschedulers:
                    step.add_error(
                        "No KubeDescheduler resources found in "
                        "openshift-kube-descheduler-operator namespace."
                    )
                    return

                # Check each descheduler instance
                for kd in kubedeschedulers:
                    kd_name = kd.name()

                    # Check mode
                    mode = kd.model.spec.get("mode")
                    if mode != "Automatic":
                        step.add_error(
                            f"KubeDescheduler '{kd_name}' mode is not 'Automatic': "
                            f"got '{mode}'."
                        )
                        return

                    # Check profiles
                    profiles = kd.model.spec.get("profiles", [])
                    if "LongLifecycle" not in profiles:
                        step.add_error(
                            f"KubeDescheduler '{kd_name}' does not have "
                            f"'LongLifecycle' profile configured."
                        )
                        return

                    # Check profileCustomizations for devEnableEvictionsInBackground
                    profile_customizations = kd.model.spec.get(
                        "profileCustomizations", {}
                    )
                    dev_enable_evictions = profile_customizations.get(
                        "devEnableEvictionsInBackground", False
                    )
                    if not dev_enable_evictions:
                        step.add_error(
                            f"KubeDescheduler '{kd_name}' does not have "
                            f"'devEnableEvictionsInBackground' enabled."
                        )
                        return

                step.success()
        except Exception as e:
            import traceback

            traceback.print_exc()
            step.add_error(f"Failed to check descheduler configuration: {e}")

    def _check_vm_pod_anti_affinity(self, step, vm_name):
        """Check if the VM has required workload anti-affinity rule configured."""
        try:
            with oc.project(self.__LAB__):
                # Get the VM
                vm_sel = oc.selector(f"vm/{vm_name}")
                vms = vm_sel.objects()

                if not vms:
                    step.add_error(f"The '{vm_name}' VM does not exist.")
                    return

                vm = vms[0]

                # Check if affinity is configured
                try:
                    affinity = vm.model.spec.template.spec.get("affinity")
                except Exception:
                    step.add_error(
                        f"The '{vm_name}' VM does not have affinity configured."
                    )
                    return

                if affinity is None:
                    step.add_error(
                        f"No affinity rules configured for the '{vm_name}' VM."
                    )
                    return

                # Check for podAntiAffinity
                pod_anti_affinity = affinity.get("podAntiAffinity")
                if pod_anti_affinity is None:
                    step.add_error(
                        f"No pod anti-affinity rules configured for the '{vm_name}' VM."
                    )
                    return

                # Check for requiredDuringSchedulingIgnoredDuringExecution
                required = pod_anti_affinity.get(
                    "requiredDuringSchedulingIgnoredDuringExecution"
                )
                if required is None or len(required) == 0:
                    step.add_error(
                        f"No required pod anti-affinity rules configured for the "
                        f"'{vm_name}' VM."
                    )
                    return

                # Check if any required rule matches app=webapp
                found = False
                for idx, req in enumerate(required):
                    try:
                        # Get labelSelector
                        if isinstance(req, dict):
                            label_sel = req.get("labelSelector")
                        else:
                            label_sel = getattr(req, "labelSelector", None)

                        if label_sel is None:
                            continue

                        # Get matchExpressions
                        if isinstance(label_sel, dict):
                            match_exprs = label_sel.get("matchExpressions")
                        else:
                            match_exprs = getattr(label_sel, "matchExpressions", None)

                        if match_exprs is None:
                            continue

                        for expr_idx, expr in enumerate(match_exprs):
                            # Get key and values
                            if isinstance(expr, dict):
                                expr_key = expr.get("key")
                                expr_values = expr.get("values", [])
                            else:
                                expr_key = getattr(expr, "key", None)
                                expr_values = getattr(expr, "values", [])

                            # Ensure expr_values is a list
                            if not isinstance(expr_values, list):
                                expr_values = [expr_values] if expr_values else []

                            if expr_key == "app" and "webapp" in expr_values:
                                found = True
                                break

                        if found:
                            break
                    except Exception:
                        import traceback

                        traceback.print_exc()
                        continue

                if not found:
                    step.add_error(
                        f"The required pod anti-affinity rule for 'app=webapp' is not "
                        f"configured for the '{vm_name}' VM."
                    )
                    return

                step.success()
        except Exception as e:
            import traceback

            traceback.print_exc()
            step.add_error(f"Failed to check {vm_name} VM pod anti-affinity: {e}")

    def _check_mariadb_preferred_node_affinity(self, step):
        """Check if the mariadb-server VM has preferred node affinity rule."""
        try:
            with oc.project(self.__LAB__):
                # Get the mariadb-server VM
                vm_sel = oc.selector("vm/mariadb-server")
                vms = vm_sel.objects()

                if not vms:
                    step.add_error("The 'mariadb-server' VM does not exist.")
                    return

                vm = vms[0]

                # Check if affinity is configured
                try:
                    affinity = vm.model.spec.template.spec.get("affinity")
                except Exception:
                    step.add_error("The 'mariadb-server' VM does not have affinity.")
                    return

                if affinity is None:
                    step.add_error("No affinity rules configured.")
                    return

                # Check for nodeAffinity
                node_affinity = affinity.get("nodeAffinity")
                if node_affinity is None:
                    step.add_error("No node affinity rules configured.")
                    return

                # Check for preferredDuringSchedulingIgnoredDuringExecution
                preferred = node_affinity.get(
                    "preferredDuringSchedulingIgnoredDuringExecution"
                )
                if preferred is None or len(preferred) == 0:
                    step.add_error("No preferred node affinity rules configured.")
                    return

                # Check if any preferred rule matches node-type=critical
                found = False
                for idx, pref in enumerate(preferred):
                    try:
                        # Try both dict and attribute access
                        if isinstance(pref, dict):
                            preference = pref.get("preference")
                        else:
                            preference = getattr(pref, "preference", None)

                        if preference is None:
                            preference = pref

                        # Get matchExpressions
                        if isinstance(preference, dict):
                            match_exprs = preference.get("matchExpressions")
                        else:
                            match_exprs = getattr(preference, "matchExpressions", None)

                        if match_exprs is None:
                            continue

                        for expr_idx, expr in enumerate(match_exprs):
                            # Get key and values
                            if isinstance(expr, dict):
                                expr_key = expr.get("key")
                                expr_values = expr.get("values", [])
                            else:
                                expr_key = getattr(expr, "key", None)
                                expr_values = getattr(expr, "values", [])

                            # Ensure expr_values is a list
                            if not isinstance(expr_values, list):
                                expr_values = [expr_values] if expr_values else []

                            if expr_key == "node-type" and "critical" in expr_values:
                                found = True
                                break

                        if found:
                            break
                    except Exception:
                        import traceback

                        traceback.print_exc()
                        continue

                if not found:
                    step.add_error(
                        "The preferred node affinity rule for 'node-type=critical'"
                        "is not configured."
                    )
                    return

                step.success()
        except Exception as e:
            import traceback

            traceback.print_exc()
            step.add_error(
                f"Failed to check mariadb-server VM preferred node affinity: {e}"
            )

    def _check_mariadb_descheduler_eviction(self, step):
        """Check if the mariadb-server VM has descheduler evictions enabled."""
        try:
            with oc.project(self.__LAB__):
                # Get the mariadb-server VM
                vm_sel = oc.selector("vm/mariadb-server")
                vms = vm_sel.objects()

                if not vms:
                    step.add_error("The 'mariadb-server' VM does not exist.")
                    return

                vm = vms[0]

                # Check for annotations in spec.template.metadata.annotations
                try:
                    annotations = vm.model.spec.template.metadata.get("annotations")
                except Exception:
                    step.add_error(
                        "The 'mariadb-server' VM does not have annotations configured."
                    )
                    return

                if annotations is None:
                    step.add_error("No annotations found on the 'mariadb-server' VM.")
                    return

                # Check for descheduler eviction annotation
                # Try both possible annotation keys
                evict_annotation = None
                annotation_keys = [
                    "descheduler.alpha.kubernetes.io/evict",
                    "descheduler.kubernetes.io/evict",
                ]

                for key in annotation_keys:
                    if isinstance(annotations, dict):
                        evict_annotation = annotations.get(key)
                    else:
                        evict_annotation = getattr(annotations, key, None)

                    if evict_annotation is not None:
                        break

                if evict_annotation is None:
                    step.add_error(
                        "The descheduler eviction annotation is not set on the "
                        "'mariadb-server' VM."
                    )
                    return

                # Check if the annotation value is "true"
                if isinstance(evict_annotation, str):
                    evict_value = evict_annotation.lower()
                else:
                    evict_value = str(evict_annotation).lower()

                if evict_value != "true":
                    step.add_error(
                        f"The descheduler eviction annotation value is not 'true': "
                        f"got '{evict_annotation}'."
                    )
                    return

                step.success()
        except Exception as e:
            import traceback

            traceback.print_exc()
            step.add_error(
                f"Failed to check mariadb-server VM descheduler eviction: {e}"
            )

    def _check_vm_node_selector(self, step, vm_name):
        """Check if the VM has node selector set to the general node."""
        try:
            with oc.project(self.__LAB__):
                # Get the VM
                vm_sel = oc.selector(f"vm/{vm_name}")
                vms = vm_sel.objects()

                if not vms:
                    step.add_error(f"The '{vm_name}' VM does not exist.")
                    return

                vm = vms[0]

                # Check if nodeSelector is configured
                try:
                    node_selector = vm.model.spec.template.spec.get("nodeSelector")
                except Exception:
                    step.add_error(
                        f"The '{vm_name}' VM does not have nodeSelector configured."
                    )
                    return

                if node_selector is None:
                    step.add_error(
                        f"No node selector configured for the '{vm_name}' VM."
                    )
                    return

                # Check for node-type=general
                # Handle both dict and object access
                if isinstance(node_selector, dict):
                    node_type_value = node_selector.get("node-type")
                else:
                    # Try to access as dict-like object
                    try:
                        node_type_value = node_selector.get("node-type")
                    except Exception:
                        # Fallback to attribute access (unlikely for nodeSelector)
                        node_type_value = getattr(node_selector, "node-type", None)

                if node_type_value is None:
                    step.add_error(
                        f"The node selector key 'node-type' is not configured for "
                        f"the '{vm_name}' VM."
                    )
                    return

                if node_type_value != "general":
                    step.add_error(
                        f"The node selector value for 'node-type' is not 'general': "
                        f"got '{node_type_value}'."
                    )
                    return

                step.success()
        except Exception as e:
            import traceback

            traceback.print_exc()
            step.add_error(f"Failed to check {vm_name} VM node selector: {e}")

    def _manage_kubedescheduler(self):
        """Set kubedescheduler mode to predictive and then delete it."""
        with Step("Setting kubedescheduler mode to predictive", fatal=False) as step:
            try:
                # Get the kubedescheduler resource
                kubedescheduler_sel = oc.selector(
                    "kubedescheduler", all_namespaces=True
                )
                kubedeschedulers = kubedescheduler_sel.objects()

                if kubedeschedulers:
                    for kd in kubedeschedulers:
                        # Set mode to predictive
                        kd.model.spec.mode = "Predictive"
                        kd.apply()
                        step.add_message(
                            f"Set kubedescheduler {kd.name()} mode to Predictive"
                        )
                else:
                    step.add_message("No kubedescheduler resources found")
            except Exception as e:
                step.add_error(f"Failed to set kubedescheduler mode to predictive: {e}")

        with Step("Deleting kubedescheduler resources", fatal=False) as step:
            try:
                # Delete all kubedescheduler resources
                kubedescheduler_sel = oc.selector(
                    "kubedescheduler", all_namespaces=True
                )
                kubedeschedulers = kubedescheduler_sel.objects()

                if kubedeschedulers:
                    for kd in kubedeschedulers:
                        kd.delete()
                        step.add_message(f"Deleted kubedescheduler {kd.name()}")
                else:
                    step.add_message("No kubedescheduler resources found to delete")
            except Exception as e:
                step.add_error(f"Failed to delete kubedescheduler resources: {e}")
