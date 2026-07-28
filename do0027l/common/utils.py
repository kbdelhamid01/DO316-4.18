import logging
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
        for dir_type in ["labs", "solutions"]:
            lab_path = home_dir / sku_name / dir_type / lab_name
            logging.info(f"Attempting to remove directory: {lab_path}")

            if lab_path.is_dir():
                try:
                    shutil.rmtree(lab_path)
                    step.add_message(f"Removed {dir_type} directory: {lab_path}")
                except OSError as e:
                    # Catch specific OSError for file system errors
                    step.add_error(
                        f"Could not remove {dir_type} directory {lab_path}: {e}"
                    )
                except Exception as e:
                    # Catch any other unexpected errors
                    step.add_error(
                        f"An unexpected error occurred "
                        f"removing {dir_type} directory {lab_path}: {e}"
                    )
            else:
                logging.info(
                    f"{dir_type} does not exist or is not a directory: {lab_path}"
                )
    return step
