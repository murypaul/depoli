class Illisible(Exception):
    """Cause affichable à l'écran."""


class TropGrand(Illisible):
    """TIFF qui ne tient pas en mémoire. `image` : sa description, si une copie à ouverture rapide est possible."""

    def __init__(self, message, image=None):
        super().__init__(message)
        self.image = image


class Annule(Exception):
    """Lecture ou écriture abandonnée."""


def verifier(annule):
    """annule : un Event, ou None."""
    if annule is not None and annule.is_set():
        raise Annule
