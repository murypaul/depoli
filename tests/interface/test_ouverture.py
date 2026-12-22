"""Ouverture, dépôt d'un fichier, image illisible et passage d'une image à l'autre."""
import tomllib

import fabrique
import numpy as np
import pytest
from conftest import RACINE, attendre
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from outils import couleur_centrale, touche


@pytest.fixture
def serie(ecrire):
    for n, v in (('2026_0_4', 40), ('2026_0_5', 80), ('2026_0_41', 120)):
        ecrire(f'serie/{n}.png', np.full((50, 60, 3), v, np.uint8))
    return ecrire('serie/2026_0_14.tif', np.full((50, 60, 3), 100, np.uint8)).parent




def test_ouvre_sur_l_image(qtbot, grande):
    from depoli.__main__ import creer

    _, w = creer([str(grande)])
    qtbot.addWidget(w)
    attendre(qtbot, w)
    assert w.isVisible() and w.vue.isVisible() and not w.accueil.isVisible()
    assert w.vue.image.chemin == str(grande)
    w.close()
    projet = tomllib.loads((RACINE / 'pyproject.toml').read_text())['project']
    assert projet['scripts'] == {'depoli': 'depoli.__main__:main'}


def test_sans_fichier(fenetre, qtbot, grande):
    w = fenetre()
    assert w.accueil.isVisible() and not (w.haut.isVisible() or w.bas.isVisible() or w.etat.isVisible())
    assert w.accueil.bouton.text() == 'Ouvrir…'
    w.demander_fichier = lambda: str(grande)
    w.accueil.bouton.click()
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(grande) and w.haut.isVisible() and not w.accueil.isVisible()


def test_depot(fenetre, qtbot, grande):
    w = fenetre()
    donnees = QMimeData()
    donnees.setUrls([QUrl.fromLocalFile(str(grande))])
    entree = QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(w, entree)
    assert entree.isAccepted() and w.depot.isVisible()
    QApplication.sendEvent(w, QDropEvent(QPoint(10, 10), Qt.CopyAction, donnees, Qt.LeftButton, Qt.NoModifier))
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(grande) and not w.depot.isVisible()


def test_message_et_fleches(fenetre, qtbot, serie):
    (serie / '2026_0_10.jpg').write_bytes(b'\xff\xd8\xff abime')
    w = fenetre(serie / '2026_0_5.png')
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image is None
    assert w.vue.message.startswith('2026_0_10.jpg\nFichier défectueux')
    assert w.haut.position.text() == '3 / 5' and tuple(couleur_centrale(w)) != (0, 0, 0)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image.chemin.endswith('2026_0_14.tif') and w.vue.message == ''


def test_navigation(fenetre, qtbot, serie):
    w = fenetre(serie / '2026_0_5.png')
    assert w.haut.position.text() == '2 / 4' and w.haut.nom.complet == '2026_0_5.png'

    def va(cle, nom, position, valeur):
        touche(w, cle)
        attendre(qtbot, w)
        assert (w.haut.nom.complet, w.haut.position.text()) == (nom, position)
        assert couleur_centrale(w)[0] == valeur

    va(Qt.Key_Right, '2026_0_14.tif', '3 / 4', 100)
    va(Qt.Key_PageDown, '2026_0_41.png', '4 / 4', 120)
    va(Qt.Key_Right, '2026_0_4.png', '1 / 4', 40)
    va(Qt.Key_Left, '2026_0_41.png', '4 / 4', 120)
    va(Qt.Key_PageUp, '2026_0_14.tif', '3 / 4', 100)
    va(Qt.Key_Home, '2026_0_4.png', '1 / 4', 40)
    va(Qt.Key_End, '2026_0_41.png', '4 / 4', 120)
    w.flottants.b_suiv.click()
    attendre(qtbot, w)
    assert w.haut.position.text() == '1 / 4'


def test_fleches_en_zoom(fenetre, qtbot, ecrire):
    for n in ('a', 'b'):
        ecrire(f'{n}.png', fabrique.hasard(1500, 2000))
    dossier = ecrire('c.png', fabrique.hasard(1500, 2000)).parent
    w = fenetre(dossier / 'a.png')
    touche(w, Qt.Key_1)
    assert w.vue.zoom() == 1
    w.bas.b_un.setFocus()    # un bouton qui a le focus ne garde pas les flèches
    touche(w.bas.b_un, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.haut.nom.complet == 'b.png' and w.vue.ajuste
