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
import pytest  # noqa: E402

from depoli import compiler, noyau  # noqa: E402

atexit.register(shutil.rmtree, os.environ['XDG_CONFIG_HOME'], True)
if not noyau.BIBLIOTHEQUE.exists() or noyau.BIBLIOTHEQUE.stat().st_mtime < noyau.SOURCE.stat().st_mtime:
    compiler.compiler()


def empreinte(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest(), chemin.stat().st_mtime_ns


@pytest.fixture
def ecrire(tmp_path):
    """Fabrique une image ; à la fin du test, vérifie qu'elle n'a pas été modifiée (N6)."""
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

    from depoli.fenetre import Fenetre

    QSettings('depoli', 'depoli').clear()
    faites = []

    def f(chemin=None, taille=(801, 601), **options):
        options.setdefault('profil_ecran', lambda ecran: None)
        w = Fenetre(**options)
        qtbot.addWidget(w)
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
    from depoli import textes

    def pret():
        v = w.vue
        assert not w.chargeur.occupe()
        assert v.message != textes.LECTURE
        assert v.image is None or v.image.chemin == w.courant

    qtbot.waitUntil(pret, timeout=5000)
