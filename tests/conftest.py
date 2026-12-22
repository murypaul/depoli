
import hashlib
import os
import sys
import tempfile
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['XDG_CONFIG_HOME'] = tempfile.mkdtemp(prefix='depoli-config-')
sys.path.insert(0, str(Path(__file__).parent))

import atexit  # noqa: E402
import shutil  # noqa: E402

import fabrique  # noqa: E402
import fabrique_rti  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from depoli import compiler, noyau, textes

atexit.register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
recente = max(f.stat().st_mtime for f in [*noyau.SOURCES, *noyau.EN_TETES])
if not noyau.BIBLIOTHEQUE.exists() or noyau.BIBLIOTHEQUE.stat().st_mtime < recente:
    compiler.compiler()


def empreinte(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest(), chemin.stat().st_mtime_ns


@pytest.fixture
def ecrire(tmp_path):
    """Fabrique une image ; à la fin du test, vérifie qu'elle n'a pas été modifiée."""
    faits = {}

    def f(nom, a, **options):
        chemin = tmp_path / nom
        chemin.parent.mkdir(exist_ok=True)
        fabrique.ecrire(chemin, a, **options)
        faits[chemin] = empreinte(chemin)
        return chemin

    yield f
    for chemin, avant in faits.items():
        assert empreinte(chemin) == avant, f'{chemin} modifié'


@pytest.fixture
def fenetre(qtbot):
    """Fabrique une fenêtre montrée, sans profil d'écran sauf demande."""
    from PySide6.QtCore import QSettings

    from depoli.interface.fenetre import Fenetre

    QSettings('depoli', 'depoli').clear()
    faites = []

    def f(chemin=None, taille=(801, 601), **options):
        options.setdefault('profil_ecran', lambda ecran: None)
        w = Fenetre(**options)
        qtbot.addWidget(w)
        # durées nulles : la finesse reste aux règles fixes quelle que soit la charge de la machine
        w.vue.finesse.horloge = lambda: 0.0
        faites.append(w)
        w.resize(*taille)
        w.show()
        if chemin is not None:
            w.ouvrir(str(chemin))
            attendre(qtbot, w)
        return w

    yield f
    for w in faites:
        w.close()


def attendre(qtbot, w):
    """Attend que l'image courante (ou son erreur) soit affichée et le dossier parcouru."""

    def pret():
        v = w.vue
        assert not w.navigation.chargeur.occupe()
        assert v.message != textes.LECTURE
        assert v.image is None or v.image.chemin == w.navigation.courant

    qtbot.waitUntil(pret, timeout=5000)


RACINE = Path(__file__).parent.parent
GRAND = 1 << 30    # budget de mémoire qui ne refuse rien


def pret(qtbot, w):
    """Attend la fin des lectures et calculs, et l'écran à jour."""
    attendre(qtbot, w)

    def fini():
        w.vue.composer()
        assert not w.navigation.lecteur.occupe() and not w.navigation.analyse.occupe()
        assert not any(getattr(i, 'etat', (False,))[0] for i in w.vue.images)

    qtbot.waitUntil(fini, timeout=5000)
    QApplication.processEvents()


@pytest.fixture
def grande(ecrire):
    return ecrire('g.tif', fabrique.coordonnees(1500, 2000))


@pytest.fixture
def ptm(tmp_path):
    return fabrique_rti.fabriquer(tmp_path, 'ptm-lrgb')
