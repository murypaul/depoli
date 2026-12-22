class Illisible(Exception):
    """Cause affichable à l'écran."""


class Annule(Exception):
    """Lecture ou écriture abandonnée."""


def verifier(annule):
    """annule : un Event, ou None."""
    if annule is not None and annule.is_set():
        raise Annule
