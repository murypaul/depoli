"""Lot 24 dans la fenêtre : « Où », la case « Garder », la confirmation, puis ce qui revient au repos."""
import hashlib
import os
import threading

import fabrique
import imagecodecs
import numpy as np
import pytest
import tifffile
from conftest import attendre
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from depoli import acceleration, cadre, formats_copie, inventaire, original, remplacement, rendu, textes
from depoli.interface import menus
from depoli.interface.acceleration import Choix
from depoli.interface.vue import Vue
from depoli.orientation import DROIT, DROITE, GAUCHE, MIROIR_H, MIROIR_V, composer, poser


@pytest.fixture(autouse=True)
def _sans_attente(monkeypatch):
    monkeypatch.setattr(remplacement, 'ATTENTE', 0)
    monkeypatch.setattr(acceleration, 'JEUNE', 0)


def sha(chemin):
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def noms(dossier):
    return sorted(os.listdir(dossier))


def fabriquer(tmp_path, nom='a.tif', a=None):
    chemin = tmp_path / nom
    a = fabrique.hasard(60, 90) if a is None else a
    if chemin.suffix == '.tif':
        tifffile.imwrite(chemin, a, photometric='rgb')
    else:
        chemin.write_bytes({'.png': imagecodecs.png_encode, '.jpg': imagecodecs.jpeg8_encode,
                            '.bmp': None}[chemin.suffix](a))
    return chemin


def ouvrir(w):
    w.copies.ouvrir()
    return w.copies.dialogue


def pret(qtbot, d):
    """Attend les métadonnées, et l'examen de l'original, que la copie n'attend pas."""
    qtbot.waitUntil(lambda: not d.attente.isVisible() and not d._refus_original()[1], timeout=5000)


def sur_original(qtbot, w):
    d = ouvrir(w)
    pret(qtbot, d)
    d.ou.boutons['original'].click()
    assert d.sur == 'original'
    pret(qtbot, d)
    return d


def valider(qtbot, w, d):
    d.valider.click()
    finir(qtbot, w)


def finir(qtbot, w):
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=15000)
    attendre(qtbot, w)


def rechargee(qtbot, w, forme, k=0):
    qtbot.waitUntil(lambda: w.vue.images[k] is not None and w.vue.images[k].valeurs.shape[:2] == forme, timeout=8000)


def test_e24_01_une_copie_par_defaut_puis_l_original(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    assert textes.COPIE_MENU == 'Enregistrer…'
    assert textes.COPIE_MENU in [a.text() for a in menus.menu_image(w, w.vue.rect().center()).actions()]
    d = ouvrir(w)
    assert d.windowTitle() == textes.ENREGISTRER and d.ou.boutons['copie'].isChecked()
    assert d.valider.text() == textes.COPIE_VALIDER and not d.rangee_garde.isVisible()
    d.formats.boutons['png'].click()
    pret(qtbot, d)
    d.ou.boutons['original'].click()
    pret(qtbot, d)
    assert d.valider.text() == textes.ORIGINAL_VALIDER and d.cle == 'tif' and d.destination == str(source)
    assert [c for c, b in d.formats.boutons.items() if b.isEnabled()] == ['tif'] and not d.changer.isVisible()
    assert d.fichier.complet == textes.COPIE_FICHIER.format('a.tif')
    d.ou.boutons['copie'].click()    # le choix fait pour la copie revient
    assert d.cle == 'png' and d.destination == str(tmp_path / 'a_copie.png') and d.changer.isVisible()
    d.ou.boutons['original'].click()
    d.reject()
    assert ouvrir(w).sur == 'copie' and noms(tmp_path) == ['a.tif']    # à chaque ouverture


def test_e24_02_garder_coche_a_chaque_ouverture(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    (tmp_path / 'a_original.tif').write_bytes(b'x')
    w = fenetre(source)
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    assert d.c_garder.isChecked() and d.nom_garde.complet == 'a_original_2.tif'
    d.c_garder.setChecked(False)
    assert not d.nom_garde.isVisible()
    d.reject()
    assert sur_original(qtbot, w).c_garder.isChecked()


def test_e24_02_remplacement_et_avis(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    a = tifffile.imread(source)
    empreinte = sha(source)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    valider(qtbot, w, d)
    assert d.confirmation is None and noms(tmp_path) == ['a.tif', 'a_original.tif']
    assert sha(tmp_path / 'a_original.tif') == empreinte
    assert np.array_equal(tifffile.imread(source), np.rot90(a, -1))
    assert w.flottants.avis.texte.text() == 'Original remplacé : a.tif. Original gardé : a_original.tif'
    qtbot.waitUntil(lambda: w.haut.position.text() == '1 / 2', timeout=5000)
    assert w.navigation.courant == str(source)


def test_e24_03_confirmation(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path, 'a.jpg')
    empreinte = sha(source)
    w = fenetre(source)
    w.vue.regler(negatif=True)
    w.vue.rognage.activer(True)
    w.vue.rognage.poser_vu(cadre.Cadre(0, 0, 40, 30))
    d = sur_original(qtbot, w)
    d.c_tons.setChecked(True)
    d.c_garder.setChecked(False)
    d.valider.click()
    c = d.confirmation
    assert c.isVisible() and c.titre.text() == textes.PERTE_TITRE
    lignes = [x.text() for x in c.lignes]
    assert lignes[:4] == [textes.PERTE_NOTE.format('a.jpg'), textes.PERTE_PIXELS, textes.PERTE_TONS,
                          textes.PERTE_JPEG]
    assert c.valider.text() == textes.PERTE_VALIDER and c.focusWidget() is c.annuler
    for cle in (Qt.Key_Return, Qt.Key_Enter):    # Entrée suit le choix : Annuler
        QTest.keyClick(c.annuler, cle)
        assert not w.copies.ecriture.occupe() and sha(source) == empreinte
        if c.isVisible():
            continue
        d.valider.click()
        c = d.confirmation
    c.annuler.click()
    assert d.isVisible() and not w.copies.ecriture.occupe() and noms(tmp_path) == ['a.jpg']
    d.valider.click()
    d.confirmation.valider.click()
    assert not d.isVisible()
    finir(qtbot, w)
    assert noms(tmp_path) == ['a.jpg'] and sha(source) != empreinte
    assert w.flottants.avis.texte.text() == textes.ORIGINAL_REMPLACE.format('a.jpg')


def test_e24_03_entree_n_ecrit_pas(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    for cible in (lambda d: d.c_garder, lambda d: d.c_rotation, lambda d: d.ou.boutons['original'],
                  lambda d: d.formats.boutons['tif'], lambda d: d.annuler):
        d = sur_original(qtbot, w)
        d.activateWindow()
        qtbot.waitUntil(d.isActiveWindow)    # Qt choisit alors un bouton par défaut
        cible(d).setFocus()
        QTest.keyClick(cible(d), Qt.Key_Return)    # depuis une case : le bouton par défaut est « Annuler »
        assert not w.copies.ecriture.occupe() and d.result() == 0
        d.reject()
    assert noms(tmp_path) == ['a.tif']


def test_entree_n_ecrit_pas_une_copie(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path))
    w.vue.tourner(DROITE)
    d = ouvrir(w)
    pret(qtbot, d)
    d.activateWindow()
    qtbot.waitUntil(d.isActiveWindow)
    d.c_rotation.setFocus()
    QTest.keyClick(d.c_rotation, Qt.Key_Return)
    assert not w.copies.ecriture.occupe() and d.result() == 0 and noms(tmp_path) == ['a.tif']
    d = ouvrir(w)
    pret(qtbot, d)
    d.activateWindow()
    qtbot.waitUntil(d.isActiveWindow)
    d.valider.setFocus()    # choisi au clavier : Entrée écrit
    QTest.keyClick(d.valider, Qt.Key_Return)
    finir(qtbot, w)
    assert noms(tmp_path) == ['a.tif', 'a_copie.tif']


def test_entree_ne_lance_pas_l_acceleration_d_un_dossier(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path))
    d = Choix(w)
    qtbot.addWidget(d)
    d.ajouter(str(tmp_path / 'a.tif'), 1000, 100, '', [])
    d.finir()
    d.show()
    d.activateWindow()
    qtbot.waitUntil(d.isActiveWindow)
    case = d.cases[0][0]
    case.setChecked(True)
    assert d.valider.isEnabled()
    case.setFocus()
    QTest.keyClick(case, Qt.Key_Return)
    assert d.result() == 0 and not d.isVisible()


@pytest.mark.parametrize('cas', ['bmp', 'palette', 'lien', 'extension'])
def test_e24_07_grise_avec_sa_cause(fenetre, qtbot, tmp_path, cas):
    from PIL import Image

    if cas == 'bmp':
        source = tmp_path / 'a.bmp'
        Image.fromarray(fabrique.hasard(30, 40)).save(source)
        cause = textes.ORIGINAL_FORMAT.format('BMP')
    elif cas == 'palette':
        source = tmp_path / 'a.png'
        Image.fromarray(fabrique.hasard(30, 40)).convert('P').save(source)
        cause = textes.ORIGINAL_PALETTE
    elif cas == 'lien':
        source = tmp_path / 'l.tif'
        source.symlink_to(fabriquer(tmp_path))
        cause = textes.LIEN
    else:
        source = tmp_path / 'a.jpg'
        source.write_bytes(imagecodecs.png_encode(fabrique.hasard(30, 40)))
        cause = textes.ORIGINAL_EXTENSION.format('PNG')
    w = fenetre(source)
    w.vue.tourner(DROITE)
    d = ouvrir(w)
    pret(qtbot, d)
    b = d.ou.boutons['original']
    assert not b.isEnabled() and b.toolTip() == cause
    assert d.refus_original.text() == textes.ORIGINAL_REFUS.format(cause[0].lower() + cause[1:])
    assert d.valider.isEnabled() and d.sur == 'copie'


def test_e24_07_examen_hors_de_l_interface(fenetre, qtbot, tmp_path, monkeypatch):
    w = fenetre(fabriquer(tmp_path))
    libre, fils, vrai = threading.Event(), [], original.examiner

    def lent(chemin):
        fils.append(threading.current_thread())
        libre.wait(10)
        return vrai(chemin)

    monkeypatch.setattr(original, 'examiner', lent)
    w.vue.tourner(DROITE)
    d = ouvrir(w)
    assert not d.ou.boutons['original'].isEnabled() and d.refus_original.text() == textes.ORIGINAL_EXAMEN
    assert d.valider.isEnabled()    # la copie n'attend pas
    libre.set()
    qtbot.waitUntil(d.ou.boutons['original'].isEnabled, timeout=5000)
    assert fils[0] is not threading.main_thread()


def test_e24_08_rien_a_enregistrer(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path))
    d = ouvrir(w)
    pret(qtbot, d)
    assert not d.ou.boutons['original'].isEnabled()
    assert d.ou.boutons['original'].toolTip() == textes.RIEN_A_ENREGISTRER
    d.reject()
    w.vue.regler(exposition=.5)    # des tons, non cochés d'avance : « L'original » reste à choisir
    d = sur_original(qtbot, w)
    assert not d.valider.isEnabled() and d.erreur.text() == textes.RIEN_A_ENREGISTRER
    d.c_tons.setChecked(True)
    assert d.valider.isEnabled()
    assert textes.PASSE_16.format(8) in d.avertissements.text()


def test_e24_09_rotation_ecrite_tons_non_coches(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    a = tifffile.imread(source)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    w.vue.regler(negatif=True)
    valider(qtbot, w, sur_original(qtbot, w))
    rechargee(qtbot, w, (90, 60))
    assert w.vue.pose == DROIT and w.vue.reglages == rendu.Reglages(negatif=True)
    assert np.array_equal(w.vue.image.valeurs, np.rot90(a, -1))    # relue


def test_e24_09_tons_et_cadre_ecrits(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    w.vue.regler(negatif=True)
    w.vue.rognage.activer(True)
    w.vue.rognage.poser_vu(cadre.Cadre(5, 5, 40, 30))
    d = sur_original(qtbot, w)
    d.c_tons.setChecked(True)
    valider(qtbot, w, d)
    rechargee(qtbot, w, (30, 40))
    assert w.vue.reglages == rendu.NEUTRE and w.vue.rognage.cadre is None and not w.vue.rognage.cadres


def test_e24_09_cadre_non_coche_suit_la_pose(fenetre, qtbot, tmp_path):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    w.vue.rognage.activer(True)
    w.vue.rognage.poser_vu(cadre.Cadre(0, 0, 20, 30))
    avant = w.vue.rognage.vu()
    w.vue.rognage.activer(False)
    d = sur_original(qtbot, w)
    d.c_cadre.setChecked(False)
    valider(qtbot, w, d)
    rechargee(qtbot, w, (90, 60))
    assert w.vue.rognage.cadre == avant


@pytest.mark.parametrize('lie', [True, False])
def test_e24_09_des_deux_cotes(fenetre, qtbot, tmp_path, lie):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    w.comparer(str(source))
    attendre(qtbot, w)
    w.vue.lier(lie)
    w.vue.tourner(DROITE)
    if not lie:
        w.vue.activer(0)
        w.vue.tourner(DROITE)
    valider(qtbot, w, sur_original(qtbot, w))
    for k in (0, 1):
        rechargee(qtbot, w, (90, 60), k)
        assert w.vue.aides[k].pose == DROIT


@pytest.mark.parametrize('garder', [False, True], ids=['sans K', 'K'])
def test_e24_09_passe_a_une_autre_image(fenetre, qtbot, tmp_path, monkeypatch, garder):
    source = fabriquer(tmp_path)
    fabriquer(tmp_path, 'b.tif', fabrique.hasard(50, 70, graine=2))
    w = fenetre(source)
    if garder:
        w.basculer_garder()
    qtbot.waitUntil(lambda: len(w.navigation.images) == 2)
    libre = threading.Event()
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'preuve' and libre.wait(10))
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    d.valider.click()
    w.navigation.aller(1)
    attendre(qtbot, w)
    libre.set()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=15000)
    QApplication.processEvents()
    if garder:
        assert w.vue.pose == DROITE    # l'autre image garde ce qui est à l'écran
    w.navigation.aller(index=0)    # `_original` est entré dans le dossier
    rechargee(qtbot, w, (90, 60))
    assert w.navigation.courant == str(source) and w.vue.pose == DROIT


def test_e24_09_jamais_deux_ecritures(fenetre, qtbot, tmp_path, monkeypatch):
    source = fabriquer(tmp_path)
    w = fenetre(source)
    libre = threading.Event()
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'preuve' and libre.wait(10))
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    d.valider.click()
    assert not w.copies.possible() and not w.acceleration.libre()
    assert not w.acceleration.ajoutable(str(source))
    libre.set()
    finir(qtbot, w)
    assert w.copies.possible()


def test_e24_04_echec_dit_et_annulation(fenetre, qtbot, tmp_path, monkeypatch):
    source = fabriquer(tmp_path)
    empreinte = sha(source)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'preuve' and os.utime(source, ns=(1, 1)))
    valider(qtbot, w, sur_original(qtbot, w))
    assert w.flottants.avis.texte.text() == textes.ORIGINAL_ECHEC.format(textes.ORIGINAL_CHANGE)
    assert w.vue.pose == DROITE and sha(source) == empreinte and noms(tmp_path) == ['a.tif']
    rechargee(qtbot, w, (60, 90))
    libre = threading.Event()
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'ecrit' and libre.wait(10))
    d = sur_original(qtbot, w)
    d.valider.click()
    w.copies.avis.annuler.click()
    libre.set()
    finir(qtbot, w)
    assert sha(source) == empreinte and noms(tmp_path) == ['a.tif']


def test_e24_10_terminer_nomme_l_original(fenetre, qtbot, tmp_path):
    """Après un arrêt, les deux fichiers sont là : « Terminer » nomme l'original, sans le supprimer."""
    source = fabriquer(tmp_path)
    empreinte = sha(source)
    garde = tmp_path / 'a.tif.depoli-original'
    os.rename(source, garde)
    fabriquer(tmp_path, a=fabrique.hasard(20, 30, graine=5))
    remplacement.marquer(str(source))
    w = fenetre(source)
    qtbot.waitUntil(lambda: w.flottants.avis.terminer.isVisible(), timeout=5000)
    w.flottants.avis.terminer.click()
    qtbot.waitUntil(lambda: not w.acceleration.occupe(), timeout=8000)
    assert noms(tmp_path) == ['a.tif', 'a_original.tif'] and sha(tmp_path / 'a_original.tif') == empreinte
    assert w.flottants.avis.texte.text() == textes.ORIGINAL_NOMME.format('a_original.tif')


def test_e24_11_nomme_avant_d_ecrire_copie_tiff_comprise(fenetre, qtbot, tmp_path):
    tifffile.imwrite(tmp_path / 'a.tif', fabrique.hasard(40, 60), photometric='rgb',
                     extratags=[(65000, 2, 0, 'prive', True)])
    w = fenetre(tmp_path / 'a.tif')
    d = ouvrir(w)
    pret(qtbot, d)
    voulu = textes.NON_REPRIS.format(textes.PRIVEES)
    qtbot.waitUntil(lambda: voulu in d.avertissements.text(), timeout=5000)
    assert d.cle == 'tif' and d.valider.isEnabled()
    d.formats.boutons['png'].click()
    pret(qtbot, d)
    assert voulu in d.avertissements.text()
    d.reject()
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    assert voulu in d.avertissements.text()
    d.c_garder.setChecked(False)
    d.valider.click()
    assert voulu in [x.text() for x in d.confirmation.lignes]


def test_e24_11_rien_a_nommer_pour_un_jpeg_seulement_tourne(fenetre, qtbot, tmp_path):
    from PIL import Image

    Image.fromarray(fabrique.hasard(40, 60)).save(tmp_path / 'a.jpg', comment=b'x')
    w = fenetre(tmp_path / 'a.jpg')
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    dates = original.examiner(str(tmp_path / 'a.jpg')).mentions    # date de création, sur la plupart des disques
    assert textes.SANS_RECOMPRESSION in d.format.text() and not d.avertissements.isVisible()
    d.c_garder.setChecked(False)
    d.valider.click()
    assert [x.text() for x in d.confirmation.lignes] == [textes.PERTE_NOTE.format('a.jpg'), *dates]
    assert formats_copie.de_l_original(w.vue.image) == 'jpg'


def test_e24_11_date_de_creation_seulement_sans_garde(fenetre, qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(acceleration, 'mentions_de', lambda *a: [textes.CREATION, textes.PROPRIETAIRE])
    w = fenetre(fabriquer(tmp_path))
    w.vue.tourner(DROITE)
    d = sur_original(qtbot, w)
    assert textes.PROPRIETAIRE in d.avertissements.text() and textes.CREATION not in d.avertissements.text()
    d.c_garder.setChecked(False)
    assert textes.CREATION not in d.avertissements.text()
    d.valider.click()
    lignes = [x.text() for x in d.confirmation.lignes]
    assert textes.CREATION in lignes and textes.PROPRIETAIRE in lignes


def test_e24_11_copie_tiff_attend_l_inventaire(fenetre, qtbot, tmp_path, monkeypatch):
    libre, vrai = threading.Event(), inventaire.inventorier

    def lent(chemin):
        libre.wait(10)
        return vrai(chemin)

    monkeypatch.setattr(inventaire, 'inventorier', lent)
    w = fenetre(fabriquer(tmp_path))
    d = ouvrir(w)
    assert d.cle == 'tif' and d.attente.isVisible() and not d.valider.isEnabled()
    libre.set()
    pret(qtbot, d)
    assert d.valider.isEnabled()


# E24.4 : pas d'écriture par morceaux sur l'original
def test_e24_04_ouverture_rapide_absente_sur_l_original(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path))
    w.vue.tourner(DROITE)
    d = ouvrir(w)
    pret(qtbot, d)
    d.c_rapide.setChecked(True)
    assert d.rapide()
    d.ou.boutons['original'].click()
    pret(qtbot, d)
    assert not d.c_rapide.isVisible() and not d.rapide() and d.c_garder.isVisible()
    valider(qtbot, w, d)
    with tifffile.TiffFile(tmp_path / 'a.tif') as tif:
        assert not tif.pages.first.is_tiled and not tif.pages.first.pages


def test_e24_07_hors_memoire(fenetre, qtbot, tmp_path, monkeypatch):
    from depoli import systeme
    from depoli.lecture import fichier, memoire

    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.lisse(2000, 3000), photometric='rgb', rowsperstrip=1, compression='deflate')
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 20_000_000)
    monkeypatch.setattr(fichier, 'DIRECT', 0)
    w = fenetre(source)
    w.copies.ouvrir()
    d = w.copies.dialogue
    b = d.ou.boutons['original']
    assert w.vue.image is None and not b.isEnabled() and b.toolTip() == textes.FORMAT_GRAND


# E24.9 : ce qui change à l'écran pendant l'écriture
POSES = {'droit': [], 'droite': [DROITE], 'demi': [DROITE, DROITE], 'gauche': [GAUCHE], 'miroir_h': [MIROIR_H],
         'miroir_v': [MIROIR_V], 'transposee': [MIROIR_H, GAUCHE], 'antitransposee': [MIROIR_H, DROITE]}


@pytest.mark.parametrize('ecrite', POSES)
@pytest.mark.parametrize('courante', POSES)
def test_e24_09_ecart_exact_des_64_couples(qtbot, ecrite, courante):
    a = np.arange(12).reshape(3, 4, 1)
    vue, temoin = Vue(), Vue()
    qtbot.addWidget(vue)
    qtbot.addWidget(temoin)
    for t in POSES[ecrite]:
        vue.tourner(t)
    pose = vue.pose
    vue.porter(pose)
    # pendant l'écriture : des gestes mènent de la pose écrite à la pose courante
    gestes = [GAUCHE if t == DROITE else DROITE if t == GAUCHE else t for t in reversed(POSES[ecrite])]
    gestes += POSES[courante]
    for t in gestes:
        vue.tourner(t)
    voulue = vue.pose
    assert np.array_equal(poser(a, voulue), poser(a, _pose_de(POSES[courante])))
    vue.au_repos([0], pose, None)
    assert np.array_equal(poser(poser(a, pose), vue.pose), poser(a, voulue))    # même image à l'écran
    assert vue._pose_commune == vue.pose
    # les retournements sont ceux qu'auraient donnés les mêmes gestes depuis le fichier écrit
    if pose != DROIT:
        for t in gestes:
            temoin.tourner(t)
        assert vue.miroirs == temoin.miroirs and vue.pose == temoin.pose


def _pose_de(gestes):
    pose = DROIT
    for t in gestes:
        pose = composer(t, pose)
    return pose


def pendant(monkeypatch, qtbot, w, gestes, tons=False):
    """Enregistre sur l'original, fait `gestes` pendant l'écriture, puis la laisse finir."""
    libre = threading.Event()
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'preuve' and libre.wait(10))
    d = sur_original(qtbot, w)
    d.c_tons.setChecked(tons)
    d.valider.click()
    gestes()
    libre.set()
    finir(qtbot, w)
    monkeypatch.setattr(original, 'JALON', lambda pas: None)


def test_e24_09_tourner_pendant_l_ecriture_puis_reenregistrer(fenetre, qtbot, tmp_path, monkeypatch):
    source = fabriquer(tmp_path)
    a = tifffile.imread(source)
    w = fenetre(source)
    w.vue.tourner(DROITE)
    pendant(monkeypatch, qtbot, w, lambda: w.vue.tourner(DROITE))
    rechargee(qtbot, w, (90, 60))
    assert w.vue.pose == DROITE    # un seul quart de tour reste, pas deux
    valider(qtbot, w, sur_original(qtbot, w))
    rechargee(qtbot, w, (60, 90))
    assert w.vue.pose == DROIT and np.array_equal(tifffile.imread(source), np.rot90(a, -2))


def test_e24_09_regler_pendant_l_ecriture_puis_reenregistrer(fenetre, qtbot, tmp_path, monkeypatch):
    source = fabriquer(tmp_path)
    a = tifffile.imread(source)
    w = fenetre(source)
    w.vue.regler(negatif=True)
    pendant(monkeypatch, qtbot, w, lambda: w.vue.regler(exposition=1.0), tons=True)
    rechargee(qtbot, w, (60, 90))
    qtbot.waitUntil(lambda: w.vue.image.valeurs.dtype == np.uint16, timeout=8000)
    assert w.vue.reglages == rendu.NEUTRE
    premier = tifffile.imread(source)
    assert np.abs(premier.astype(int) - (255 - a.astype(int)) * 257).max() <= 40
    w.vue.tourner(DROITE)
    valider(qtbot, w, sur_original(qtbot, w))
    rechargee(qtbot, w, (90, 60))
    assert np.array_equal(tifffile.imread(source), np.rot90(premier, -1))    # pas de négatif une seconde fois


@pytest.mark.parametrize('garder', [False, True], ids=['sans K', 'K'])
@pytest.mark.parametrize('retour', ['avant la fin', 'apres la fin'])
def test_e24_09_retour_sur_l_image(fenetre, qtbot, tmp_path, monkeypatch, garder, retour):
    source = fabriquer(tmp_path)
    fabriquer(tmp_path, 'b.tif', fabrique.hasard(50, 70, graine=2))
    w = fenetre(source)
    if garder:
        w.basculer_garder()
    qtbot.waitUntil(lambda: len(w.navigation.images) == 2)
    w.vue.tourner(DROITE)

    def gestes():
        w.navigation.aller(1)
        attendre(qtbot, w)
        if garder:
            w.vue.tourner(DROITE)    # sur l'autre image
        if retour == 'avant la fin':
            w.navigation.aller(-1)
            attendre(qtbot, w)

    pendant(monkeypatch, qtbot, w, gestes)
    if retour == 'apres la fin':
        w.navigation.aller(index=0)
    rechargee(qtbot, w, (90, 60))
    assert w.navigation.courant == str(source) and w.vue.pose == (DROITE if garder else DROIT)


@pytest.mark.parametrize('lie', [True, False], ids=['lie', 'delie'])
@pytest.mark.parametrize('memes', [True, False], ids=['meme image', 'deux images'])
def test_e24_09_comparaison_pendant_l_ecriture(fenetre, qtbot, tmp_path, monkeypatch, lie, memes):
    source = fabriquer(tmp_path)
    autre = fabriquer(tmp_path, 'b.tif', fabrique.hasard(50, 70, graine=2))
    w = fenetre(source)
    w.comparer(str(source if memes else autre))
    attendre(qtbot, w)
    w.vue.activer(0)
    w.vue.lier(lie)
    w.vue.tourner(DROITE)
    if not lie and memes:
        w.vue.activer(1)
        w.vue.tourner(DROITE)
        w.vue.activer(0)

    def gestes():
        w.vue.tourner(DROITE)
        w.vue.regler(exposition=1.0)

    pendant(monkeypatch, qtbot, w, gestes)
    rechargee(qtbot, w, (90, 60), 0)
    assert w.vue.aides[0].pose == DROITE and w.vue.aides[0].reglages.exposition == 1.0    # tons non écrits
    if memes:
        rechargee(qtbot, w, (90, 60), 1)
        assert w.vue.aides[1].pose == (DROITE if lie else DROIT)
    else:    # l'autre image n'a pas été réécrite
        assert w.vue.aides[1].pose == ((-1, 0, 0, -1) if lie else DROIT)
