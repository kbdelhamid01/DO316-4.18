"""
Lab config entrypoint

This module parses "course.cfg" and additional config files,
and exposes the config properties as attributes of this module
"""

import ocpcli.auth
from pathlib import Path
from labs.common.config import default_config_path, parse_config

# Parse config files
conf = parse_config(
    [
        # Default (for prod)
        Path(__file__).parent / "default.cfg",
        # Optional (for dev)
        default_config_path("do0008l.dev.cfg"),
    ]
)

# Make config values discoverable by IDEs
SKU = conf.get("SKU")
WORKDIR = Path.home().joinpath(SKU)
MATERIALS_PATH = Path(__file__).parent.parent / "materials"
OCP_API_URL = conf.get("OCP_API_URL")
OCP_ADMIN = conf.get("OCP_ADMIN")
OCP_ADMIN_PASS = conf.get("OCP_ADMIN_PASS")

ocpcli.auth.setup_lab_kubeconfig(
    api_url=OCP_API_URL, path=Path.home() / ".auth/ocp4-kubeconfig"
)
