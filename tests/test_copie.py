"""Enregistrer une copie : noms, pixels, métadonnées, tons, interruptions."""
import errno
import os
import threading
from pathlib import Path

import fabrique
import imagecodecs
import numpy as np
import pytest
import reference
import tifffile
from conftest import empreinte
from PIL import Image

from depoli import copie, rendu, systeme, textes
from depoli.interface.enregistrement import resume
from depoli.lecture import fichier, memoire
from depoli.orientation import DROITE
from outils import fichiers_de, lire_tiff, ralentir

GRIS_ = 'gris'






def enregistrer(source, nom='c.tif', **options):
    image = fichier.charger(source)
    return copie.enregistrer(image, source.parent / nom, **options)


def test_refuse_tout_nom_existant(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(20, 30))
    autre = ecrire('b.tif', fabrique.hasard(20, 30, graine=1))
    os.symlink(source, tmp_path / 'lien.tif')
    os.symlink(tmp_path / 'absent', tmp_path / 'casse.tif')    # lien vers rien
    os.link(source, tmp_path / 'physique.tif')
    (tmp_path / 'dossier.tif').mkdir()
    avant = fichiers_de(tmp_path)
    image = fichier.charger(source)
    for nom in ('a.tif', 'b.tif', 'B.TIF', 'A.Tif', 'lien.tif', 'casse.tif', 'physique.tif', 'dossier.tif',
                './a.tif'):
        with pytest.raises(copie.Echec, match=textes.NOM_PRIS):
            copie.enregistrer(image, f'{tmp_path}/{nom}')
    assert fichiers_de(tmp_path) == avant and not (tmp_path / 'absent').exists()
    assert autre.exists()


@pytest.mark.parametrize('sans_lien', [False, True])
def test_course_avant_la_mise_en_place(ecrire, tmp_path, monkeypatch, sans_lien):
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
    assert cible.read_bytes() == b'autre programme' and fichiers_de(tmp_path) == ['a.tif', 'c.tif']


def test_sans_liens_physiques(ecrire, tmp_path, monkeypatch):
    """NAS ou FAT : renommage sans remplacement ; sans lui non plus, refus."""
    source = ecrire('a.tif', fabrique.hasard(20, 30))

    def refus(*_):
        raise OSError(errno.EOPNOTSUPP, 'non')

    monkeypatch.setattr(os, 'link', refus)
    assert np.array_equal(lire_tiff(enregistrer(source))[0], fichier.charger(source).valeurs)
    assert fichiers_de(tmp_path) == ['a.tif', 'c.tif']

    def refus_renommage(*_):
        raise OSError(errno.EINVAL, 'non')

    monkeypatch.setattr(copie.systeme, 'renommer_sans_remplacer', refus_renommage)
    with pytest.raises(copie.Echec, match='garantit'):
        enregistrer(source, 'd.tif')
    assert fichiers_de(tmp_path) == ['a.tif', 'c.tif']


def test_renommage_sans_remplacer(tmp_path):
    (tmp_path / 'a').write_bytes(b'a')
    (tmp_path / 'b').write_bytes(b'b')
    with pytest.raises(FileExistsError):
        copie.systeme.renommer_sans_remplacer(tmp_path / 'a', tmp_path / 'b')
    assert (tmp_path / 'a').read_bytes() == b'a' and (tmp_path / 'b').read_bytes() == b'b'


def test_nom_propose(tmp_path):
    source = tmp_path / 'vue 1.jpg'
    assert copie.proposer(source) == str(tmp_path / 'vue 1_copie.tif')
    (tmp_path / 'vue 1_copie.tif').touch()
    (tmp_path / 'VUE 1_COPIE_2.TIF').touch()
    assert copie.proposer(source) == str(tmp_path / 'vue 1_copie_3.tif')
    assert copie.nommer('x.bmp', 'tif') == ('x.bmp.tif', 'tif') and copie.nommer('x.TIFF', 'png') == ('x.TIFF', 'tif')


CAS = [('gris8', 'tif', 1, np.uint8, {}), ('gris16', 'tif', 1, np.uint16, {}), ('ga16', 'tif', 2, np.uint16, {}),
       ('rvb8', 'tif', 3, np.uint8, {'compression': 'lzw'}), ('rvb16', 'tif', 3, np.uint16, {'byteorder': '>'}),
       ('rvba8', 'tif', 4, np.uint8, {}), ('blanc0', 'tif', 1, np.uint8, {'photometric': 'miniswhite'}),
       ('jpg', 'jpg', 3, np.uint8, {}), ('png16', 'png', 3, np.uint16, {}), ('png4', 'png', 4, np.uint8, {})]


@pytest.mark.parametrize('nom,ext,nc,dtype,options', CAS, ids=[c[0] for c in CAS])
def test_pixels_identiques(ecrire, nom, ext, nc, dtype, options):
    source = ecrire(f'{nom}.{ext}', fabrique.hasard(1500, 700, nc, dtype), **options)
    if ext == 'tif':
        attendu = tifffile.imread(source)
    else:
        attendu = np.array(Image.open(source)) if ext == 'jpg' else imagecodecs.png_decode(source.read_bytes())
    sortie = enregistrer(source)
    a, balises_ = lire_tiff(sortie)
    assert a.dtype == dtype and np.array_equal(a, attendu)
    assert balises_.valueof(274) == 1 and balises_.valueof(259) == 8 and balises_.valueof(317) == 2
    assert balises_.valueof(262) == {'blanc0': 0}.get(nom, 1 if nc <= 2 else 2)
    if dtype == np.uint8 and nc != 2:    # seconde lecture, par libtiff
        with Image.open(sortie) as im:
            lu = np.array(im)
        assert np.array_equal(255 - lu if nom == 'blanc0' else lu, attendu)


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


def test_metadonnees_jpeg_puis_tiff(tmp_path):
    source, profil = tmp_path / 'a.jpg', fabrique.profil('adobe')
    jpeg_renseigne(source, profil)
    avant = empreinte(source)
    premiere = Path(enregistrer(source))
    verifier_metadonnees(premiere, profil)
    b = lire_tiff(premiere)[1]    # orientation 6 dans le XMP : pixels tournés, résolution échangée
    assert b.valueof(282) == (200, 1) and b.valueof(283) == (300, 1)
    # la copie, TIFF avec répertoires EXIF et GPS, redonne les mêmes métadonnées
    image = fichier.charger(premiere)
    seconde = copie.enregistrer(image, tmp_path / 'd.tif', DROITE)
    verifier_metadonnees(seconde, profil)
    assert lire_tiff(seconde)[1].valueof(282) == (300, 1)    # tournée d'un quart de tour
    assert empreinte(source) == avant


@pytest.mark.parametrize('boutisme', ['<', '>'])
def test_metadonnees_tiff(tmp_path, boutisme):
    iptc = b'\x1c\x02\x50\x00\x06Auteur\x00'
    xmp = b'<x:xmpmeta><tiff:Orientation>8</tiff:Orientation></x:xmpmeta>'
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(30, 40, 3, np.uint16), photometric='rgb', byteorder=boutisme,
                     metadata=None, description='Légende'.encode(), datetime='2024:01:02 03:04:05',
                     resolution=((720, 2), (118, 1)), resolutionunit=3,
                     extratags=[(315, 2, 0, 'Auteur', True), (33432, 2, 0, 'Droits', True),
                                (700, 1, len(xmp), xmp, True), (33723, 7, len(iptc), iptc, True)])
    avant = empreinte(source)
    a, b = lire_tiff(enregistrer(source))
    assert np.array_equal(a, tifffile.imread(source))
    assert b.valueof(270) == 'Légende' and b.valueof(306) == '2024:01:02 03:04:05'
    assert b.valueof(315) == 'Auteur' and b.valueof(33432) == 'Droits' and b.valueof(33723) == iptc
    assert b'>1<' in b.valueof(700)
    assert (b.valueof(282), b.valueof(283), b.valueof(296)) == ((360, 1), (118, 1), 3)    # 720/2 réduit
    assert b.valueof(34675) is None    # pas de profil dans l'original : aucun dans la copie
    assert empreinte(source) == avant


def test_metadonnees_png(tmp_path):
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
    _, b = lire_tiff(enregistrer(source))
    assert b.valueof(271) == 'Marque' and b.valueof(315) == 'Auteur' and 'é'.encode() in b.valueof(700)
    assert b.valueof(34675) == fabrique.profil('adobe')


def test_profil_illisible_repris_tel_quel(ecrire):
    profil = fabrique.icc('tables', reference.matrice('srgb'), table=True)
    source = ecrire('a.tif', fabrique.hasard(20, 30), icc_=profil)
    image = fichier.charger(source)
    assert image.approchee
    a, b = lire_tiff(copie.enregistrer(image, source.parent / 'c.tif', DROITE, None))
    assert b.valueof(34675) == profil and np.array_equal(a, np.rot90(tifffile.imread(source), -1))
    with pytest.raises(copie.Echec, match='tons'):
        copie.enregistrer(image, source.parent / 'd.tif', reglages=rendu.Reglages(negatif=True))


def test_canaux_supplementaires_refuses(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(20, 30, 4), extrasamples=[0])
    with pytest.raises(copie.Echec, match='Canaux'):
        enregistrer(source)
    assert fichiers_de(tmp_path) == ['a.tif']


def test_trop_grande_pour_la_memoire(ecrire, monkeypatch, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(3000, 2000), tile=(256, 256))
    image = fichier.charger(source, type('B', (threading.Event,), {'budget': 1 << 20})())
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 1000)
    with pytest.raises(copie.Echec, match='mémoire disponible'):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert fichiers_de(tmp_path) == ['a.tif']


TONS = [{'exposition': 1.3}, {'exposition': -2.0}, {'contraste': 45}, {'contraste': -60}, {'negatif': True},
        {'gris': True}, {'exposition': .7, 'contraste': 30, 'negatif': True, 'gris': True},
        {'exposition': 4.0, 'contraste': -20}]


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('espace', ['srgb', 'adobe', 'rec2020'])
def test_tons_contre_la_reference(ecrire, espace, dtype):
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(60, 80, 3, dtype)
    a[0] = np.linspace(0, maxi, 80).astype(dtype)[:, None]    # rampe neutre
    a[1] = np.arange(80, dtype=dtype)[:, None]                # ombres
    source = ecrire('a.tif', a, icc_=fabrique.profil(espace))
    image = fichier.charger(source)
    for k, r in enumerate(TONS):
        sortie = copie.enregistrer(image, source.parent / f'{k}.tif', reglages=rendu.Reglages(**r))
        lu, b = lire_tiff(sortie)
        assert lu.dtype == np.uint16 and b.valueof(34675) == fabrique.profil(espace)
        attendu = reference.copie(a, espace, maxi, **r)
        # primaires de la référence contre balises arrondies du profil : écart jugé à l'affichage
        ecart = np.abs(reference.vers_ecran(reference.lineaire(lu.astype(float), espace, 65535), espace, 'srgb')
                       - reference.vers_ecran(reference.lineaire(attendu, espace, 65535), espace, 'srgb'))
        assert ecart.max() <= 1, (r, ecart.max())


def test_negatif_srgb_exact_et_alpha_conserve(ecrire):
    a = fabrique.hasard(40, 50, 4, np.uint16)
    source = ecrire('a.tif', a)
    lu, b = lire_tiff(enregistrer(source, reglages=rendu.Reglages(negatif=True)))
    assert np.abs(lu[..., :3].astype(int) - (65535 - a[..., :3].astype(int))).max() <= 1
    assert np.array_equal(lu[..., 3], a[..., 3]) and b.valueof(34675) is None


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_gris_blanc_zero(ecrire, dtype):
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(30, 40, 1, dtype)[:, :, 0]
    source = ecrire('a.tif', a, photometric='miniswhite')
    lu, b = lire_tiff(enregistrer(source, reglages=rendu.Reglages(exposition=1.0)))
    attendu = reference.copie(np.dstack([maxi - a] * 3), 'srgb', maxi, exposition=1.0)[..., 0]
    assert lu.dtype == np.uint16
    assert b.valueof(262) == 1 and np.abs(lu - attendu).max() <= 1


def test_alpha_associe(ecrire):
    couleur = fabrique.hasard(30, 40, 3, np.uint16)
    alpha = fabrique.hasard(30, 40, 1, np.uint16, graine=2) // 2 + 30000
    associe = np.dstack([np.rint(couleur * (alpha / 65535)).astype(np.uint16), alpha])
    source = ecrire('a.tif', associe, extrasamples=['assocalpha'])
    lu, b = lire_tiff(enregistrer(source, reglages=rendu.Reglages(negatif=True)))
    attendu = (65535 - couleur.astype(float)) * (alpha / 65535)
    assert b.valueof(338) == (1,) or b.valueof(338) == 1
    assert np.abs(lu[..., :3] - attendu).max() <= 3 and np.array_equal(lu[..., 3], alpha[..., 0])


@pytest.mark.parametrize('espace,dtype', [('srgb', np.uint8), ('srgb', np.uint16), ('adobe', np.uint8),
                                          ('adobe', np.uint16), ('rec2020', np.uint16)])
def test_e18_01_contraste_ecart_avec_l_ecran(ecrire, espace, dtype):
    """Copie affichée sans aide contre original affiché avec : 2 niveaux au plus sur un écran sRGB, canaux sombres
    d'un Adobe RGB 8 bits compris."""
    maxi = np.iinfo(dtype).max
    a = fabrique.hasard(256, 256, 3, dtype)
    a[:64] = (fabrique.hasard(64, 256, 1, dtype) // 8)    # ombres neutres
    source = ecrire('a.tif', a, icc_=fabrique.profil(espace))
    image = fichier.charger(source)
    vers = np.linalg.inv(reference.matrice('srgb')) @ reference.matrice(espace)
    pire = 0
    for k, r in enumerate([{'contraste': c} for c in (-100, -40, 40, 100)] + [{'contraste': 50, 'exposition': 1.0},
                                                                             {'contraste': 30, 'negatif': True}]):
        lu = lire_tiff(copie.enregistrer(image, source.parent / f'{k}.tif', reglages=rendu.Reglages(**r)))[0]
        ecran = reference.chaine(a, espace, 'srgb', maxi, **r)
        relu = reference.rendu(lu, espace, 'srgb', 65535)
        lin = reference.lineaire(a.astype(float), espace, maxi)
        if r.get('negatif'):
            lin = reference._srgb(1 - reference._srgb_inv(lin))
        lin = lin * 2.0 ** r.get('exposition', 0)
        s = np.clip(lin, 0, 1) @ vers.T
        # hors comparaison : couleurs hors gamut sRGB, et valeurs que le fichier ne peut pas contenir
        dans = ((s >= -1e-4) & (s <= 1 + 1e-4) & (lin <= 1 + 1e-4)).all(-1)
        assert dans.mean() > .2
        compare = np.repeat(dans[..., None], 3, -1)
        pire = max(pire, np.abs(ecran - relu)[compare].max())
    print(f'contraste {espace} {dtype.__name__} : {pire:.0f} niveau(x)')
    assert pire <= 2




@pytest.mark.parametrize('moment', ['debut', 'bandes', 'relecture', 'placement'])
def test_annulation(ecrire, tmp_path, monkeypatch, moment):
    source = ecrire('a.tif', fabrique.hasard(3000, 1000))
    image, annule = fichier.charger(source), threading.Event()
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
    assert fichiers_de(tmp_path) == ['a.tif']


@pytest.mark.parametrize('code,message', [(errno.ENOSPC, textes.DISQUE_PLEIN), (errno.EACCES, textes.REFUSE),
                                          (errno.EIO, 'panne')])
def test_erreur_en_cours_d_ecriture(ecrire, tmp_path, monkeypatch, code, message):
    source = ecrire('a.tif', fabrique.hasard(3000, 1000))

    def panne():
        raise OSError(code, 'panne')

    ralentir(monkeypatch, panne)
    with pytest.raises(copie.Echec, match=message):
        enregistrer(source)
    assert fichiers_de(tmp_path) == ['a.tif']


def test_relecture_fausse(ecrire, tmp_path, monkeypatch):
    """Un fichier qui ne redonne pas les pixels n'est pas mis en place."""
    source = ecrire('a.tif', fabrique.hasard(300, 100))
    vrai = imagecodecs.zlib_encode
    monkeypatch.setattr(imagecodecs, 'zlib_encode', lambda b, n: vrai(np.zeros_like(b), n))
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        enregistrer(source)
    assert fichiers_de(tmp_path) == ['a.tif']


def test_dossier_interdit_ou_absent(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(30, 40))
    ferme = tmp_path / 'ferme'
    ferme.mkdir(mode=0o500)
    try:
        with pytest.raises(copie.Echec, match=textes.REFUSE):
            enregistrer(source, 'ferme/c.tif')
        with pytest.raises(copie.Echec, match=textes.DOSSIER_ABSENT):
            enregistrer(source, 'absent/c.tif')
        assert fichiers_de(ferme) == []
    finally:
        ferme.chmod(0o700)


def test_original_disparu_ou_modifie(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabrique.ecrire(source, fabrique.hasard(3000, 1000))
    image = fichier.charger(source)
    def deplacer():    # appelé par plusieurs fils à la fois
        try:
            source.rename(tmp_path / 'parti.tif')
        except FileNotFoundError:
            pass

    ralentir(monkeypatch, deplacer)
    with pytest.raises(copie.Echec, match=textes.ORIGINAL_ABSENT):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert fichiers_de(tmp_path) == ['parti.tif']
    os.utime(tmp_path / 'parti.tif', ns=(1, 1))
    (tmp_path / 'parti.tif').rename(source)
    with pytest.raises(copie.Echec, match=textes.ORIGINAL_CHANGE):
        copie.enregistrer(image, tmp_path / 'c.tif')
    assert fichiers_de(tmp_path) == ['a.tif']


def test_resume():
    r = rendu.Reglages(contraste=-10, negatif=True, gris=True)
    assert resume(copie.DROIT, r) == f'Contraste -10, négatif, {GRIS_}'
    assert resume(copie.DROIT, rendu.NEUTRE) == textes.SANS_MODIFICATION
    assert len(textes.ROTATIONS) == 7


@pytest.mark.parametrize('rapide', [False, True])
def test_e18_01_profondeur(ecrire, tmp_path, rapide):
    """8 bits sans tons : le fichier tel quel ; tons recalculés : 16 bits, alpha gardé à sa valeur, dans les deux sortes
    de copie et dans les niveaux de la pyramide."""
    a = fabrique.hasard(700, 900, 4)
    image = fichier.charger(ecrire('a.tif', a))
    for nom, reglages, dtype in (('sans', None, np.uint8), ('avec', rendu.Reglages(negatif=True), np.uint16)):
        sortie = copie.enregistrer(image, tmp_path / f'{nom}.tif', reglages=reglages, rapide=rapide)
        assert copie.profondeur(image, reglages is not None) == np.iinfo(dtype).bits
        with tifffile.TiffFile(sortie) as t:
            pages = [t.pages.first, *(t.pages.first.pages or ())]
            assert len(pages) == (2 if rapide else 1) and all(p.dtype == dtype for p in pages)
            lu = pages[0].asarray()
            reduit = pages[-1].asarray()
        if reglages is None:
            assert np.array_equal(lu, a)
        else:
            assert np.array_equal(lu[..., 3], a[..., 3].astype(int) * 257)
            assert np.abs(lu[..., :3].astype(int) - (65535 - a[..., :3].astype(int) * 257)).max() <= 1
            assert reduit[..., 3].mean() == pytest.approx(lu[..., 3].mean(), rel=.01)
