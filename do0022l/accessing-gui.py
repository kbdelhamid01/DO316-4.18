from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import create_project_step, delete_project_step
from rht_labs_ocpcli.auth import as_user

from do0022l.prefunctions import prestart, prestart_virt, prefinish
from rht_labs_ocpvirt.operator import import_ssh_key, set_quickstart_menu


class AccessingGui(GuidedExercise):
    __LAB__ = "accessing-gui"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        delete_project_step(self.__LAB__)

        # Create the project as the developer user
        with as_user("developer", "developer"):
            create_project_step(self.__LAB__)
            import_ssh_key(project=self.__LAB__, secret_name="lab-ssh-key")
        set_quickstart_menu(user_name="developer", enabled=False)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_project_step(self.__LAB__)
