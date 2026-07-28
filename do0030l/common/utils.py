import shutil
from pathlib import Path
from typing import Optional
from labs.ui.step import Step
from labs.config import settings
from labs.common import fs


def copy_materials_step_simplified(
    lab_name: str, message: Optional[str] = None, fatal: bool = False
):
    """
    UI Step to create ~/SKU/{labs,solutions}/lab_name directories.
    Args:
        lab_name: Name of the lab to copy
        message: Optional custom message for the step
        fatal: Whether the step is fatal (default: False)
    Returns:
        The step
    """
    message = message or f"Creating lab directories for: {lab_name}"
    config = settings()
    sku_name = (config.sku or "DEFAULT").upper()
    home_dir = Path.home()
    materials_path = Path(__file__).parents[1] / "materials"

    return fs.copy_materials_step(
        materials_path, lab_name, home_dir / sku_name, message, fatal, True
    )


def delete_workdir_step_simplified(
    lab_name: str, message: Optional[str] = None, fatal: bool = False
):
    """
    UI Step to remove ~/SKU/{labs,solutions}/lab_name directories.
    Args:
        lab_name: Name of the lab to clean up
        message: Optional custom message for the step
        fatal: Whether the step is fatal (default: False)
    Returns:
        The step
    """
    message = message or f"Removing lab directories for: {lab_name}"
    config = settings()
    sku_name = (config.sku or "DEFAULT").upper()
    home_dir = Path.home()

    with Step(message, fatal=fatal) as step:
        for subdir in ["labs", "solutions"]:
            target_dir = home_dir / sku_name / subdir / lab_name
            if target_dir.exists():
                shutil.rmtree(target_dir)
                step.add_message(f"Removed {target_dir}")
            else:
                step.add_message(f"Directory {target_dir} does not exist")

    return step
