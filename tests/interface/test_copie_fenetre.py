"""Enregistrer une copie depuis la fenêtre : dialogue, avis, annulation."""
import errno
import threading
import time

import fabrique
import numpy as np
import pytest
import tifffile
from conftest import attendre
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from depoli import copie, textes
from depoli.interface import menus
from depoli.lecture import fichier, zones
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V
from outils import fichiers_de, lire_tiff, pixels, ralentir, touche

EXIF = {1: lambda a: a, 2: np.fliplr, 3: lambda a: a[::-1, ::-1], 4: np.flipud, 5: lambda a: a.swapaxes(0, 1),
        6: lambda a: np.rot90(a, -1), 7: lambda a: a[::-1, ::-1].swapaxes(0, 1), 8: np.rot90}


GESTES = {DROITE: lambda a: np.rot90(a, -1), GAUCHE: np.rot90, MIROIR_H: np.fliplr, MIROIR_V: np.flipud}


@pytest.mark.parametrize('orientation', range(1, 9))
def test_orientations_et_rotations(ecrire, qtbot, fenetre, orientation):
    brut = fabrique.hasard(17, 29)
    source = ecrire('a.tif', brut, orientation=orientation, resolution=(300, 200), resolutionunit=2)
    w = fenetre(source)
    attendu = EXIF[orientation](brut)
    suite = (DROITE, DROITE, DROITE, MIROIR_H, DROITE, MIROIR_V, GAUCHE, GAUCHE, GAUCHE)
    for k, geste in enumerate(suite):
        w.vue.tourner(geste)
        attendu = GESTES[geste](attendu)
        sortie = copie.enregistrer(w.vue.image, source.parent / f'{k}.tif', w.vue.pose)
        a, balises_ = lire_tiff(sortie)
        assert np.array_equal(a, attendu), (k, geste)
        assert balises_.valueof(274) == 1
        transposee = attendu.shape[0] == 29
        assert balises_.valueof(282) == ((200, 1) if transposee else (300, 1)), (orientation, k)


def test_copie_conforme_a_l_ecran(ecrire, qtbot, fenetre):
    source = ecrire('a.tif', fabrique.hasard(90, 60))
    w = fenetre(source)
    touche(w, Qt.Key_R)
    touche(w, Qt.Key_H)
    w.vue.un_pour_un()
    ecran = pixels(w.vue.grab())
    a = lire_tiff(copie.enregistrer(w.vue.image, source.parent / 'c.tif', w.vue.pose))[0]
    ox, oy = w.vue.origine()
    assert np.abs(ecran[oy:oy + a.shape[0], ox:ox + a.shape[1]] - a).max() <= 1


def test_lue_par_zones(ecrire, qtbot, fenetre):
    a = fabrique.hasard(3000, 2000)
    source = ecrire('a.tif', a, tile=(256, 256), compression='adobe_deflate')
    image = fichier.charger(source, type('B', (threading.Event,), {'budget': 1 << 20})())
    assert isinstance(image, zones.ImageZones)
    sortie = copie.enregistrer(image, source.parent / 'c.tif', GAUCHE)
    assert np.array_equal(lire_tiff(sortie)[0], np.rot90(a))




def entree(w):
    menu = menus.menu_image(w, w.vue.rect().center())
    return next(a for a in menu.actions() if a.text() == textes.COPIE_MENU)


def finir(qtbot, w):
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=8000)


def test_dialogue(ecrire, qtbot, fenetre, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(60, 90, 3, np.uint16))
    ecrire('b.tif', fabrique.hasard(60, 90))
    w = fenetre(source)
    assert not w.flottants.puce.isVisible()
    w.vue.tourner(DROITE)
    w.vue.regler(exposition=.5)
    assert w.flottants.puce.isVisible() and w.flottants.b_copie.isEnabled()
    w.flottants.b_copie.click()
    d = w.copies.dialogue
    assert d.isVisible() and d.c_rotation.isChecked() and d.c_rotation.isEnabled()
    assert d.c_tons.isEnabled() and not d.c_tons.isChecked()
    assert d.resume.text() == 'Rotation de 90° à droite, exposition +0,5 IL'
    assert d.destination == str(source.parent / 'a_copie.tif')
    assert d.format.text().startswith('TIFF 16 bits, sans perte')
    assert d.focusWidget() is d.annuler
    assert d.choix() == (DROITE, None)
    options = []

    def faux_dialogue(dialogue):
        options.append((dialogue.options(), dialogue.acceptMode(), dialogue.selectedFiles()))
        dialogue.selectFile(str(source.parent / 'b.tif'))
        return True

    monkeypatch.setattr(QFileDialog, 'exec', faux_dialogue)
    d.changer.click()
    assert options[0][0] & QFileDialog.DontConfirmOverwrite and options[0][1] == QFileDialog.AcceptSave
    assert options[0][2] == [str(source.parent / 'a_copie.tif')]
    assert not d.valider.isEnabled() and d.erreur.text() == textes.NOM_PRIS
    d.annuler.click()
    assert not d.isVisible() and not w.copies.ecriture.occupe() and fichiers_de(source.parent) == ['a.tif', 'b.tif']


def test_de_la_pastille_a_la_liste(ecrire, qtbot, fenetre):
    a = fabrique.hasard(60, 90)
    source = ecrire('a.tif', a)
    ecrire('b.tif', a)
    w = fenetre(source)
    w.vue.tourner(MIROIR_H)
    w.flottants.b_copie.click()
    w.copies.dialogue.valider.click()
    assert (w.flottants.avis.isVisible()
            and w.flottants.avis.texte.text() == textes.COPIE_EN_COURS and w.flottants.avis.annuler.isVisible())
    finir(qtbot, w)
    assert w.flottants.avis.texte.text() == 'Copie enregistrée : a_copie.tif' and w.flottants.avis.minuterie.isActive()
    qtbot.waitUntil(lambda: w.haut.position.text() == '1 / 3', timeout=5000)
    assert w.navigation.courant == str(source) and w.vue.image.chemin == str(source) and w.vue.pose == MIROIR_H
    assert np.array_equal(lire_tiff(source.parent / 'a_copie.tif')[0], np.fliplr(a))


def test_case_des_tons(ecrire, qtbot, fenetre):
    a = fabrique.hasard(40, 50)
    source = ecrire('a.tif', a)
    w = fenetre(source)
    w.vue.regler(negatif=True)
    w.copies.ouvrir()
    d = w.copies.dialogue
    assert not d.c_rotation.isEnabled() and not d.c_rotation.isChecked() and not d.c_tons.isChecked()
    assert d.format.text().startswith('TIFF 8 bits, sans perte')
    d.c_tons.setChecked(True)
    assert d.format.text().startswith('TIFF 16 bits, sans perte')
    d.valider.click()
    finir(qtbot, w)
    lu = lire_tiff(source.parent / 'a_copie.tif')[0]
    assert lu.dtype == np.uint16 and np.abs(lu.astype(int) - (255 - a.astype(int)) * 257).max() <= 1


def test_entree_du_menu_et_cote_actif(ecrire, qtbot, fenetre):
    a = ecrire('a.tif', fabrique.hasard(40, 50))
    b = ecrire('b.tif', fabrique.hasard(40, 50, graine=3))
    w = fenetre(a)
    w.comparer(str(b))
    attendre(qtbot, w)
    assert entree(w).isEnabled() and w.vue.actif == 1
    entree(w).trigger()
    assert w.copies.dialogue.destination == str(a.parent / 'b_copie.tif')
    w.copies.dialogue.valider.click()
    finir(qtbot, w)
    assert np.array_equal(lire_tiff(a.parent / 'b_copie.tif')[0], tifffile.imread(b))


def test_aucune_touche_n_enregistre(ecrire, qtbot, fenetre):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)
    w.vue.tourner(DROITE)
    for mods in (Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier, Qt.ControlModifier | Qt.ShiftModifier):
        for cle in (Qt.Key_S, Qt.Key_E, Qt.Key_W, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            touche(w, cle, mods)
    assert w.copies.dialogue is None and fichiers_de(source.parent) == ['a.tif']


def test_indisponible(ecrire, qtbot, fenetre, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)
    image = w.vue.image
    for champ, valeur in (('apercu_appareil', 'NEF'), ('apercu', (2, 2))):
        setattr(image, champ, valeur)
        w._etat_outils()
        assert not w.copies.possible() and not entree(w).isEnabled() and not w.flottants.b_copie.isEnabled()
        with pytest.raises(copie.Echec):
            copie.enregistrer(image, tmp_path / 'c.tif')
        setattr(image, champ, '' if champ == 'apercu_appareil' else None)
    assert entree(w).isEnabled() and fichiers_de(tmp_path) == ['a.tif']


@pytest.mark.parametrize('comment', ['annuler', 'fermer'])
def test_annuler_ou_fermer(ecrire, qtbot, fenetre, monkeypatch, comment):
    source = ecrire('a.tif', fabrique.hasard(6000, 1000))
    w = fenetre(source)
    commence = threading.Event()
    ralentir(monkeypatch, lambda: (commence.set(), time.sleep(.1)), 1)
    w.copies.ouvrir()
    w.copies.dialogue.valider.click()
    assert not w.copies.possible()
    assert commence.wait(5)
    assert any(n.endswith('.partiel') and n.startswith('.a_copie.depoli-') for n in fichiers_de(source.parent))
    if comment == 'annuler':
        w.flottants.avis.annuler.click()
        finir(qtbot, w)
        assert not w.flottants.avis.isVisible()
    else:
        w.close()
    assert fichiers_de(source.parent) == ['a.tif']


def test_message_d_echec(ecrire, qtbot, fenetre, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)

    def plein():
        raise OSError(errno.ENOSPC, 'plein')

    ralentir(monkeypatch, plein, 1)
    w.copies.ouvrir()
    w.copies.dialogue.valider.click()
    finir(qtbot, w)
    assert (w.flottants.avis.texte.text() == 'Copie non enregistrée : Disque plein'
            and w.flottants.avis.fermer.isVisible())
