"""Lot 5 : enregistrer une copie."""
import ast
import errno
import os
import threading
import time
from pathlib import Path

import fabrique
import imagecodecs
import numpy as np
import pytest
import reference
import tifffile
from conftest import attendre, empreinte
from outils import pixels, touche
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from depoli import copie, lecture, rendu, textes, zones
from depoli.enregistrement import resume
from depoli.vue import DROITE, GAUCHE, MIROIR_H, MIROIR_V

GRIS_ = 'nuances de gris'


def contenu(dossier):
    return sorted(os.listdir(dossier))


def lire(chemin):
    with tifffile.TiffFile(chemin) as t:
        p = t.pages.first
        return p.asarray(), p.tags


def enregistrer(source, nom='c.tif', **options):
    image = lecture.charger(source)
    return copie.enregistrer(image, source.parent / nom, **options)


# E5.1
def test_e5_01_refuse_tout_nom_existant(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(20, 30))
    autre = ecrire('b.tif', fabrique.hasard(20, 30, graine=1))
    os.symlink(source, tmp_path / 'lien.tif')
    os.symlink(tmp_path / 'absent', tmp_path / 'casse.tif')    # lien vers rien
    os.link(source, tmp_path / 'physique.tif')
    (tmp_path / 'dossier.tif').mkdir()
    avant = contenu(tmp_path)
    image = lecture.charger(source)
    for nom in ('a.tif', 'b.tif', 'B.TIF', 'A.Tif', 'lien.tif', 'casse.tif', 'physique.tif', 'dossier.tif',
                './a.tif'):
        with pytest.raises(copie.Echec, match=textes.NOM_PRIS):
            copie.enregistrer(image, f'{tmp_path}/{nom}')
    assert contenu(tmp_path) == avant and not (tmp_path / 'absent').exists()
    assert autre.exists()


@pytest.mark.parametrize('sans_lien', [False, True])
def test_e5_01_course_avant_la_mise_en_place(ecrire, tmp_path, monkeypatch, sans_lien):
    """Un fichier apparaît sous le nom choisi après la vérification : il n'est pas écrasé."""
    source = ecrire('a.tif', fabrique.hasard(20, 30))
    cible = tmp_path / 'c.tif'
    placer = copie._placer

    def intrus(provisoire, destination):
        cible.write_bytes(b'autre programme')
        placer(provisoire, destination)

    monkeypatch.setattr(copie, '_placer', intrus)
    if sans_lien:
        monkeypatch.setattr(os, 'link', lambda *a: (_ for _ in ()).throw(OSError(errno.EPERM, 'non')))
    with pytest.raises(copie.Echec, match=textes.NOM_PRIS):
        enregistrer(source)
    assert cible.read_bytes() == b'autre programme' and contenu(tmp_path) == ['a.tif', 'c.tif']


def test_e5_01_sans_liens_physiques(ecrire, tmp_path, monkeypatch):
    """NAS ou FAT : renommage sans remplacement ; sans lui non plus, refus."""
    source = ecrire('a.tif', fabrique.hasard(20, 30))

    def refus(*_):
        raise OSError(errno.EOPNOTSUPP, 'non')

    monkeypatch.setattr(os, 'link', refus)
    assert np.array_equal(lire(enregistrer(source))[0], lecture.charger(source).valeurs)
    assert contenu(tmp_path) == ['a.tif', 'c.tif']

    def refus_renommage(*_):
        raise OSError(errno.EINVAL, 'non')

    monkeypatch.setattr(copie.systeme, 'renommer_sans_remplacer', refus_renommage)
    with pytest.raises(copie.Echec, match='garantit'):
        enregistrer(source, 'd.tif')
    assert contenu(tmp_path) == ['a.tif', 'c.tif']


def test_e5_01_renommage_sans_remplacer(tmp_path):
    (tmp_path / 'a').write_bytes(b'a')
    (tmp_path / 'b').write_bytes(b'b')
    with pytest.raises(FileExistsError):
        copie.systeme.renommer_sans_remplacer(tmp_path / 'a', tmp_path / 'b')
    assert (tmp_path / 'a').read_bytes() == b'a' and (tmp_path / 'b').read_bytes() == b'b'


def test_e5_01_nom_propose(tmp_path):
    source = tmp_path / 'vue 1.jpg'
    assert copie.proposer(source) == str(tmp_path / 'vue 1_copie.tif')
    (tmp_path / 'vue 1_copie.tif').touch()
    (tmp_path / 'VUE 1_COPIE_2.TIF').touch()
    assert copie.proposer(source) == str(tmp_path / 'vue 1_copie_3.tif')
    assert copie.en_tiff('x.jpg') == 'x.jpg.tif' and copie.en_tiff('x.TIFF') == 'x.TIFF'


def test_e5_01_seul_module_qui_ecrit():
    """Aucune ouverture en écriture ni opération sur les fichiers hors de copie.py."""
    du_systeme = {'unlink', 'remove', 'rmdir', 'mkdir', 'makedirs', 'rename', 'renames', 'replace', 'link',
                  'symlink', 'truncate', 'rmtree', 'move', 'copy', 'copy2', 'copyfile', 'copytree', 'write'}
    partout = {'write_bytes', 'write_text', 'imwrite', 'TiffWriter', 'save', 'unlink', 'mkdir', 'mkstemp',
               'NamedTemporaryFile', 'renommer_sans_remplacer'}
    trouves = []
    for source in sorted(Path(copie.__file__).parent.glob('*.py')):
        if source.name in ('copie.py', 'compiler.py'):    # compiler.py : produit _noyau.so à côté du code
            continue
        for n in ast.walk(ast.parse(source.read_text())):
            if isinstance(n, ast.Attribute) and n.attr.startswith(('O_WRONLY', 'O_RDWR', 'O_CREAT', 'O_APPEND')):
                trouves.append((source.name, n.attr))
            if not isinstance(n, ast.Call):
                continue
            nom = getattr(n.func, 'attr', getattr(n.func, 'id', ''))
            module = getattr(getattr(n.func, 'value', None), 'id', '')
            if nom == 'save' and not n.args:    # QPainter.save
                continue
            if nom in partout or nom in du_systeme and module in ('os', 'shutil'):
                trouves.append((source.name, nom))
            if nom in ('open', 'fdopen', 'FileHandle'):
                modes = [a.value for a in [*n.args[:2], *(k.value for k in n.keywords if k.arg == 'mode')]
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if any(set(m) <= set('rwaxbt+') and set(m) & set('wax+') for m in modes):
                    trouves.append((source.name, f'open {modes}'))
    # le renommage sans remplacement de systeme.py (branche Windows) ; seul copie.py l'appelle
    assert trouves == [('systeme.py', 'rename')]


# E5.2
CAS = [('gris8', 'tif', 1, np.uint8, {}), ('gris16', 'tif', 1, np.uint16, {}), ('ga16', 'tif', 2, np.uint16, {}),
       ('rvb8', 'tif', 3, np.uint8, {'compression': 'lzw'}), ('rvb16', 'tif', 3, np.uint16, {'byteorder': '>'}),
       ('rvba8', 'tif', 4, np.uint8, {}), ('blanc0', 'tif', 1, np.uint8, {'photometric': 'miniswhite'}),
       ('jpg', 'jpg', 3, np.uint8, {}), ('png16', 'png', 3, np.uint16, {}), ('png4', 'png', 4, np.uint8, {})]


@pytest.mark.parametrize('nom,ext,nc,dtype,options', CAS, ids=[c[0] for c in CAS])
def test_e5_02_pixels_identiques(ecrire, nom, ext, nc, dtype, options):
    source = ecrire(f'{nom}.{ext}', fabrique.hasard(1500, 700, nc, dtype), **options)
    if ext == 'tif':
        attendu = tifffile.imread(source)
    else:
        attendu = np.array(Image.open(source)) if ext == 'jpg' else imagecodecs.png_decode(source.read_bytes())
    sortie = enregistrer(source)
    a, balises_ = lire(sortie)
    assert a.dtype == dtype and np.array_equal(a, attendu)
    assert balises_.valueof(274) == 1 and balises_.valueof(259) == 8 and balises_.valueof(317) == 2
    assert balises_.valueof(262) == {'blanc0': 0}.get(nom, 1 if nc <= 2 else 2)
    if dtype == np.uint8 and nc != 2:    # seconde lecture, par libtiff
        with Image.open(sortie) as im:
            lu = np.array(im)
        assert np.array_equal(255 - lu if nom == 'blanc0' else lu, attendu)


EXIF = {1: lambda a: a, 2: np.fliplr, 3: lambda a: a[::-1, ::-1], 4: np.flipud, 5: lambda a: a.swapaxes(0, 1),
        6: lambda a: np.rot90(a, -1), 7: lambda a: a[::-1, ::-1].swapaxes(0, 1), 8: np.rot90}
GESTES = {DROITE: lambda a: np.rot90(a, -1), GAUCHE: np.rot90, MIROIR_H: np.fliplr, MIROIR_V: np.flipud}


@pytest.mark.parametrize('orientation', range(1, 9))
def test_e5_02_orientations_et_rotations(ecrire, qtbot, fenetre, orientation):
    brut = fabrique.hasard(17, 29)
    source = ecrire('a.tif', brut, orientation=orientation, resolution=(300, 200), resolutionunit=2)
    w = fenetre(source)
    attendu = EXIF[orientation](brut)
    suite = (DROITE, DROITE, DROITE, MIROIR_H, DROITE, MIROIR_V, GAUCHE, GAUCHE, GAUCHE)
    for k, geste in enumerate(suite):
        w.vue.tourner(geste)
        attendu = GESTES[geste](attendu)
        sortie = copie.enregistrer(w.vue.image, source.parent / f'{k}.tif', w.vue.pose)
        a, balises_ = lire(sortie)
        assert np.array_equal(a, attendu), (k, geste)
        assert balises_.valueof(274) == 1
        transposee = attendu.shape[0] == 29
        assert balises_.valueof(282) == ((200, 1) if transposee else (300, 1)), (orientation, k)


def test_e5_02_copie_conforme_a_l_ecran(ecrire, qtbot, fenetre):
    source = ecrire('a.tif', fabrique.hasard(90, 60))
    w = fenetre(source)
    touche(w, Qt.Key_R)
    touche(w, Qt.Key_H)
    w.vue.un_pour_un()
    ecran = pixels(w.vue.grab())
    a = lire(copie.enregistrer(w.vue.image, source.parent / 'c.tif', w.vue.pose))[0]
    ox, oy = w.vue.origine()
    assert np.abs(ecran[oy:oy + a.shape[0], ox:ox + a.shape[1]] - a).max() <= 1


def jpeg_renseigne(chemin, profil):
    exif = Image.Exif()
    exif.update({271: 'Marque', 272: 'Boîtier', 306: '2024:05:01 10:11:12', 315: 'Auteur', 33432: 'Droits'})
    exif.get_ifd(0x8769).update({36867: '2024:05:01 10:11:12', 33434: (1, 250), 34855: 100, 37500: b'note' * 9,
                                 40962: 80})
    exif.get_ifd(0x8825).update({1: 'N', 2: (48.0, 51.0, 30.0)})
    xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><a tiff:Orientation="6" xmp:Rating="4"/></x:xmpmeta>'
    Image.fromarray(fabrique.hasard(60, 80)).save(chemin, exif=exif, xmp=xmp, icc_profile=profil, dpi=(300, 200))


def verifier_metadonnees(sortie, profil):
    with Image.open(sortie) as im:
        e = im.getexif()
        assert [e[b] for b in (271, 306, 315, 33432, 274)] == ['Marque', '2024:05:01 10:11:12', 'Auteur', 'Droits', 1]
        sous, gps = e.get_ifd(0x8769), e.get_ifd(0x8825)
        assert sous[36867] == '2024:05:01 10:11:12' and sous[33434] in ((1, 250), 1 / 250) and sous[34855] == 100
        assert 37500 not in sous and 40962 not in sous
        assert gps[1] == 'N' and np.allclose(np.array(gps[2], float).reshape(3, -1)[:, 0], (48, 51, 30))
        assert im.info['icc_profile'] == profil
    with tifffile.TiffFile(sortie) as t:
        xmp = t.pages.first.tags[700].value
        assert b'tiff:Orientation="1"' in xmp and b'Rating="4"' in xmp


def test_e5_02_metadonnees_jpeg_puis_tiff(tmp_path):
    source, profil = tmp_path / 'a.jpg', fabrique.profil('adobe')
    jpeg_renseigne(source, profil)
    avant = empreinte(source)
    premiere = Path(enregistrer(source))
    verifier_metadonnees(premiere, profil)
    b = lire(premiere)[1]    # orientation 6 dans le XMP : pixels tournés, résolution échangée
    assert b.valueof(282) == (200, 1) and b.valueof(283) == (300, 1)
    # la copie, TIFF avec répertoires EXIF et GPS, redonne les mêmes métadonnées
    image = lecture.charger(premiere)
    seconde = copie.enregistrer(image, tmp_path / 'd.tif', DROITE)
    verifier_metadonnees(seconde, profil)
    assert lire(seconde)[1].valueof(282) == (300, 1)    # tournée d'un quart de tour
    assert empreinte(source) == avant


@pytest.mark.parametrize('boutisme', ['<', '>'])
def test_e5_02_metadonnees_tiff(tmp_path, boutisme):
    iptc = b'\x1c\x02\x50\x00\x06Auteur\x00'
    xmp = b'<x:xmpmeta><tiff:Orientation>8</tiff:Orientation></x:xmpmeta>'
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(30, 40, 3, np.uint16), photometric='rgb', byteorder=boutisme,
                     metadata=None, description='Légende'.encode(), datetime='2024:01:02 03:04:05',
                     resolution=((720, 2), (118, 1)), resolutionunit=3,
                     extratags=[(315, 2, 0, 'Auteur', True), (33432, 2, 0, 'Droits', True),
                                (700, 1, len(xmp), xmp, True), (33723, 7, len(iptc), iptc, True)])
    avant = empreinte(source)
    a, b = lire(enregistrer(source))
    assert np.array_equal(a, tifffile.imread(source))
    assert b.valueof(270) == 'Légende' and b.valueof(306) == '2024:01:02 03:04:05'
    assert b.valueof(315) == 'Auteur' and b.valueof(33432) == 'Droits' and b.valueof(33723) == iptc
    assert b'>1<' in b.valueof(700)
    assert (b.valueof(282), b.valueof(283), b.valueof(296)) == ((360, 1), (118, 1), 3)    # 720/2 réduit
    assert b.valueof(34675) is None    # pas de profil dans l'original : aucun dans la copie
    assert empreinte(source) == avant


def test_e5_02_metadonnees_png(tmp_path):
    from PIL import PngImagePlugin

    infos = PngImagePlugin.PngInfo()
    infos.add_itxt('XML:com.adobe.xmp', '<x:xmpmeta>é</x:xmpmeta>')
    infos.add_text('Author', 'Auteur')
    infos.add_text('Description', 'Légende')
    exif = Image.Exif()
    exif[271] = 'Marque'
    source = tmp_path / 'a.png'
    Image.fromarray(fabrique.hasard(20, 30)).save(source, pnginfo=infos, exif=exif,
                                                 icc_profile=fabrique.profil('adobe'))
    _, b = lire(enregistrer(source))
    assert b.valueof(271) == 'Marque' and b.valueof(315) == 'Auteur' and 'é'.encode() in b.valueof(700)
    assert b.valueof(34675) == fabrique.profil('adobe')


def test_e5_02_profil_illisible_repris_tel_quel(ecrire):
    profil = fabrique.icc('tables', reference.matrice('srgb'), table=True)
    source = ecrire('a.tif', fabrique.hasard(20, 30), icc_=profil)
    image = lecture.charger(source)
    assert image.approchee
    a, b = lire(copie.enregistrer(image, source.parent / 'c.tif', DROITE, None))
    assert b.valueof(34675) == profil and np.array_equal(a, np.rot90(tifffile.imread(source), -1))
    with pytest.raises(copie.Echec, match='tons'):
        copie.enregistrer(image, source.parent / 'd.tif', reglages=rendu.Reglages(negatif=True))


def test_e5_02_canaux_supplementaires_refuses(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(20, 30, 4), extrasamples=[0])
    with pytest.raises(copie.Echec, match='Canaux'):
        enregistrer(source)
    assert contenu(tmp_path) == ['a.tif']


def test_e5_02_lue_par_zones(ecrire, qtbot, fenetre):
    a = fabrique.hasard(3000, 2000)
    source = ecrire('a.tif', a, tile=(256, 256), compression='adobe_deflate')
    image = lecture.charger(source, type('B', (threading.Event,), {'budget': 1 << 20})())
    assert isinstance(image, zones.ImageZones)
    sortie = copie.enregistrer(image, source.parent / 'c.tif', GAUCHE)
    assert np.array_equal(lire(sortie)[0], np.rot90(a))


def test_e5_02_trop_grande_pour_la_memoire(ecrire, monkeypatch, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(3000, 2000), tile=(256, 256))
    image = lecture.charger(source, type('B', (threading.Event,), {'budget': 1 << 20})())
    monkeypatch.setattr(lecture, 'memoire_disponible', lambda: lecture.RESERVE + 1000)
    with pytest.raises(copie.Echec, match='mémoire disponible'):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert contenu(tmp_path) == ['a.tif']


# E5.3
TONS = [{'exposition': 1.3}, {'exposition': -2.0}, {'contraste': 45}, {'contraste': -60}, {'negatif': True},
        {'gris': True}, {'exposition': .7, 'contraste': 30, 'negatif': True, 'gris': True},
        {'exposition': 4.0, 'contraste': -20}]


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('espace', ['srgb', 'adobe', 'rec2020'])
def test_e5_03_tons_contre_la_reference(ecrire, espace, dtype):
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(60, 80, 3, dtype)
    a[0] = np.linspace(0, maxi, 80).astype(dtype)[:, None]    # rampe neutre
    a[1] = np.arange(80, dtype=dtype)[:, None]                # ombres
    source = ecrire('a.tif', a, icc_=fabrique.profil(espace))
    image = lecture.charger(source)
    for k, r in enumerate(TONS):
        sortie = copie.enregistrer(image, source.parent / f'{k}.tif', reglages=rendu.Reglages(**r))
        lu, b = lire(sortie)
        assert lu.dtype == dtype and b.valueof(34675) == fabrique.profil(espace)
        attendu = reference.copie(a, espace, maxi, **r)
        if dtype == np.uint8:
            assert np.abs(lu - attendu).max() <= 1, r
        else:    # primaires de la référence contre balises arrondies du profil : écart jugé à l'affichage
            ecart = np.abs(reference.vers_ecran(reference.lineaire(lu.astype(float), espace, maxi), espace, 'srgb')
                           - reference.vers_ecran(reference.lineaire(attendu, espace, maxi), espace, 'srgb'))
            assert ecart.max() <= 1, (r, ecart.max())


def test_e5_03_negatif_srgb_exact_et_alpha_conserve(ecrire):
    a = fabrique.hasard(40, 50, 4, np.uint16)
    source = ecrire('a.tif', a)
    lu, b = lire(enregistrer(source, reglages=rendu.Reglages(negatif=True)))
    assert np.abs(lu[..., :3].astype(int) - (65535 - a[..., :3].astype(int))).max() <= 1
    assert np.array_equal(lu[..., 3], a[..., 3]) and b.valueof(34675) is None


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e5_03_gris_blanc_zero(ecrire, dtype):
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(30, 40, 1, dtype)[:, :, 0]
    source = ecrire('a.tif', a, photometric='miniswhite')
    lu, b = lire(enregistrer(source, reglages=rendu.Reglages(exposition=1.0)))
    attendu = reference.copie(np.dstack([maxi - a] * 3), 'srgb', maxi, exposition=1.0)[..., 0]
    assert b.valueof(262) == 1 and np.abs(lu - attendu).max() <= 1


def test_e5_03_alpha_associe(ecrire):
    couleur = fabrique.hasard(30, 40, 3, np.uint16)
    alpha = fabrique.hasard(30, 40, 1, np.uint16, graine=2) // 2 + 30000
    associe = np.dstack([np.rint(couleur * (alpha / 65535)).astype(np.uint16), alpha])
    source = ecrire('a.tif', associe, extrasamples=['assocalpha'])
    lu, b = lire(enregistrer(source, reglages=rendu.Reglages(negatif=True)))
    attendu = (65535 - couleur.astype(float)) * (alpha / 65535)
    assert b.valueof(338) == (1,) or b.valueof(338) == 1
    assert np.abs(lu[..., :3] - attendu).max() <= 3 and np.array_equal(lu[..., 3], alpha[..., 0])


@pytest.mark.parametrize('espace,dtype', [('srgb', np.uint8), ('srgb', np.uint16), ('adobe', np.uint8),
                                          ('adobe', np.uint16), ('rec2020', np.uint16)])
def test_e5_03_contraste_ecart_avec_l_ecran(ecrire, espace, dtype):
    """Copie affichée sans aide contre original affiché avec : 2 niveaux au plus sur un écran sRGB.

    Adobe RGB 8 bits : canaux à 128 et plus seulement, le format ne pouvant pas tenir 2 niveaux dessous."""
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(256, 256, 3, dtype)
    a[:64] = (fabrique.hasard(64, 256, 1, dtype) // 8)    # ombres neutres
    source = ecrire('a.tif', a, icc_=fabrique.profil(espace))
    image = lecture.charger(source)
    vers = np.linalg.inv(reference.matrice('srgb')) @ reference.matrice(espace)
    etroit = espace == 'adobe' and dtype == np.uint8
    pire = 0
    for k, r in enumerate([{'contraste': c} for c in (-100, -40, 40, 100)] + [{'contraste': 50, 'exposition': 1.0},
                                                                             {'contraste': 30, 'negatif': True}]):
        lu = lire(copie.enregistrer(image, source.parent / f'{k}.tif', reglages=rendu.Reglages(**r)))[0]
        ecran = reference.chaine(a, espace, 'srgb', maxi, **r)
        relu = reference.rendu(lu, espace, 'srgb', maxi)
        lin = reference.lineaire(a.astype(float), espace, maxi)
        if r.get('negatif'):
            lin = reference._srgb(1 - reference._srgb_inv(lin))
        lin = lin * 2.0 ** r.get('exposition', 0)
        s = np.clip(lin, 0, 1) @ vers.T
        # hors comparaison : couleurs hors gamut sRGB, et valeurs que le fichier ne peut pas contenir
        dans = ((s >= -1e-4) & (s <= 1 + 1e-4) & (lin <= 1 + 1e-4)).all(-1)
        assert dans.mean() > .2
        compare = np.repeat(dans[..., None], 3, -1)
        if etroit:    # canal sombre en sRGB : un pas de code Adobe RGB 8 bits y vaut jusqu'à 13 niveaux
            compare &= ecran >= 128
        pire = max(pire, np.abs(ecran - relu)[compare].max())
    print(f'contraste {espace} {dtype.__name__} : {pire:.0f} niveau(x)')
    assert pire <= 2


# E5.4
def ralentir(monkeypatch, action, a_partir=3):
    """Appelle `action` à la bande compressée numéro `a_partir`."""
    vrai, compte = imagecodecs.zlib_encode, []

    def encode(*a, **k):
        compte.append(1)
        if len(compte) >= a_partir:
            action()
        return vrai(*a, **k)

    monkeypatch.setattr(imagecodecs, 'zlib_encode', encode)


@pytest.mark.parametrize('moment', ['debut', 'bandes', 'relecture', 'placement'])
def test_e5_04_annulation(ecrire, tmp_path, monkeypatch, moment):
    source = ecrire('a.tif', fabrique.hasard(3000, 1000))
    image, annule = lecture.charger(source), threading.Event()
    if moment == 'debut':
        annule.set()
    elif moment == 'bandes':
        ralentir(monkeypatch, annule.set)
    else:
        nom = '_verifier_copie' if moment == 'relecture' else '_intact'
        vrai, compte = getattr(copie, nom), []

        def puis_annuler(*a):
            compte.append(1)
            if moment == 'relecture' or len(compte) == 3:
                annule.set()
            vrai(*a)

        monkeypatch.setattr(copie, nom, puis_annuler)
    with pytest.raises(copie.Annule):
        copie.enregistrer(image, tmp_path / 'c.tif', annule=annule)
    assert contenu(tmp_path) == ['a.tif']


@pytest.mark.parametrize('code,message', [(errno.ENOSPC, textes.DISQUE_PLEIN), (errno.EACCES, textes.REFUSE),
                                          (errno.EIO, 'panne')])
def test_e5_04_erreur_en_cours_d_ecriture(ecrire, tmp_path, monkeypatch, code, message):
    source = ecrire('a.tif', fabrique.hasard(3000, 1000))

    def panne():
        raise OSError(code, 'panne')

    ralentir(monkeypatch, panne)
    with pytest.raises(copie.Echec, match=message):
        enregistrer(source)
    assert contenu(tmp_path) == ['a.tif']


def test_e5_04_relecture_fausse(ecrire, tmp_path, monkeypatch):
    """Un fichier qui ne redonne pas les pixels n'est pas mis en place."""
    source = ecrire('a.tif', fabrique.hasard(300, 100))
    vrai = imagecodecs.zlib_encode
    monkeypatch.setattr(imagecodecs, 'zlib_encode', lambda b, n: vrai(np.zeros_like(b), n))
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        enregistrer(source)
    assert contenu(tmp_path) == ['a.tif']


def test_e5_04_dossier_interdit_ou_absent(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(30, 40))
    ferme = tmp_path / 'ferme'
    ferme.mkdir(mode=0o500)
    try:
        with pytest.raises(copie.Echec, match=textes.REFUSE):
            enregistrer(source, 'ferme/c.tif')
        with pytest.raises(copie.Echec, match=textes.DOSSIER_ABSENT):
            enregistrer(source, 'absent/c.tif')
        assert contenu(ferme) == []
    finally:
        ferme.chmod(0o700)


def test_e5_04_original_disparu_ou_modifie(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabrique.ecrire(source, fabrique.hasard(3000, 1000))
    image = lecture.charger(source)
    def deplacer():    # appelé par plusieurs fils à la fois
        try:
            source.rename(tmp_path / 'parti.tif')
        except FileNotFoundError:
            pass

    ralentir(monkeypatch, deplacer)
    with pytest.raises(copie.Echec, match=textes.ORIGINAL_ABSENT):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert contenu(tmp_path) == ['parti.tif']
    os.utime(tmp_path / 'parti.tif', ns=(1, 1))
    (tmp_path / 'parti.tif').rename(source)
    with pytest.raises(copie.Echec, match=textes.ORIGINAL_CHANGE):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert contenu(tmp_path) == ['a.tif']


# fenêtre
def entree(w):
    menu = w.menu_image(w.vue.rect().center())
    return next(a for a in menu.actions() if a.text() == textes.COPIE_MENU)


def finir(qtbot, w):
    qtbot.waitUntil(lambda: not w.ecriture.occupe(), timeout=8000)


def test_e5_01_dialogue(ecrire, qtbot, fenetre, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(60, 90, 3, np.uint16))
    ecrire('b.tif', fabrique.hasard(60, 90))
    w = fenetre(source)
    assert not w.puce.isVisible()
    w.vue.tourner(DROITE)
    w.vue.regler(exposition=.5)
    assert w.puce.isVisible() and w.b_copie.isEnabled()
    w.b_copie.click()
    d = w.dialogue_copie
    assert d.isVisible() and d.c_rotation.isChecked() and d.c_rotation.isEnabled()
    assert d.c_tons.isEnabled() and not d.c_tons.isChecked()
    assert d.resume.text() == 'Rotation de 90° à droite, exposition +0,5 IL'
    assert d.destination == str(source.parent / 'a_copie.tif') and d.format.text() == 'TIFF 16 bits, deflate'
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
    assert not d.isVisible() and not w.ecriture.occupe() and contenu(source.parent) == ['a.tif', 'b.tif']


def test_e5_02_de_la_pastille_a_la_liste(ecrire, qtbot, fenetre):
    a = fabrique.hasard(60, 90)
    source = ecrire('a.tif', a)
    ecrire('b.tif', a)
    w = fenetre(source)
    w.vue.tourner(MIROIR_H)
    w.b_copie.click()
    w.dialogue_copie.valider.click()
    assert w.avis.isVisible() and w.avis.texte.text() == textes.COPIE_EN_COURS and w.avis.annuler.isVisible()
    finir(qtbot, w)
    assert w.avis.texte.text() == 'Copie enregistrée : a_copie.tif' and w.avis.minuterie.isActive()
    qtbot.waitUntil(lambda: w.position.text() == '1 / 3', timeout=5000)
    assert w.courant == str(source) and w.vue.image.chemin == str(source) and w.vue.pose == MIROIR_H
    assert np.array_equal(lire(source.parent / 'a_copie.tif')[0], np.fliplr(a))


def test_e5_03_case_des_tons(ecrire, qtbot, fenetre):
    a = fabrique.hasard(40, 50)
    source = ecrire('a.tif', a)
    w = fenetre(source)
    w.vue.regler(negatif=True)
    w.enregistrer_copie()
    d = w.dialogue_copie
    assert not d.c_rotation.isEnabled() and not d.c_rotation.isChecked() and not d.c_tons.isChecked()
    d.c_tons.setChecked(True)
    d.valider.click()
    finir(qtbot, w)
    assert np.abs(lire(source.parent / 'a_copie.tif')[0].astype(int) - (255 - a.astype(int))).max() <= 1


def test_e5_01_entree_du_menu_et_cote_actif(ecrire, qtbot, fenetre):
    a = ecrire('a.tif', fabrique.hasard(40, 50))
    b = ecrire('b.tif', fabrique.hasard(40, 50, graine=3))
    w = fenetre(a)
    w.comparer(str(b))
    attendre(qtbot, w)
    assert entree(w).isEnabled() and w.vue.actif == 1
    entree(w).trigger()
    assert w.dialogue_copie.destination == str(a.parent / 'b_copie.tif')
    w.dialogue_copie.valider.click()
    finir(qtbot, w)
    assert np.array_equal(lire(a.parent / 'b_copie.tif')[0], tifffile.imread(b))


def test_e5_01_aucune_touche_n_enregistre(ecrire, qtbot, fenetre):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)
    w.vue.tourner(DROITE)
    for mods in (Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier, Qt.ControlModifier | Qt.ShiftModifier):
        for cle in (Qt.Key_S, Qt.Key_E, Qt.Key_W, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            touche(w, cle, mods)
    assert w.dialogue_copie is None and contenu(source.parent) == ['a.tif']


def test_e5_01_indisponible(ecrire, qtbot, fenetre, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)
    image = w.vue.image
    for champ, valeur in (('nef', True), ('apercu', (2, 2))):
        setattr(image, champ, valeur)
        w._etat_outils()
        assert not w.copie_possible() and not entree(w).isEnabled() and not w.b_copie.isEnabled()
        with pytest.raises(copie.Echec):
            copie.enregistrer(image, tmp_path / 'c.tif')
        setattr(image, champ, False if champ == 'nef' else None)
    assert entree(w).isEnabled() and contenu(tmp_path) == ['a.tif']


@pytest.mark.parametrize('comment', ['annuler', 'fermer'])
def test_e5_04_annuler_ou_fermer(ecrire, qtbot, fenetre, monkeypatch, comment):
    source = ecrire('a.tif', fabrique.hasard(6000, 1000))
    w = fenetre(source)
    commence = threading.Event()
    ralentir(monkeypatch, lambda: (commence.set(), time.sleep(.1)), 1)
    w.enregistrer_copie()
    w.dialogue_copie.valider.click()
    assert not w.copie_possible()
    assert commence.wait(5)
    assert any(n.endswith('.partiel') and n.startswith('.a_copie.depoli-') for n in contenu(source.parent))
    if comment == 'annuler':
        w.avis.annuler.click()
        finir(qtbot, w)
        assert not w.avis.isVisible()
    else:
        w.close()
    assert contenu(source.parent) == ['a.tif']


def test_e5_04_message_d_echec(ecrire, qtbot, fenetre, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    w = fenetre(source)

    def plein():
        raise OSError(errno.ENOSPC, 'plein')

    ralentir(monkeypatch, plein, 1)
    w.enregistrer_copie()
    w.dialogue_copie.valider.click()
    finir(qtbot, w)
    assert w.avis.texte.text() == 'Copie non enregistrée : Disque plein' and w.avis.fermer.isVisible()


def test_e5_02_resume():
    r = rendu.Reglages(contraste=-10, negatif=True, gris=True)
    assert resume(copie.DROIT, r) == f'Contraste -10, négatif, {GRIS_}'
    assert resume(copie.DROIT, rendu.NEUTRE) == textes.SANS_MODIFICATION
    assert len(textes.ROTATIONS) == 7
