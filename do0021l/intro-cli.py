from labs.activities import GuidedExercise


from do0021l.prefunctions import prestart, prestart_virt, prefinish


class IntroCli(GuidedExercise):
    __LAB__ = "intro-cli"

    def start(self):
        # Call the pre-start function for the lab
        prestart()

        # Call the pre-start function for virtualization tasks
        prestart_virt()

    def finish(self):
        # Call the pre-finish function for the lab
        prefinish()
