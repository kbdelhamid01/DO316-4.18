import os
import logging
import shutil
from pathlib import Path
from typing import Optional
from labs.ui.step import Step
from labs.config import settings

_DIR_TYPES = ["labs", "solutions"]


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
    config.overwrite = True
    sku_name = (config.sku or "DEFAULT").upper()
    home_dir = Path.home()
    materials_path = Path(__file__).parents[1] / "materials"

    with Step(message, fatal=fatal) as step:
        if not materials_path.is_dir():
            raise OSError(f"{materials_path} is not a directory or does not exist")
        else:
            for dir_type in _DIR_TYPES:
                src_path = materials_path / dir_type / lab_name
                dst_path = home_dir / sku_name / dir_type / lab_name
                if not config.overwrite and _path_has_content(dst_path):
                    step.add_message(
                        f"Path {dst_path} not empty... "
                        + "Execute OVERWRITE=true lab start ... to "
                        + "overwrite the files"
                    )
                    continue
                if not src_path.is_dir():
                    logging.warning(
                        f"Lab '{lab_name}' does not have a '{dir_type}' directory"
                    )
                    continue
                if dst_path.exists():
                    shutil.rmtree(dst_path)
                shutil.copytree(src=src_path, dst=dst_path)

        return step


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
                step.add_message(
                    f"{dir_type} does not exist or is not a directory: {lab_path}"
                )
    return step


def _path_has_content(path: Path):
    return path.exists() and bool(os.listdir(path))
