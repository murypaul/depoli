"""Lot 4 : long fichier (E4.1), lecture par zones (E4.2), NEF (E4.3), mémoire (E4.4).

Les seuils de taille sont abaissés ici ; les fichiers réels sont mesurés par mesures_reelles.py."""
import os
import threading
import time

import fabrique
import numpy as np
import pytest
from conftest import attendre
from outils import touche
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from depoli import chargeur, couleur, dossier, lecture, rendu, textes, zones
from depoli.vue import COTE, DROITE, MIROIR_H, RIDEAU

GRAND = 1 << 30


@pytest.fixture
def long_(monkeypatch):
    """Tout fichier de plus de 200 ko compte comme long à lire."""
    monkeypatch.setattr(lecture, 'LONG', 200_000)
    monkeypatch.setattr(lecture, 'DIRECT', 100_000)


@pytest.fixture
def par_zones(monkeypatch):
    for nom, valeur in (('FOND_MAXI', 256), ('MARGE', 32), ('BANDE', 64)):
        monkeypatch.setattr(zones, nom, valeur)


def lisse(h, w, nc=3, dtype=np.uint16):
    """Dégradés et bruit : toute erreur de position ou de niveau se voit."""
    y, x = np.mgrid[0:h, 0:w]
    m = np.iinfo(dtype).max
    bruit = np.random.default_rng(1).integers(0, m // 8, (h, w), dtype)
    plans = [(x * m // w * 7 // 8), (y * m // h * 7 // 8), ((x + y) % 97 * m // 110), (x * 3 + y) % (m + 1)]
    return np.dstack([p.astype(dtype) + (bruit if i < 3 else 0) for i, p in enumerate(plans[:nc])]).astype(dtype)


def pyramide(chemin, a, reduits=2, tuile=128, orientation=None, faux=True, profil='adobe'):
    """TIFF tuilé avec ses niveaux en SubIFD. faux : niveaux enregistrés différents de la réduction exacte."""
    import tifffile

    options = dict(tile=(tuile, tuile), compression='deflate', predictor=True, photometric='rgb')
    if a.shape[2] == 4:
        options['extrasamples'] = ['unassalpha']
    with tifffile.TiffWriter(chemin) as t:
        t.write(a, subifds=reduits, iccprofile=fabrique.profil(profil),
                extratags=[(274, 'H', 1, orientation, True)] if orientation else [], **options)
        petit = a
        for _ in range(reduits):
            petit = petit[::2, ::2]
            t.write(petit // 2 if faux else petit, subfiletype=1, **options)
    return chemin


@pytest.fixture
def grande(tmp_path):
    a = lisse(900, 1300)
    a[500, 700] = 65535    # un seul pixel écrêté en hautes lumières
    a[40:60, 40:60] = 0
    return pyramide(tmp_path / 'p.tif', a), a


def pret(qtbot, w):
    """Attend la fin des lectures et calculs, et l'écran à jour."""
    attendre(qtbot, w)

    def fini():
        w.vue.composer()
        assert not w.lecteur.occupe() and not w.analyse.occupe()
        assert not any(getattr(i, 'etat', (False,))[0] for i in w.vue.images)

    qtbot.waitUntil(fini, timeout=5000)
    QApplication.processEvents()


def memes_pixels(a, b):
    ta, tb = a.vue.composer(), b.vue.composer()
    assert len(ta) == len(tb)
    for x, y in zip(ta, tb, strict=True):
        np.testing.assert_array_equal(x, y)


def paire(fenetre, qtbot, chemin, budget=8_000_000):
    """La même image lue par zones et entière."""
    z, e = fenetre(chemin, budget=budget), fenetre(chemin, budget=GRAND)
    pret(qtbot, z)
    pret(qtbot, e)
    assert isinstance(z.vue.image, zones.ImageZones) and not isinstance(e.vue.image, zones.ImageZones)
    return z, e


# E4.2
def test_e4_02_memes_pixels_qu_en_entier(fenetre, qtbot, par_zones, grande):
    z, e = paire(fenetre, qtbot, grande[0])
    image = z.vue.image
    assert (image.largeur, image.hauteur, image.bits) == (1300, 900, 16)
    assert image.exacts is not None
    for action in (lambda w: None,
                   lambda w: w.vue.un_pour_un(),
                   lambda w: w.vue.deplacer(-500, -320),
                   lambda w: w.vue.deplacer(2000, 2000),
                   lambda w: w.vue.tourner(DROITE),
                   lambda w: w.vue.tourner(MIROIR_H),
                   lambda w: w.vue.deplacer(137, -211),
                   lambda w: w.vue.zoomer(.66),
                   lambda w: w.vue.zoomer(.55),
                   lambda w: w.vue.zoomer(.5),
                   lambda w: w.vue.zoomer(5),
                   lambda w: w.vue.regler(exposition=1.3, contraste=40, negatif=True),
                   lambda w: w.vue.tout(),
                   lambda w: w.vue.retablir()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)
    assert image.octets < e.vue.image.valeurs.nbytes    # jamais l'image entière en mémoire


@pytest.mark.parametrize('mode', [COTE, RIDEAU])
def test_e4_02_en_comparaison(fenetre, qtbot, par_zones, grande, tmp_path, mode):
    autre = pyramide(tmp_path / 'q.tif', lisse(600, 700))
    z, e = paire(fenetre, qtbot, grande[0])
    for w in (z, e):
        w.comparer(str(autre))
        w.disposer(mode)
        pret(qtbot, w)
        w.vue.un_pour_un()
        w.vue.deplacer(-90, 60)
    pret(qtbot, z)
    pret(qtbot, e)
    memes_pixels(z, e)
    for w in (z, e):
        w.vue.tout()
    pret(qtbot, z)
    memes_pixels(z, e)


def test_e4_02_pointeur(fenetre, qtbot, par_zones, grande):
    chemin, a = grande
    z, e = paire(fenetre, qtbot, chemin)
    for w in (z, e):
        w.vue.tout()
    pret(qtbot, z)
    for pos in (QPointF(200, 150), QPointF(400, 250), QPointF(600, 340)):
        attendu = e.vue.lire(pos)
        assert attendu['valeurs'] == [int(v) for v in a[attendu['y'], attendu['x']]]
        lu = z.vue.lire(pos)    # en image entière, le segment sous le pointeur n'est pas encore lu
        if lu is None:
            qtbot.waitUntil(lambda: not z.lecteur.occupe())
            lu = z.vue.lire(pos)
        assert lu == attendu


def test_e4_02_ecretage_et_histogramme(fenetre, qtbot, par_zones, grande):
    z, e = paire(fenetre, qtbot, grande[0])
    for w in (z, e):
        w.basculer_infos()
        w.ecreter()
        pret(qtbot, w)
    np.testing.assert_array_equal(z.vue.image.histogramme, e.vue.image.histogramme)
    memes_pixels(z, e)
    assert rendu.LUMIERES in z.vue.composer()[0]    # le pixel unique se voit en image entière
    assert z.legende.complet == textes.LEGENDE_ECRETEES
    for w in (z, e):
        w.vue.un_pour_un()
    pret(qtbot, z)
    memes_pixels(z, e)


@pytest.mark.parametrize('orientation', [3, 6, 8])
def test_e4_02_orientation(fenetre, qtbot, par_zones, tmp_path, orientation):
    chemin = pyramide(tmp_path / 'o.tif', lisse(900, 1300), orientation=orientation)
    z, e = paire(fenetre, qtbot, chemin)
    for action in (lambda w: w.vue.un_pour_un(), lambda w: w.vue.deplacer(300, 250), lambda w: w.vue.tout()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)


def test_e4_02_niveaux_du_fichier_signales(fenetre, qtbot, par_zones, grande, monkeypatch):
    """Tant que les niveaux exacts ne sont pas calculés, les niveaux du fichier sont montrés : « Aperçu »."""
    monkeypatch.setattr(zones.ImageZones, 'calculer', lambda self, annule: None)
    z = fenetre(grande[0], budget=8_000_000)
    pret(qtbot, z)
    z.vue.un_pour_un()
    z.vue.zoomer(.4)
    pret(qtbot, z)
    assert textes.APERCU in z.mentions.text()
    z.vue.un_pour_un()
    pret(qtbot, z)
    assert textes.APERCU not in z.mentions.text()    # au 1:1, les pixels sont ceux du fichier


def test_e4_02_lecture_en_cours_sans_trou(fenetre, qtbot, par_zones, grande, monkeypatch):
    ouvrir, vraie = threading.Event(), zones.ImageZones.lire_segment
    fils = []

    def lente(image, cle):
        fils.append(threading.current_thread())
        ouvrir.wait(5)
        vraie(image, cle)

    monkeypatch.setattr(zones.ImageZones, 'lire_segment', lente)
    monkeypatch.setattr(zones.ImageZones, 'calculer', lambda self, annule: None)
    z = fenetre(grande[0], budget=8_000_000)
    z.vue.un_pour_un()
    tampon = z.vue.composer()[0]
    QApplication.processEvents()
    qtbot.waitUntil(lambda: textes.LECTURE in z.mentions.text())
    assert not (tampon == 0xff000000).any()
    assert len(np.unique(tampon)) > 1000    # le niveau grossier, pas un aplat
    assert z.vue.lire(QPointF(400, 300)) is None    # aucune valeur tant que le segment n'est pas lu
    ouvrir.set()
    pret(qtbot, z)
    assert textes.LECTURE not in z.mentions.text()
    assert z.vue.lire(QPointF(400, 300))['valeurs']
    assert fils and threading.main_thread() not in fils


def test_e4_02_tuile_sans_pyramide(fenetre, qtbot, par_zones, tmp_path):
    chemin = pyramide(tmp_path / 't.tif', lisse(900, 1300), reduits=0)
    z, e = paire(fenetre, qtbot, chemin)
    for action in (lambda w: w.vue.tout(), lambda w: w.vue.un_pour_un()):
        action(z)
        action(e)
        pret(qtbot, z)
        memes_pixels(z, e)


def test_e4_02_memoire_du_calcul_insuffisante(fenetre, qtbot, par_zones, grande):
    z = fenetre(grande[0], budget=2_000_000)
    z.basculer_infos()
    z.ecreter()
    pret(qtbot, z)
    assert z.vue.image.indisponible and z.vue.image.histogramme is None
    assert z.infos.histogramme.attente == textes.HISTOGRAMME_ABSENT
    assert z.legende.complet == textes.ECRETEES_ABSENTES


def test_e4_02_sous_le_budget_en_entier(fenetre, par_zones, grande):
    assert not isinstance(fenetre(grande[0], budget=GRAND).vue.image, zones.ImageZones)


def test_e4_02_segment_defectueux(fenetre, qtbot, par_zones, grande):
    import tifffile

    chemin = grande[0]
    with tifffile.TiffFile(chemin) as t:
        positions, tailles = t.pages.first.dataoffsets, t.pages.first.databytecounts
    with open(chemin, 'r+b') as f:
        for p, n in zip(positions, tailles, strict=True):
            f.seek(p)
            f.write(b'\xff' * n)
    z = fenetre(chemin, budget=8_000_000)
    qtbot.waitUntil(lambda: z.vue.image is None and z.vue.message.startswith('p.tif'), timeout=5000)
    assert textes.DEFECTUEUX.format('').strip() in z.vue.message


def test_e4_02_un_pour_un_sous_200_ms(fenetre, qtbot, par_zones, tmp_path):
    chemin = pyramide(tmp_path / 'r.tif', lisse(2400, 3200), tuile=512)
    z = fenetre(budget=30_000_000, taille=(1920, 1080))
    z.ouvrir(str(chemin))
    pret(qtbot, z)
    debut = time.perf_counter()
    z.vue.un_pour_un()
    while z.vue.composer() and z.vue.image.etat[0]:
        QApplication.processEvents()
        assert time.perf_counter() - debut < 5
        time.sleep(.001)
    z.vue.repaint()
    ms = (time.perf_counter() - debut) * 1000
    print(f'E4.2 écran neuf au 1:1 : {ms:.0f} ms')
    assert ms < 200


# E4.1
@pytest.fixture
def long_tiff(tmp_path):
    a = lisse(1500, 1100)
    chemin = tmp_path / 'long.tif'
    fabrique.ecrire(chemin, a, fabrique.profil('adobe'), compression='lzw', predictor=True, rowsperstrip=1)
    return chemin, a


def retenir(monkeypatch):
    """Retient l'image complète après l'aperçu, jusqu'à ce que l'événement soit posé."""
    ouvrir, vraie = threading.Event(), lecture.segments.Plan.lire

    def lire(plan, fd, x0, y0, x1, y1, annule=None, fils=4):
        while not ouvrir.wait(.01):
            lecture.segments.verifier(annule)
        return vraie(plan, fd, x0, y0, x1, y1, annule, fils)

    monkeypatch.setattr(lecture.segments.Plan, 'lire', lire)
    return ouvrir


def test_e4_01_apercu_puis_image(fenetre, qtbot, long_, long_tiff, monkeypatch):
    chemin, a = long_tiff
    ouvrir = retenir(monkeypatch)
    w = fenetre()
    w.basculer_infos()
    w.ouvrir(str(chemin))
    qtbot.waitUntil(lambda: w.vue.image is not None, timeout=5000)
    apercu = w.vue.image
    ex, ey = apercu.apercu
    assert (apercu.largeur, apercu.hauteur) == (1100, 1500)
    assert textes.APERCU in w.mentions.text()
    # géométrie et couleur exactes : chaque pixel de l'aperçu est un pixel du fichier, au milieu de son bloc
    ys = np.minimum(np.arange(apercu.valeurs.shape[0]) * ey + ey // 2, 1499)
    xs = np.minimum(np.arange(apercu.valeurs.shape[1]) * ex + ex // 2, 1099)
    np.testing.assert_array_equal(apercu.valeurs, a[ys[:, None], xs[None, :]])
    w.vue.un_pour_un()
    w.vue.deplacer(-130, 90)
    w.vue.tourner(DROITE)
    w.exposition.setValue(5)
    etat = w.vue.zoom(), w.vue.centre(), w.vue.pose, w.vue.reglages
    assert w.vue.lire(QPointF(300, 300)) is None
    assert apercu.marques is None and not w.analyse.occupe()
    assert w.infos.histogramme.attente == textes.CALCUL
    ouvrir.set()
    qtbot.waitUntil(lambda: w.vue.image.apercu is None, timeout=5000)
    pret(qtbot, w)
    assert (w.vue.zoom(), w.vue.centre(), w.vue.pose, w.vue.reglages) == etat
    np.testing.assert_array_equal(w.vue.image.valeurs, a)
    assert textes.APERCU not in w.mentions.text()
    assert w.vue.lire(QPointF(300, 300))['valeurs'] and w.vue.image.histogramme is not None


@pytest.mark.parametrize('orientation', range(1, 9))
def test_e4_01_apercu_oriente(long_, tmp_path, orientation):
    a = lisse(700, 500)
    chemin = tmp_path / 'o.tif'
    fabrique.ecrire(chemin, a, orientation=orientation, rowsperstrip=1)
    recus = []
    suivi = chargeur.Suivi(None, recus.append, None)
    image = lecture.charger(chemin, suivi)
    (p,) = recus
    ex, ey = p.apercu
    ys = np.minimum(np.arange(p.valeurs.shape[0]) * ey + ey // 2, image.hauteur - 1)
    xs = np.minimum(np.arange(p.valeurs.shape[1]) * ex + ex // 2, image.largeur - 1)
    np.testing.assert_array_equal(p.valeurs, image.valeurs[ys[:, None], xs[None, :]])


def test_e4_01_apercu_d_une_pyramide(long_, tmp_path):
    chemin = pyramide(tmp_path / 'p.tif', lisse(2400, 2200), faux=False)
    recus = []
    image = lecture.charger(chemin, chargeur.Suivi(None, recus.append, None))
    (p,) = recus
    assert p.apercu == (2, 2)
    np.testing.assert_array_equal(p.valeurs, image.valeurs[::2, ::2])


def test_e4_01_lecture_directe_identique(long_, tmp_path):
    """La lecture au fil de l'eau rend les mêmes pixels que tifffile."""
    import tifffile

    for k, options in enumerate((dict(compression='deflate', rowsperstrip=1), dict(compression='zstd', tile=(64, 64)),
                                 dict(planarconfig='separate', rowsperstrip=7), dict(byteorder='>'))):
        a = lisse(333, 251)
        chemin = tmp_path / f'{k}.tif'
        fabrique.ecrire(chemin, a, **options)
        np.testing.assert_array_equal(lecture.charger(chemin).valeurs, a, err_msg=str(options))
        with tifffile.TiffFile(chemin) as t:
            assert t.pages.first.shape in (a.shape, (3, 333, 251))


def test_e4_01_interface_libre_et_abandon(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    chemin = long_tiff[0]
    autre = ecrire('z.png', fabrique.hasard(30, 30))
    retenir(monkeypatch)    # la lecture complète ne finit jamais d'elle-même
    w = fenetre()
    debut = time.perf_counter()
    w.ouvrir(str(chemin))
    assert time.perf_counter() - debut < .1
    qtbot.waitUntil(lambda: w.vue.image is not None, timeout=5000)
    debut = time.perf_counter()
    w.ouvrir(str(autre))
    qtbot.waitUntil(lambda: str(chemin) not in w.chargeur._en_cours, timeout=2000)
    assert time.perf_counter() - debut < .5


def test_e4_01_voisine_longue_non_prechargee(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    chemin = long_tiff[0]
    courte = ecrire('a.png', fabrique.hasard(30, 30))
    lus = []
    w = fenetre(courte, lire=lambda c, s: lus.append(c) or lecture.charger(c, s))
    assert str(chemin) not in lus and not w.chargeur.en_memoire(str(chemin))
    touche(w, Qt.Key_Right)    # demandée : elle est lue
    qtbot.waitUntil(lambda: w.vue.image is not None and w.vue.image.apercu is None
                    and w.vue.image.chemin == str(chemin), timeout=5000)
    assert str(chemin) in lus


def test_e4_01_quittee_elle_cesse_d_etre_lue(fenetre, qtbot, long_, long_tiff, ecrire, monkeypatch):
    """Devenue simple voisine, l'image longue n'est plus lue."""
    chemin = long_tiff[0]
    autre = ecrire('z.png', fabrique.hasard(30, 30))
    retenir(monkeypatch)
    w = fenetre(chemin.parent / 'z.png')
    w.ouvrir(str(chemin))
    qtbot.waitUntil(lambda: w.vue.image is not None and bool(w.vue.image.apercu), timeout=5000)
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image.chemin == str(autre) and not w.chargeur.en_memoire(str(chemin))


# E4.3
def nef(chemin, jpeg, taille, orientation=1, espace=2, brut=None):
    """NEF minimal : vignette, aperçu JPEG en SubIFD, matrice brute factice, notes Nikon."""
    import struct

    def ifd(balises, debut):
        """balises : {code: (type, valeurs ou octets)} ; rend l'IFD et ses données, placés à `debut`."""
        formats = {3: 'H', 4: 'I', 7: 'B'}
        tete, suite = b'', b''
        apres = debut + 2 + 12 * len(balises) + 4
        for code, (genre, v) in sorted(balises.items()):
            donnees = v if genre == 7 else struct.pack(f'>{len(v)}{formats[genre]}', *v)
            if len(donnees) <= 4:
                valeur = donnees.ljust(4, b'\0')
            else:
                valeur = struct.pack('>I', apres + len(suite))
                suite += donnees + bytes(len(donnees) % 2)
            tete += struct.pack('>HHI', code, genre, len(v)) + valeur
        return struct.pack('>H', len(balises)) + tete + bytes(4) + suite

    corps = bytearray(b'MM\0*' + bytes(4))

    def ajouter(octets):
        position = len(corps)
        corps.extend(octets + bytes(len(octets) % 2))
        return position

    def page(balises):
        return ajouter(ifd(balises, len(corps)))

    largeur, hauteur = taille
    position = ajouter(jpeg)
    vignette = ajouter(bytes(12))
    base = {258: (3, [8, 8, 8]), 259: (3, [1]), 277: (3, [3])}
    apercu = page({254: (4, [1]), 256: (4, [largeur]), 257: (4, [hauteur]), 258: (3, [8, 8, 8]), 259: (3, [6]),
                   262: (3, [6]), 277: (3, [3]), 513: (4, [position]), 514: (4, [len(jpeg)])})
    matrice = page({254: (4, [0]), 256: (4, [brut or largeur]), 257: (4, [hauteur]), 258: (3, [16]),
                    259: (3, [1]), 262: (3, [32803]), 273: (4, [vignette]), 277: (3, [1]), 279: (4, [12])})
    notes = b'Nikon\0\x02\x10\0\0MM\0*' + struct.pack('>I', 8) + struct.pack('>HHHIHHI', 1, 0x1e, 3, 1, espace, 0, 0)
    exif = page({37500: (7, notes)})
    principale = page({**base, 254: (4, [1]), 256: (4, [2]), 257: (4, [2]), 262: (3, [2]), 273: (4, [vignette]),
                       274: (3, [orientation]), 278: (4, [2]), 279: (4, [12]), 330: (4, [apercu, matrice]),
                       34665: (4, [exif])})
    corps[4:8] = struct.pack('>I', principale)
    chemin.write_bytes(bytes(corps))
    return chemin


def jpeg_de(a, orientation=None):
    import io

    from PIL import Image

    flux, exif = io.BytesIO(), Image.Exif()
    if orientation:
        exif[274] = orientation
    Image.fromarray(a).save(flux, 'JPEG', quality=95, exif=exif)
    return flux.getvalue()


def decode(octets):
    import io

    from PIL import Image

    return np.array(Image.open(io.BytesIO(octets)))


@pytest.mark.parametrize('orientation', [1, 3, 6, 8])
def test_e4_03_apercu_oriente_une_fois(tmp_path, orientation):
    a = lisse(48, 80, dtype=np.uint8)
    octets = jpeg_de(a, orientation=6)    # l'orientation du JPEG ne compte pas : celle du NEF seule
    chemin = nef(tmp_path / 'a.NEF', octets, (80, 48), orientation)
    image = lecture.charger(chemin)
    np.testing.assert_array_equal(image.valeurs, lecture.orienter(decode(octets), orientation))
    assert image.nef and image.orientation == orientation and image.bits == 8


@pytest.mark.parametrize(('espace', 'profil', 'suppose'), [(1, couleur.SRGB, False), (2, couleur.ADOBE_RGB, False),
                                                           (9, couleur.SRGB, True)])
def test_e4_03_espace_de_l_appareil(tmp_path, espace, profil, suppose):
    chemin = nef(tmp_path / 'a.nef', jpeg_de(lisse(48, 80, dtype=np.uint8)), (80, 48), espace=espace)
    image = lecture.charger(chemin)
    assert image.profil is profil and image.sans_profil == suppose


def test_e4_03_profil_adobe_fidele():
    attendu = couleur.lire_profil(fabrique.profil('adobe'))
    np.testing.assert_allclose(couleur.ADOBE_RGB.matrice, attendu.matrice, atol=2e-4)
    x = np.linspace(0, 1, 100)
    np.testing.assert_allclose(couleur.ADOBE_RGB.courbes[0](x), attendu.courbes[0](x), atol=2e-3)


def test_e4_03_mentions_et_dossier(fenetre, qtbot, tmp_path, ecrire):
    ecrire('a.png', fabrique.hasard(30, 30))
    chemin = nef(tmp_path / 'b.NEF', jpeg_de(lisse(48, 80, dtype=np.uint8)), (80, 48))
    assert str(chemin) in dossier.lister(str(tmp_path / 'a.png'))
    assert '*.nef' in textes.FILTRE
    w = fenetre(tmp_path / 'a.png')
    w.basculer_infos()
    touche(w, Qt.Key_Right)
    pret(qtbot, w)
    assert textes.APERCU_NEF in w.mentions.text()
    w.vue.un_pour_un()
    w.vue.lire(QPointF(w.vue.width() / 2, w.vue.height() / 2))
    w.vue._pointeur = QPointF(w.vue.width() / 2, w.vue.height() / 2)
    w.vue.actualiser()
    assert w.pixel.text().startswith('Aperçu JPEG : x ')
    lignes = dict(w.infos.lignes)
    assert lignes[textes.FORMAT_LIGNE] == textes.FORMAT_NEF
    assert lignes[textes.PROFIL_FICHIER] == "Adobe RGB (1998) (réglage de l'appareil)"
    touche(w, Qt.Key_Left)
    pret(qtbot, w)
    assert textes.APERCU_NEF not in w.mentions.text()


def test_e4_03_sans_apercu_exploitable(tmp_path):
    octets = jpeg_de(lisse(48, 80, dtype=np.uint8))
    for chemin in (nef(tmp_path / 'petit.nef', octets, (80, 48), brut=400),
                   nef(tmp_path / 'sans.nef', b'', (80, 48))):
        with pytest.raises(lecture.Illisible, match=textes.NEF_SANS_APERCU):
            lecture.charger(chemin)
    coupe = tmp_path / 'coupe.nef'
    coupe.write_bytes(nef(tmp_path / 'ok.nef', octets, (80, 48)).read_bytes()[:200])
    with pytest.raises(lecture.Illisible):
        lecture.charger(coupe)


# E4.4
def test_e4_04_message_chiffre(monkeypatch):
    monkeypatch.setattr(lecture, 'memoire_disponible', lambda: int(2e9) + lecture.RESERVE)
    with pytest.raises(lecture.Illisible, match='^Image de 3,2 Go, mémoire disponible 2,0 Go$'):
        lecture.exiger(int(3.2e9))
    lecture.exiger(int(1.9e9))


@pytest.mark.parametrize(('nom', 'direct'), [('a.tif', False), ('a.tif', True), ('a.png', False), ('a.jpg', False)])
def test_e4_04_refus_avant_allocation(ecrire, monkeypatch, nom, direct):
    import imagecodecs
    import tifffile
    from PIL import Image

    chemin = ecrire(nom, fabrique.hasard(300, 400))
    monkeypatch.setattr(lecture, 'DIRECT', 0 if direct else GRAND)
    monkeypatch.setattr(lecture, 'memoire_disponible', lambda: lecture.RESERVE + 1000)

    def interdit(*a, **k):
        raise AssertionError('décodage malgré la mémoire insuffisante')

    for objet, methode in ((tifffile.TiffPage, 'asarray'), (lecture.segments.Plan, 'lire'),
                           (imagecodecs, 'png_decode'), (Image.Image, 'load')):
        monkeypatch.setattr(objet, methode, interdit)
    with pytest.raises(lecture.Illisible, match='^Image de .* Go, mémoire disponible .* Go$'):
        lecture.charger(chemin)


def test_e4_04_fleches_utilisables(fenetre, qtbot, ecrire, monkeypatch):
    ecrire('a.png', fabrique.hasard(30, 30))
    ecrire('b.png', fabrique.hasard(300, 400))
    monkeypatch.setattr(lecture, 'memoire_disponible', lambda: lecture.RESERVE + 100_000)
    w = fenetre(ecrire('a.png', fabrique.hasard(30, 30)))
    touche(w, Qt.Key_Right)
    attendre(qtbot, w)
    assert w.vue.image is None and 'mémoire disponible' in w.vue.message
    touche(w, Qt.Key_Left)
    attendre(qtbot, w)
    assert w.vue.image is not None


def test_e4_04_les_prechargees_cedent_la_place(fenetre, qtbot, ecrire, monkeypatch):
    for k in range(3):
        ecrire(f'{k}.png', fabrique.hasard(300, 400, graine=k))
    w = fenetre(ecrire('3.png', fabrique.hasard(1000, 1000)).parent / '1.png')
    w.chargeur._cache.pop(str(os.path.dirname(w.courant) + '/3.png'), None)

    def disponible():
        autres = sum(w.chargeur.en_memoire(f'{os.path.dirname(w.courant)}/{k}.png') for k in range(3))
        return lecture.RESERVE + (100_000 if autres > 1 else 10_000_000)

    monkeypatch.setattr(lecture, 'memoire_disponible', disponible)
    touche(w, Qt.Key_End)
    attendre(qtbot, w)
    assert w.vue.image is not None and w.vue.image.largeur == 1000


def test_e4_04_au_dela_du_budget_sans_pyramide(fenetre, ecrire):
    """Une image en bandes plus grande que le budget, mais qui tient en mémoire, s'ouvre en entier."""
    w = fenetre(ecrire('a.tif', fabrique.hasard(600, 800)), budget=1000)
    assert w.vue.image is not None and not isinstance(w.vue.image, zones.ImageZones)


def test_e4_02_la_meme_des_deux_cotes(fenetre, qtbot, par_zones, grande):
    """Au rideau, les deux côtés d'une même image lisent des segments différents : aucun n'est oublié."""
    z = fenetre(grande[0], budget=8_000_000, taille=(801, 601))
    z.comparer(grande[0])
    z.disposer(RIDEAU)
    z.vue.un_pour_un()
    pret(qtbot, z)
    z.vue.deplacer(400, 200)
    pret(qtbot, z)


@pytest.mark.parametrize('options', [dict(compression='jpeg'), dict(photometric='miniswhite')])
def test_e4_01_lecture_directe_comme_tifffile(long_, tmp_path, options):
    a = lisse(512, 512, dtype=np.uint8)
    if options.get('photometric'):
        a = a[:, :, 0]
    else:
        options['tile'] = (128, 128)
    chemin = tmp_path / 'j.tif'
    fabrique.ecrire(chemin, a, **options)
    direct = lecture.charger(chemin).valeurs
    lecture.LONG = lecture.DIRECT = GRAND    # rétabli par la fixture
    np.testing.assert_array_equal(direct, lecture.charger(chemin).valeurs)
