from labs.activities import GuidedExercise
from labs.ui import Step


class MyExercise(GuidedExercise):
    __LAB__ = "sample-ge"

    def start(self):
        with Step("Hello"):
            pass
