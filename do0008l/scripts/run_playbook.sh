#!/usr/bin/env bash

VENV=${HOME}/.venv/labs
VENV_ANSIBLE_PLAYBOOK=${VENV}/bin/ansible-playbook

# SKU=do336
SKU=do0008l
PYTHON_VERSION="python3.9"
DIR="${HOME}/.venv/labs/lib/${PYTHON_VERSION}/site-packages/${SKU}/ansible"
PLAYBOOK="${1}"
EXTRA_VARS="${2}"
ANSIBLE_ARGS=""

export PAGER=cat
export TERM=linux
export NO_COLOR=1
export NO_PROMPT=1

# Fail early if no arguments were passed
if [ $# -eq 0 ]
then
  echo "ERROR: No arguments were passed" 1>&2
  exit -1
fi

# Check if playbook exists
if [ ! -f "${PLAYBOOK}" ]
then
  echo "ERROR: The playbook does not exist" 1>&2
  exit -2
fi

# Check if we are passing extra vars to ansible-playbook
# The argument is supposed to be minified JSON, thus it is in a single line
if [ -n "${EXTRA_VARS}" ]
then
  ANSIBLE_ARGS="--extra-vars ${EXTRA_VARS}"
fi

# wait
sleep 1

set -uo pipefail

# Enter the Python VENV
source "${VENV}/bin/activate"

set -ex

# Print the current working directory
pwd

# Change to the ansible directory
pushd "${DIR}"

# Run the ansible playbook inside the VENV
time ${VENV_ANSIBLE_PLAYBOOK} "${PLAYBOOK}" ${ANSIBLE_ARGS} < /dev/null

# Print the exit code
EXIT_CODE=$?
echo ${EXIT_CODE}

# Return to the initial directory
popd

set +ex

# Leave the Python VENV
deactivate

# Expose return code
exit ${EXIT_CODE}
