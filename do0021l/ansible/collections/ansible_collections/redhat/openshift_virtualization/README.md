# Lean Ansible bindings for OpenShift Virtualization


This repository hosts the `redhat.openshift_virtualization` Ansible Collection, which provides virtual machine operations and an inventory source for use with Ansible.

## Ansible and Python version compatibility

This collection has been tested against Ansible versions **>=2.14,<=2.16** and Python versions **>=3.9,<=3.12**.

See the [Ansible core support matrix](https://docs.ansible.com/ansible/latest/reference_appendices/release_and_maintenance.html#ansible-core-support-matrix) for supported combinations.


## Included content

### Plugins

* `kubevirt`: Inventory source for KubeVirt VirtualMachines
* `kubevirt_vm`: Create or delete KubeVirt VirtualMachines
* `kubevirt_vm_info`: Describe KubeVirt VirtualMachines

## Using this collection

### Installing the Collection from Ansible Galaxy

Before using the collection, you need to setup Ansible Automation Hub as galaxy server; then install it with the Ansible Galaxy command-line tool:
```bash
ansible-galaxy collection install redhat.openshift_virtualization
```


### Build and install locally

Clone the repository, checkout the tag you want to build, or pick the main branch for the development version; then:
```bash
ansible-galaxy collection build .
ansible-galaxy collection install kubevirt-core-*.tar.gz
```

### Dependencies

#### Ansible collections

* [kubernetes.core](https://console.redhat.com/ansible/automation-hub/repo/published/kubernetes/core)>=3.0.1

To install all the dependencies, you need to setup Ansible Automation Hub as galaxy server; then install them with:
```bash
ansible-galaxy collection install -r requirements.yml
```


#### Python libraries

- jinja2
- jsonpatch
- kubernetes>=28.1.0
- PyYAML>=3.11

To install all the dependencies:
```bash
pip install -r requirements.txt
```

See [Ansible Using collections](https://docs.ansible.com/ansible/devel/user_guide/collections_using.html) for more details.



<!--start support -->
<!--end support -->

## Licensing

GNU General Public License v3.0 or later.

See [LICENSE](./LICENSE) to see the full text.
