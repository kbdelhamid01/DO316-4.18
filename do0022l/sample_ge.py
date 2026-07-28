from labs.activities import GuidedExercise
from labs.ui import Step

from do0022l.prefunctions import prestart, prestart_virt, prefinish


class MyExercise(GuidedExercise):
    __LAB__ = "sample-ge"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

        with Step("Hello"):
            pass

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()

        with Step("Goodbye"):
            pass
