import datetime
import logging
import time
import os

import pkg_resources
from labs.common import labtools


def wait_until(condition, sleep_seconds, max_wait):
    start = datetime.datetime.now()
    while True:
        elapsed = datetime.datetime.now() - start
        logging.debug("Elapsed %s - Max wait %s", elapsed, max_wait)
        if elapsed > max_wait:
            raise Exception("Timed out")
        try:
            value = condition()
            logging.debug(f"Executed condition, result was {value}")
            if value:
                return value
        except Exception as e:
            logging.error("Error invoking condition %s", e)
        time.sleep(sleep_seconds)


def get_packaged_materials_dir() -> str:
    return pkg_resources.resource_filename(labtools.SKU.lower(), "materials")


def rm(path):
    """
    Delete file(s)
    """
    ret_val = {}
    if isinstance(path, list):
        for item in path:
            return rm(item)
    else:  # isinstance(path, str):
        try:
            os.remove(path)
            ret_val["failed"] = False
        except Exception as e:
            ret_val["failed"] = True
            ret_val["msgs"] = [{"text": "Could not delete file: {}".format(path)}]
            ret_val["exception"] = {
                "name": e.__class__.__name__,
                "message": str(e),
            }
    return ret_val
