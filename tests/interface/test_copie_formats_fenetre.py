"""Lot 23 : le dialogue « Enregistrer une copie »."""
import threading

import fabrique
import imagecodecs
import numpy as np
import pytest
import tifffile
from PIL import Image
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from depoli import cadre, formats_copie, textes
from depoli.interface.enregistrement import Dialogue
from depoli.lecture import balises
from depoli.orientation import DROITE


def ouvrir(w):
    w.copies.ouvrir()
    return w.copies.dialogue


def lu(qtbot, d):
    """Attend les métadonnées."""
    qtbot.waitUntil(lambda: not d.attente.isVisible(), timeout=5000)


def ecrire_copie(qtbot, w, d):
    with qtbot.waitSignal(w.copies.ecrit, timeout=10000) as signal:
        d.accept()
    return signal.args[0]


def presser(d, cle):
    QTest.keyClick(QApplication.focusWidget() or d, cle)


def fabriquer(tmp_path, nom):
    a = fabrique.hasard(40, 60)
    chemin = tmp_path / nom
    if nom.endswith('.tif'):
        tifffile.imwrite(chemin, a, photometric='rgb')
    elif nom.endswith('.jxl'):
        chemin.write_bytes(imagecodecs.jpegxl_encode(a, lossless=True))
    elif nom.endswith('.jp2'):
        chemin.write_bytes(imagecodecs.jpeg2k_encode(a, level=0, codecformat='jp2'))
    else:
        Image.fromarray(a).save(chemin, **({'lossless': True} if nom.endswith('.webp') else {}))
    return chemin


ORIGINAUX = [('a.tif', 'tif'), ('a.png', 'png'), ('a.jxl', 'jxl'), ('a.jp2', 'jp2'), ('a.webp', 'webp'),
             ('a.jpg', 'jpg'), ('a.JPEG', 'jpg'), ('a.bmp', 'tif'), ('a.gif', 'tif')]


@pytest.mark.parametrize('nom,cle', ORIGINAUX)
def test_e23_01_format_propose(fenetre, qtbot, tmp_path, nom, cle):
    w = fenetre(fabriquer(tmp_path, nom))
    d = ouvrir(w)
    lu(qtbot, d)
    assert [b.text() for b in d.formats.boutons.values()] == ['TIFF', 'PNG', 'JPEG XL', 'JPEG 2000', 'WebP', 'JPEG']
    assert [f for f, b in d.formats.boutons.items() if b.isChecked()] == [cle] and d.valider.isEnabled()
    ext = nom[1:] if cle != 'tif' else '.tif'
    assert d.destination == str(tmp_path / f'a_copie{ext}')    # l'extension de l'original


def test_e23_01_original_qui_ne_porte_pas(fenetre, qtbot, tmp_path, monkeypatch):
    monkeypatch.setitem(formats_copie.COTE_MAXI, 'png', 50)
    w = fenetre(fabriquer(tmp_path, 'a.png'))
    d = ouvrir(w)
    assert d.cle == 'tif' and d.destination.endswith('a_copie.tif')
    assert not d.formats.boutons['png'].isEnabled()
    d.reject()
    # rognée sous la limite, le format de l'original revient
    d = Dialogue(w, w.vue.image, w.vue.pose, w.vue.reglages, cadre=cadre.Cadre(0, 0, 20, 10), rogner=True)
    assert d.cle == 'png' and d.destination.endswith('a_rognage.png')
    d.c_cadre.setChecked(False)
    assert d.cle == 'tif' and d.destination.endswith('a_copie.tif')


def test_e23_02_nom_tape(fenetre, qtbot, tmp_path, monkeypatch):
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    d = ouvrir(w)
    monkeypatch.setattr(d, 'demander_destination', lambda: str(tmp_path / 'b.png'))
    d.choisir()
    assert d.cle == 'png' and d.formats.boutons['png'].isChecked()
    d.formats.boutons['jp2'].click()    # le nom choisi ne change que d'extension
    assert d.destination == str(tmp_path / 'b.jp2')
    monkeypatch.setattr(d, 'demander_destination', lambda: str(tmp_path / 'c.doc'))
    d.choisir()
    assert d.cle == 'jp2' and d.destination == str(tmp_path / 'c.doc.jp2')
    (tmp_path / 'c.doc.png').write_bytes(b'x')
    d.formats.boutons['png'].click()
    assert d.erreur.text() == textes.NOM_PRIS and not d.valider.isEnabled()


def test_e23_04_grise_avec_sa_cause(fenetre, qtbot, ecrire, monkeypatch, tmp_path):
    w = fenetre(ecrire('a.tif', fabrique.hasard(40, 60, 4)))
    d = ouvrir(w)
    jpg = d.formats.boutons['jpg']
    assert not jpg.isEnabled() and jpg.toolTip() == textes.FORMAT_ALPHA
    assert d.refus.text() == 'JPEG : pas d’alpha' and d.refus.isVisible()
    monkeypatch.setattr(d, 'demander_destination', lambda: str(tmp_path / 'b.jpg'))
    d.choisir()    # tapé quand même : la cause, et rien à écrire
    assert d.cle == 'jpg' and d.erreur.text() == textes.FORMAT_ALPHA and not d.valider.isEnabled()


def test_e23_05_qualite(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    d = ouvrir(w)
    assert not d.rangee_qualite.isVisible()
    d.formats.boutons['jpg'].click()
    assert d.rangee_qualite.isVisible() and d.qualite.value() == 95 and textes.AVEC_PERTE in d.format.text()
    d.qualite.setValue(30)
    sortie = ecrire_copie(qtbot, w, d)
    with Image.open(sortie) as im:
        assert max(im.quantization[0]) > 50


def test_e23_06_ce_que_le_dialogue_dit(fenetre, qtbot, ecrire):
    w = fenetre(ecrire('a.tif', fabrique.hasard(40, 60, 3, np.uint16)))
    w.vue.regler(exposition=1.0)
    d = ouvrir(w)
    d.formats.boutons['webp'].click()
    assert d.avertissements.text() == textes.REDUITS.format(16) and 'WebP 8 bits' in d.format.text()
    d.c_tons.setChecked(True)
    assert d.avertissements.text().split('\n') == [textes.REDUITS.format(16), textes.TONS_8_BITS]
    d.formats.boutons['png'].click()
    assert d.avertissements.text() == textes.COPIE_RECALCULEES and 'PNG 16 bits' in d.format.text()


def test_e23_07_sans_recompression(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path, 'a.jpg'))
    w.vue.tourner(DROITE)
    d = ouvrir(w)
    assert textes.SANS_RECOMPRESSION in d.format.text() and not d.rangee_qualite.isVisible()
    assert not d.avertissements.isVisible()
    d.c_rotation.setChecked(False)
    assert textes.SANS_RECOMPRESSION in d.format.text()
    d.c_rotation.setChecked(True)
    sortie = ecrire_copie(qtbot, w, d)
    with Image.open(sortie) as im:
        assert im.getexif()[274] == 6


def test_e23_08_pertes_nommees_avant_d_ecrire(fenetre, qtbot, tmp_path):
    iim = b'\x1c\x02\x78\x00\x01x\0'
    tifffile.imwrite(tmp_path / 'a.tif', fabrique.hasard(40, 60), photometric='rgb',
                     extratags=[(33723, 'B', len(iim), iim, True)])
    w = fenetre(tmp_path / 'a.tif')
    d = ouvrir(w)
    assert not d.avertissements.isVisible()
    for cle, attendu in (('png', True), ('jp2', False), ('webp', True), ('jpg', False), ('jxl', True)):
        d.formats.boutons[cle].click()
        lu(qtbot, d)
        assert (textes.NON_REPRIS.format('IPTC') in d.avertissements.text()) == attendu, cle


def test_e23_10_rapide_en_tiff_seulement(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    d = ouvrir(w)
    assert d.c_rapide.isVisible()
    d.c_rapide.setChecked(True)
    d.formats.boutons['png'].click()
    assert not d.c_rapide.isVisible() and not d.rapide()
    d.formats.boutons['tif'].click()
    assert d.c_rapide.isVisible() and d.rapide()


def test_e23_11_format_non_memorise(fenetre, qtbot, tmp_path):
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    d = ouvrir(w)
    d.formats.boutons['jxl'].click()
    ecrire_copie(qtbot, w, d)
    assert ouvrir(w).cle == 'tif'


def test_e23_01_clavier(fenetre, qtbot, tmp_path):
    """Tab mène au format choisi, les flèches sautent les grisés, Entrée n'écrit pas depuis le segment."""
    tifffile.imwrite(tmp_path / 'a.tif', fabrique.hasard(40, 60, 4), photometric='rgb', extrasamples=['unassalpha'])
    w = fenetre(tmp_path / 'a.tif')
    d = ouvrir(w)
    qtbot.waitUntil(lambda: d.annuler.hasFocus())
    for _ in range(12):
        presser(d, Qt.Key_Tab)
        if d.formats.boutons['tif'].hasFocus():
            break
    assert d.formats.boutons['tif'].hasFocus()
    presser(d, Qt.Key_Left)    # de TIFF au dernier libre : JPEG est grisé
    assert d.cle == 'webp' and d.formats.boutons['webp'].hasFocus()
    presser(d, Qt.Key_Right)
    presser(d, Qt.Key_Right)
    assert d.cle == 'png' and d.formats.boutons['png'].hasFocus()
    presser(d, Qt.Key_Return)
    presser(d, Qt.Key_Space)
    assert d.isVisible() and d.cle == 'png' and d.formats.boutons['png'].isChecked()
    assert not w.copies.ecriture.occupe() and not (tmp_path / 'a_copie.png').exists()


def test_e23_09_annuler_une_copie(fenetre, qtbot, tmp_path, monkeypatch):
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    d = ouvrir(w)
    d.formats.boutons['jp2'].click()
    lance, libre, vrai = threading.Event(), threading.Event(), formats_copie.ecrire

    def lent(*args):
        lance.set()
        libre.wait(5)
        return vrai(*args)

    monkeypatch.setattr(formats_copie, 'ecrire', lent)
    d.accept()
    assert lance.wait(5)
    w.copies.avis.annuler.click()
    libre.set()
    qtbot.waitUntil(lambda: not w.copies.ecriture.occupe(), timeout=8000)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['a.tif']


def test_e23_08_metadonnees_lues_hors_de_l_interface(fenetre, qtbot, tmp_path, monkeypatch):
    """Lecture ralentie : le dialogue s'ouvre aussitôt, le bouton se libère ensuite ; fermé avant, rien ne casse."""
    w = fenetre(fabriquer(tmp_path, 'a.tif'))
    libre, fils, erreurs, vrai = threading.Event(), [], [], balises.lire

    def lente(chemin):
        fils.append(threading.current_thread())
        libre.wait(10)
        return vrai(chemin)

    monkeypatch.setattr(balises, 'lire', lente)
    monkeypatch.setattr(threading, 'excepthook', erreurs.append)
    d = ouvrir(w)
    assert d.valider.isEnabled() and not d.attente.isVisible() and not fils    # TIFF : rien à attendre
    d.formats.boutons['png'].setFocus()
    d.formats.boutons['png'].click()
    assert d.attente.isVisible() and d.attente.text() == textes.METADONNEES_LECTURE and not d.valider.isEnabled()
    d.formats.boutons['jp2'].click()
    d.formats.boutons['jp2'].setFocus()
    libre.set()
    qtbot.waitUntil(d.valider.isEnabled, timeout=5000)
    assert not d.attente.isVisible() and d.formats.boutons['jp2'].hasFocus()
    assert len(fils) == 1 and fils[0] is not threading.main_thread()
    d.reject()

    libre.clear()
    for detruit in (False, True):
        d = ouvrir(w)
        d.formats.boutons['png'].click()
        d.reject()
        if detruit:
            d.deleteLater()
            w.copies.dialogue = None
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    libre.set()
    for f in fils:
        f.join(5)
    qtbot.wait(100)
    assert not erreurs


def test_e23_07_recopie_sans_recompression_sans_mention_de_page(fenetre, qtbot, tmp_path):
    a, b = (Image.fromarray(fabrique.hasard(16, 24, graine=g)) for g in (1, 2))
    a.save(tmp_path / 'a.jpg', 'MPO', save_all=True, append_images=[b])
    w = fenetre(tmp_path / 'a.jpg')
    w.vue.image.pages = 2    # Dépoli lit un MPO comme une page : la mention ne doit pas venir si cela change
    d = ouvrir(w)
    assert textes.SANS_RECOMPRESSION in d.format.text() and textes.COPIE_PAGE.format(2) not in d.format.text()
