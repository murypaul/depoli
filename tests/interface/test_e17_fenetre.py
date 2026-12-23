"""« Accélérer l'ouverture de ce fichier » dans la fenêtre : proposé, confirmé, sans bloquer, relu."""
import hashlib
import os
import threading

import fabrique
import numpy as np
import pytest
import tifffile
from conftest import attendre, pret
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication

from depoli import acceleration, remplacement, textes
from depoli.interface import menus
from depoli.lecture import fichier
from depoli.orientation import DROITE


@pytest.fixture(autouse=True)
def _petit(monkeypatch):
    monkeypatch.setattr(fichier, 'LONG', 1 << 20)
    monkeypatch.setattr(remplacement, 'ATTENTE', 0)
    monkeypatch.setattr(acceleration, 'JEUNE', 0)


def sha(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


@pytest.fixture
def dossier(tmp_path):
    a, b = tmp_path / 'a.tif', tmp_path / 'b.png'
    tifffile.imwrite(a, fabrique.coordonnees(1500, 2000))
    fabrique.ecrire(b, fabrique.hasard(60, 80))
    return a, b


@pytest.fixture
def retenu(monkeypatch):
    """Arrête l'opération après la copie, le temps d'agir sur la fenêtre."""
    atteint, continuer = threading.Event(), threading.Event()

    def jalon(nom):
        if nom == 'copie':
            atteint.set()
            assert continuer.wait(20)

    monkeypatch.setattr(acceleration, 'JALON', jalon)
    yield atteint, continuer
    continuer.set()


def entrees(w):
    return {a.text(): a for a in menus.menu_image(w, QPoint(5, 5)).actions()}


def lancer(w):
    w.acceleration.ouvrir()
    d = w.acceleration.dialogue
    d.valider.click()
    return d


def fini(qtbot, w):
    qtbot.waitUntil(lambda: not w.acceleration.occupe(), timeout=20000)
    QApplication.processEvents()


def test_e17_02_menu_seulement_pour_un_long_tiff_sans_pyramide(fenetre, qtbot, dossier):
    a, b = dossier
    w = fenetre(a)
    libelles = list(entrees(w))
    assert libelles[libelles.index(textes.COPIE_MENU) + 1] == textes.ACCELERER_MENU
    w.ouvrir(str(b))
    attendre(qtbot, w)
    assert textes.ACCELERER_MENU not in entrees(w)


def test_e17_03_confirmation_annuler_par_defaut(fenetre, qtbot, dossier):
    a, _ = dossier
    avant = sha(a)
    w = fenetre(a)
    w.acceleration.ouvrir()
    d = w.acceleration.dialogue
    lignes = [x.text() for x in d.lignes]
    assert lignes[:3] == ['a.tif', textes.ACCELERER_NOTE, textes.ACCELERER_SOMME] and textes.CREATION in lignes
    assert d.focusWidget() is d.annuler and d.valider.text() == textes.ACCELERER_VALIDER
    qtbot.keyClick(d, Qt.Key_Return)
    assert not d.isVisible() and not w.acceleration.occupe() and sha(a) == avant
    assert sorted(os.listdir(a.parent)) == ['a.tif', 'b.png']


def test_e17_05_refus_affiche_dans_la_confirmation(fenetre, qtbot, dossier):
    a, _ = dossier
    os.link(a, a.parent / 'double')
    w = fenetre(a)
    w.acceleration.ouvrir()
    d = w.acceleration.dialogue
    assert d.erreur.text() == textes.LIENS and not d.valider.isEnabled()


def test_e17_08_09_relue_sans_perdre_zoom_position_ni_reglages(fenetre, qtbot, dossier, monkeypatch):
    a, _ = dossier
    pixels = tifffile.imread(a)
    w = fenetre(a)
    v = w.vue
    v.un_pour_un(QPoint(100, 120))
    v.tourner(DROITE)
    v.regler(exposition=.5, contraste=20)
    pret(qtbot, w)
    avant = v.centre(), v.zoom(), v.pose, v.reglages
    ancienne, vides = v.image, []
    vider = v.vider
    monkeypatch.setattr(v, 'vider', lambda *x, **k: (vides.append(x), vider(*x, **k)))
    lancer(w)
    fini(qtbot, w)
    qtbot.waitUntil(lambda: v.image is not ancienne, timeout=5000)
    pret(qtbot, w)
    assert not vides and (v.centre(), v.zoom(), v.pose, v.reglages) == avant
    assert v.image.signature[1] == a.stat().st_size and not v.image.apercu
    assert w.flottants.avis.texte.text() == textes.ACCELERE.format('a.tif')
    with tifffile.TiffFile(a) as tif:    # ni la rotation ni les tons ne sont écrits
        assert np.array_equal(tif.pages.first.asarray(), pixels) and tif.pages.first.pages
    assert textes.ACCELERER_MENU not in entrees(w)


def test_e17_08_la_fenetre_reste_utilisable(fenetre, qtbot, dossier, retenu):
    a, b = dossier
    atteint, continuer = retenu
    w = fenetre(a)
    lancer(w)
    assert atteint.wait(10)
    assert not w.copies.possible() and not entrees(w)[textes.ACCELERER_MENU].isEnabled()
    qtbot.keyClick(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.navigation.courant == str(b)
    w.vue.un_pour_un()
    w.vue.regler(negatif=True)
    montree = w.vue.image
    assert w.flottants.avis.isVisible() and w.flottants.avis.annuler.isVisibleTo(w.flottants.avis)
    assert textes.ACCELERER_MENU not in entrees(w)
    continuer.set()
    fini(qtbot, w)
    assert w.vue.image is montree and w.navigation.courant == str(b) and w.vue.reglages.negatif
    with tifffile.TiffFile(a) as tif:
        assert tif.pages.first.pages


def test_e17_08_annulation_depuis_une_autre_image(fenetre, qtbot, dossier, retenu):
    a, _ = dossier
    avant = sha(a)
    atteint, continuer = retenu
    w = fenetre(a)
    lancer(w)
    assert atteint.wait(10)
    qtbot.keyClick(w, Qt.Key_Right)
    w.flottants.avis.annuler.click()
    continuer.set()
    fini(qtbot, w)
    assert w.flottants.avis.texte.text() == textes.ACCELERE_ANNULE.format('a.tif')
    assert sha(a) == avant and sorted(os.listdir(a.parent)) == ['a.tif', 'b.png']


def test_e17_08_fermeture_confirmee_puis_annulation_propre(fenetre, qtbot, dossier, retenu):
    a, _ = dossier
    avant = sha(a)
    atteint, continuer = retenu
    w = fenetre(a)
    lancer(w)
    assert atteint.wait(10)
    w.close()
    d = w.acceleration.fermeture
    assert w.isVisible() and d.isVisible() and d.annuler.text() == textes.CONTINUER and d.focusWidget() is d.annuler
    qtbot.keyClick(d, Qt.Key_Return)
    assert w.isVisible() and w.acceleration.occupe()
    w.close()
    threading.Timer(.2, continuer.set).start()
    w.acceleration.fermeture.valider.click()
    assert not w.isVisible() and sha(a) == avant and sorted(os.listdir(a.parent)) == ['a.tif', 'b.png']


def test_e17_07_original_remis_a_l_ouverture_du_dossier(fenetre, qtbot, dossier):
    a, b = dossier
    avant = sha(a)
    os.rename(a, f'{a}.depoli-original')
    w = fenetre(b)
    qtbot.waitUntil(lambda: a.exists(), timeout=5000)
    qtbot.waitUntil(lambda: w.flottants.avis.texte.text() == textes.ORIGINAL_REMIS.format('a.tif'), timeout=5000)
    assert sha(a) == avant and sorted(os.listdir(a.parent)) == ['a.tif', 'b.png']
    qtbot.waitUntil(lambda: str(a) in w.navigation.images, timeout=5000)


def test_e17_07_original_garde_nomme_sans_rien_supprimer(fenetre, qtbot, dossier):
    a, _ = dossier
    garde = a.parent / 'a.tif.depoli-original'
    garde.write_bytes(b'ancien')
    w = fenetre(a)
    qtbot.waitUntil(lambda: w.flottants.avis.texte.text() == textes.ORIGINAL_GARDE.format(garde.name), timeout=5000)
    assert garde.read_bytes() == b'ancien' and a.exists()
    assert w.flottants.avis.terminer.isVisibleTo(w.flottants.avis)
    w.flottants.avis.terminer.click()    # « ancien » n'est pas dans le fichier en place : il reste
    fini(qtbot, w)
    assert garde.read_bytes() == b'ancien'
    assert w.flottants.avis.texte.text().startswith(textes.ORIGINAL_CONSERVE.format(garde.name, ''))


def test_e17_14_terminer_apres_une_suppression_refusee(fenetre, qtbot, dossier, monkeypatch):
    a, _ = dossier
    garde = a.parent / 'a.tif.depoli-original'
    retirer = os.unlink

    def refus(chemin, *x, **k):
        if str(chemin) == str(garde):
            raise PermissionError(13, 'non')
        return retirer(chemin, *x, **k)

    w = fenetre(a)
    with monkeypatch.context() as m:
        m.setattr(os, 'unlink', refus)
        lancer(w)
        fini(qtbot, w)
    assert garde.exists() and w.flottants.avis.terminer.isVisibleTo(w.flottants.avis)
    w.flottants.avis.terminer.click()
    fini(qtbot, w)
    assert not garde.exists() and w.flottants.avis.texte.text() == textes.ORIGINAL_SUPPRIME.format(garde.name)


def test_e17_14_provisoire_abandonne_retire_a_la_visite_du_dossier(fenetre, qtbot, dossier, monkeypatch):
    a, b = dossier
    monkeypatch.setattr(remplacement, 'AGE', 0)
    partiel = a.parent / '.a.tif.depoli-acceleration.partiel'
    partiel.write_bytes(b'reste')
    fenetre(b)
    qtbot.waitUntil(lambda: not partiel.exists(), timeout=5000)
    assert sorted(os.listdir(a.parent)) == ['a.tif', 'b.png']
