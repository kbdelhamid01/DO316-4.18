from labs.activities import GuidedExercise

from rht_labs_ocpcli.projects import delete_project_step

from do0021l.prefunctions import prestart, prestart_virt, prefinish


class IntroNavigate(GuidedExercise):
    __LAB__ = "intro-navigate"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        delete_project_step(self.__LAB__)

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        delete_project_step(self.__LAB__)
