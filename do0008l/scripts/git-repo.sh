#!/bin/bash

################################################################################
#	Variables

LAB_NAME="${1}"
GITLAB_PROJECT="${2}"

# Fail early if no arguments were passed
if [ $# -lt 2 ]
then
  echo "ERROR: Not enough arguments were passed" 1>&2
  exit -1
fi

GITLAB_HOSTNAME="git.ocp4.example.com"
GITLAB_USERNAME="developer"
GITLAB_PASSWORD="d3v3lop3r"
GITLAB_NAMESPACE="${GITLAB_USERNAME}"

GIT_DEFAULT_BRANCH=main
GIT_SHARED_REPOSITORY=group
GITLAB_REMOTE=https://${GITLAB_USERNAME}:${GITLAB_PASSWORD}@${GITLAB_HOSTNAME}/${GITLAB_NAMESPACE}/${GITLAB_PROJECT}.git

LABS_DIR="${HOME}/${SKU}/labs/${LAB_NAME}"
SOLUTIONS_DIR="${HOME}/${SKU}/solutions/${LAB_NAME}"

SKU=do0008l
PYTHON_VERSION="python3.9"
RESOURCES_DIR="${HOME}/.venv/labs/lib/${PYTHON_VERSION}/site-packages/${SKU}/resources/${LAB_NAME}/${GITLAB_PROJECT}/"

TIMESTAMP="$(date '+%s')"

export PAGER=cat
export TERM=linux
export NO_COLOR=1
export NO_PROMPT=1

set -exuo pipefail

################################################################################
#	Configure GIT
git config --global user.name  'Student User'
git config --global user.email 'student@workstation.lab.example.com'
git config --global init.defaultBranch "${GIT_DEFAULT_BRANCH}"
git config --global core.sharedRepository "${GIT_SHARED_REPOSITORY}"

# TODO: Configure git-credential-manager (cache or libsecret)
# TODO: Delete/create the repo with the GitLab CLI tool

################################################################################
#	Create temporary directory to "bake" the git repository

for DIR in "${LABS_DIR}" "${SOLUTIONS_DIR}"
do
  test -d "${DIR}" || mkdir -vp "${DIR}"
done

# TMP_DIR="$(mktemp -d -t -p /tmp ${LAB_NAME}.XXXXXXXXXX)"
TMP_DIR="/tmp/.${LAB_NAME}"
test -d "${TMP_DIR}" && rm -vrf "${TMP_DIR}"
mkdir -vp "${TMP_DIR}"
pushd "${TMP_DIR}"

################################################################################
#	Prepare GIT repository

# Initial commit
git init --shared="${GIT_SHARED_REPOSITORY}" --initial-branch="${GIT_DEFAULT_BRANCH}" .
# git branch -M "${GIT_DEFAULT_BRANCH}"
git commit --allow-empty --allow-empty-message -m ''

# Add reference to remote repository
git remote add origin "${GITLAB_REMOTE}"

# .gitkeep
touch .gitkeep
git add .gitkeep
git commit -m "+ .gitkeep" .gitkeep

# README
touch README.md
echo "${LAB_NAME}-${TIMESTAMP}" >> README.md
git add README.md
git commit -m "+ README.md" README.md

# Copy content from the resources folder
rsync -avH "${RESOURCES_DIR}/" "${TMP_DIR}/"

# Add content from this directory
git add .
git commit -m "${LAB_NAME}-${TIMESTAMP}"
git tag -a -m "${LAB_NAME}-${TIMESTAMP}" "${LAB_NAME}-${TIMESTAMP}"

################################################################################
#	Finish

echo "${TMP_DIR}"

ls -la
git log --decorate=full --oneline --color=never
git log --name-status --color=never

# Push the "baked" repo to the GitLab server
git push -u origin --mirror
git fetch
git pull

# Exit "${TMP_DIR}"
popd

# Delete "${TMP_DIR}"
test -d "${TMP_DIR}" && rm -vrf "${TMP_DIR}"

# unset SSH_ASKPASS
