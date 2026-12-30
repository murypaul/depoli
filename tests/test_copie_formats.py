"""Lot 23 : format de la copie. Relectures par d'autres lecteurs que Dépoli quand il y en a."""
import io
import json
import shutil
import struct
import subprocess
import threading

import fabrique
import imagecodecs
import numpy as np
import pytest
import reference
import tifffile
from PIL import Image, ImageCms, ImageOps

from depoli import cadre, copie, formats_copie, rendu, textes
from depoli.lecture import balises, fichier, zones
from depoli.lecture.erreurs import Annule
from depoli.orientation import DROIT, DROITE, GAUCHE, MIROIR_H, MIROIR_V, composer, poser
from outils import fichiers_de

POSES = (DROIT, DROITE, GAUCHE, composer(DROITE, DROITE), MIROIR_H, MIROIR_V, composer(MIROIR_H, DROITE),
         composer(MIROIR_H, GAUCHE))
SANS_PERTE = ('png', 'jxl', 'jp2', 'webp')
TOUS = ('tif', *SANS_PERTE, 'jpg')
EXIFTOOL = shutil.which('exiftool')


def lu_ailleurs(chemin):
    """Valeurs relues sans le code de Dépoli."""
    octets = chemin.read_bytes()
    if chemin.suffix == '.png':
        a = imagecodecs.png_decode(octets)
    elif chemin.suffix == '.jxl':
        a = imagecodecs.jpegxl_decode(octets)
    elif chemin.suffix == '.jp2':    # le flux seul : imagecodecs convertirait selon le profil du conteneur
        a = imagecodecs.jpeg2k_decode(octets[octets.index(b'jp2c') + 4:])
    elif chemin.suffix == '.tif':
        a = tifffile.imread(chemin)
    else:
        with Image.open(chemin) as im:
            a = np.array(im)
    return a[:, :, None] if a.ndim == 2 else a


def tags(chemin, *noms):
    """Balises vues par exiftool."""
    sortie = subprocess.run([EXIFTOOL, '-j', '-n', '-G1', *noms, str(chemin)], capture_output=True, text=True,
                            check=True)
    return json.loads(sortie.stdout)[0]


def copier(source, nom, *args, **options):
    return source.parent / copie.enregistrer(fichier.charger(source), source.parent / nom, *args, **options)


def gris_icc():
    """Profil ICC gris minimal : courbe gamma 2,2."""
    def xyz(x, y, z):
        return b'XYZ \0\0\0\0' + struct.pack('>3i', *(round(v * 65536) for v in (x, y, z)))

    texte = b'desc\0\0\0\0' + struct.pack('>I', 5) + b'gris\0' + bytes(79)
    balises_ = [(b'desc', texte), (b'wtpt', xyz(.9642, 1, .8249)), (b'kTRC', b'curv\0\0\0\0' +
                struct.pack('>IH', 1, 563) + b'\0\0'), (b'cprt', b'text\0\0\0\0libre\0\0\0')]
    table, donnees, debut = b'', b'', 132 + 12 * len(balises_)
    for nom, v in balises_:
        v += bytes(-len(v) % 4)
        table += struct.pack('>4sII', nom, debut + len(donnees), len(v))
        donnees += v
    corps = struct.pack('>I', len(balises_)) + table + donnees
    tete = bytearray(128)
    struct.pack_into('>I4sI4s4s4s', tete, 0, 128 + len(corps), b'', 0x02400000, b'mntr', b'GRAY', b'XYZ ')
    tete[36:40] = b'acsp'
    tete[68:80] = xyz(.9642, 1, .8249)[8:]
    return bytes(tete) + corps


# E23.3 : sans perte
CAS = [(cle, nc, dtype) for cle in SANS_PERTE for nc in (1, 2, 3, 4) for dtype in (np.uint8, np.uint16)
       if cle != 'webp' or nc >= 3 and dtype == np.uint8]


def source_png(tmp_path, a):
    chemin = tmp_path / 'a.png'
    chemin.write_bytes(imagecodecs.png_encode(a[:, :, 0] if a.shape[2] == 1 else a))
    return chemin


@pytest.mark.parametrize('cle,nc,dtype', CAS, ids=[f'{c}-{n}-{d.__name__}' for c, n, d in CAS])
def test_e23_03_pixels_identiques(tmp_path, cle, nc, dtype):
    a = fabrique.hasard(61, 83, nc, dtype)
    if nc in (2, 4):
        a[:30, :, -1] = 0    # la couleur sous un alpha nul est gardée
    sortie = copier(source_png(tmp_path, a), f'c.{cle}')
    lu = lu_ailleurs(sortie)
    assert lu.dtype == dtype and np.array_equal(lu, a)
    assert np.array_equal(fichier.charger(sortie).valeurs, a)


@pytest.mark.parametrize('cle', SANS_PERTE)
@pytest.mark.parametrize('forme', [(1, 1), (1, 16383), (16383, 1)], ids=['point', 'large', 'haute'])
def test_e23_03_dimensions_extremes(tmp_path, cle, forme):
    a = fabrique.hasard(*forme, 3)
    assert np.array_equal(lu_ailleurs(copier(source_png(tmp_path, a), f'c.{cle}')), a)


def test_e23_03_webp_alpha_tout_opaque(tmp_path):
    a = fabrique.hasard(20, 30, 4)
    a[:, :, 3] = 255
    source = source_png(tmp_path, a)
    for k, avec in enumerate((False, True)):
        if avec:    # avec profil : conteneur étendu
            source.write_bytes(fabrique._iccp(imagecodecs.png_encode(a), fabrique.profil('adobe')))
        sortie = copier(source, f'c{k}.webp')
        assert np.array_equal(lu_ailleurs(sortie), a)


@pytest.mark.parametrize('cle', ['jxl', 'jp2', 'tif'])
def test_e23_03_alpha_associe_garde(ecrire, cle):
    a = fabrique.hasard(40, 50, 4, np.uint16)
    a[:, :, :3] = np.minimum(a[:, :, :3], a[:, :, 3:])
    source = ecrire('a.tif', a, extrasamples=['assocalpha'])
    image = fichier.charger(copier(source, f'c.{cle}'))
    assert image.premul and np.array_equal(image.valeurs, a)


# E23.4 : ce qu'un format ne peut porter
def test_e23_04_refus(ecrire, tmp_path):
    def refus(a, cle, cause, **options):
        source = ecrire(f'{len(list(tmp_path.iterdir()))}.tif', a, **options)
        avant = fichiers_de(tmp_path)
        assert formats_copie.empeche(cle, fichier.charger(source), DROIT) == cause
        with pytest.raises(copie.Echec) as e:
            copier(source, f'c.{cle}')
        assert str(e.value) == cause and fichiers_de(tmp_path) == avant

    associe = {'extrasamples': ['assocalpha']}
    refus(fabrique.hasard(9, 9, 1), 'webp', textes.FORMAT_GRIS)
    refus(fabrique.hasard(9, 9, 2), 'webp', textes.FORMAT_GRIS)
    refus(fabrique.hasard(9, 9, 4), 'jpg', textes.FORMAT_ALPHA)
    refus(fabrique.hasard(9, 9, 2), 'jpg', textes.FORMAT_ALPHA)
    refus(fabrique.hasard(9, 9, 4), 'png', textes.FORMAT_ASSOCIE, **associe)
    refus(fabrique.hasard(9, 9, 4), 'webp', textes.FORMAT_ASSOCIE, **associe)
    refus(fabrique.hasard(2, 16384, 3), 'webp', textes.FORMAT_COTE.format(16383))
    for cle in (*SANS_PERTE, 'jpg'):
        refus(fabrique.hasard(9, 9, 1), cle, textes.FORMAT_INVERSE, photometric='miniswhite')
        refus(np.random.default_rng(0).random((9, 9), np.float32), cle, textes.FORMAT_ORIGINE)


def test_e23_04_limites_de_cote(ecrire):
    image = fichier.charger(ecrire('a.tif', fabrique.hasard(9, 9)))
    for cle, cote in (('png', 1_000_000), ('jpg', 65500), ('webp', 16383)):
        image.taille = (cote, 9)
        assert formats_copie.empeche(cle, image, DROIT) == ''
        image.taille = (cote + 1, 9)
        assert formats_copie.empeche(cle, image, DROIT) == textes.FORMAT_COTE.format(cote)


def test_e23_04_gris_inverse_et_tons(ecrire):
    """Tons recalculés : l'image est écrite à l'endroit, les autres formats la portent."""
    a = fabrique.hasard(20, 30, 1)
    source = ecrire('a.tif', a, photometric='miniswhite')
    sortie = copier(source, 'c.png', reglages=rendu.Reglages(negatif=True))
    tif = copier(source, 'c.tif', reglages=rendu.Reglages(negatif=True))
    assert np.array_equal(lu_ailleurs(sortie)[:, :, 0], tifffile.imread(tif))


# E23.6 : tons et profondeur
@pytest.mark.parametrize('cle', ['png', 'jxl', 'jp2'])
def test_e23_06_tons_en_16_bits(ecrire, cle):
    source = ecrire('a.tif', fabrique.hasard(40, 60))
    reglages = rendu.Reglages(exposition=.7, contraste=30)
    temoin = tifffile.imread(copier(source, 't.tif', reglages=reglages))
    lu = lu_ailleurs(copier(source, f'c.{cle}', reglages=reglages))
    assert lu.dtype == np.uint16 and np.array_equal(lu, temoin)


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e23_06_tons_en_8_bits_arrondis_une_fois(ecrire, dtype):
    """Négatif et exposition d'un fichier sRGB, contre la valeur exacte en numpy."""
    a = fabrique.hasard(256, 256, 3, dtype)
    source = ecrire('a.tif', a)
    lu = lu_ailleurs(copier(source, 'c.webp', reglages=rendu.Reglages(negatif=True, exposition=-.5)))
    lin = reference.lineaire(a.astype(float), 'srgb', np.iinfo(dtype).max)
    negatif = 1 - reference._srgb_inv(lin)
    exact = reference._srgb_inv(np.clip(reference._srgb(negatif) * 2 ** -.5, 0, 1)) * 255
    assert lu.dtype == np.uint8 and np.abs(lu - exact).max() <= .5 + 1e-3


def test_e23_06_reduction_de_16_bits(ecrire):
    a = np.arange(65536, dtype=np.uint16).reshape(256, 256)
    a = np.dstack([a, a.T, a[::-1]])
    lu = lu_ailleurs(copier(ecrire('a.tif', a), 'c.webp'))
    assert np.array_equal(lu, np.floor(a / 257 + .5).astype(np.uint8))


# E23.5 : JPEG
def test_e23_05_jpeg(ecrire):
    profil = fabrique.profil('adobe')
    source = ecrire('a.tif', fabrique.hasard(120, 160), icc_=profil)
    fines, grosses = copier(source, 'fin.jpg'), copier(source, 'gros.jpg', qualite=40)
    with Image.open(fines) as im:
        assert im.size == (160, 120) and im.mode == 'RGB' and im.info['icc_profile'] == profil
        assert [c[1:3] for c in im.layer] == [(1, 1)] * 3    # couleur non sous-échantillonnée
        temoin = io.BytesIO()
        Image.fromarray(tifffile.imread(source)).save(temoin, 'JPEG', quality=95, subsampling=0)
        assert im.quantization == Image.open(temoin).quantization
    assert grosses.stat().st_size < fines.stat().st_size
    assert formats_copie.QUALITE == 95


def test_e23_05_jpeg_gris(ecrire):
    source = ecrire('a.tif', fabrique.hasard(33, 47, 1), icc_=gris_icc())
    with Image.open(copier(source, 'c.jpg')) as im:
        assert im.size == (47, 33) and im.mode == 'L' and im.info['icc_profile'] == gris_icc()


# E23.7 : JPEG vers JPEG sans recompression
def apres_sos(octets):
    """Données compressées : de SOS à la fin."""
    i = 2
    while octets[i + 1] != 0xda:
        i += 2 + int.from_bytes(octets[i + 2:i + 4], 'big')
    return octets[i:]


def exif_brut(ordre, orientation, miniature=False):
    """Bloc EXIF dans le boutisme demandé, avec ou sans balise d'orientation."""
    entrees = [(271, 2, 7, b'Marque\0')]
    if orientation:
        entrees.append((274, 3, 1, struct.pack(ordre + 'H', orientation) + b'\0\0'))
    entrees.sort()
    dehors, table, donnees = 8 + 2 + 12 * len(entrees) + 4, b'', b''
    for b, genre, n, v in entrees:
        if len(v) > 4:
            champ = struct.pack(ordre + 'I', dehors + len(donnees))
            donnees += v + b'\0' * (len(v) % 2)
        else:
            champ = v.ljust(4, b'\0')
        table += struct.pack(ordre + 'HHI', b, genre, n) + champ
    suivant = 0
    if miniature:
        suivant = dehors + len(donnees)
        donnees += struct.pack(ordre + 'HHHIH2xI', 1, 274, 3, 1, orientation or 1, 0)
    tete = (b'II*\0' if ordre == '<' else b'MM\0*') + struct.pack(ordre + 'I', 8)
    return tete + struct.pack(ordre + 'H', len(entrees)) + table + struct.pack(ordre + 'I', suivant) + donnees


def jpeg_avec(chemin, *segments):
    """JPEG 24 x 16 non carré, avec des APP1."""
    tampon = io.BytesIO()
    Image.fromarray(fabrique.hasard(16, 24)).save(tampon, 'JPEG', quality=80)
    d = tampon.getvalue()
    apres = 4 + int.from_bytes(d[4:6], 'big')
    ajouts = b''.join(b'\xff\xe1' + struct.pack('>H', len(s) + 2) + s for s in segments)
    chemin.write_bytes(d[:apres] + ajouts + d[apres:])
    return chemin


XMP = (b'http://ns.adobe.com/xap/1.0/\0<x:xmpmeta xmlns:x="adobe:ns:meta/">'
       b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
       b'xmlns:tiff="http://ns.adobe.com/tiff/1.0/" tiff:Orientation="%d"/></rdf:RDF></x:xmpmeta>')
GENRES = ['petit', 'gros', 'sans_balise', 'sans_exif', 'xmp', 'xmp_seul', 'miniature']


def source_jpeg(chemin, genre, orientation):
    if genre in ('petit', 'gros'):
        segments = [b'Exif\0\0' + exif_brut('<' if genre == 'petit' else '>', orientation)]
    elif genre == 'sans_balise':
        segments = [b'Exif\0\0' + exif_brut('>', 0)]
    elif genre == 'sans_exif':
        segments = []
    elif genre == 'xmp':
        segments = [b'Exif\0\0' + exif_brut('<', orientation), XMP % orientation]
    elif genre == 'xmp_seul':
        segments = [XMP % orientation]
    else:
        segments = [b'Exif\0\0' + exif_brut('<', orientation, True)]
    return jpeg_avec(chemin, *segments)


def debout(chemin):
    with Image.open(chemin) as im:
        return np.array(ImageOps.exif_transpose(im))


@pytest.mark.parametrize('genre', GENRES)
def test_e23_07_orientations_et_poses(tmp_path, genre):
    voulus, depart = {}, ((0,) if genre in ('sans_balise', 'sans_exif') else range(1, 9))
    for orientation in depart:
        source = source_jpeg(tmp_path / f'{orientation}.jpg', genre, orientation)
        octets, image = source.read_bytes(), fichier.charger(source)
        avant = debout(source)
        assert np.array_equal(image.valeurs, avant)
        for k, pose in enumerate(POSES):
            sortie = tmp_path / f'{orientation}_{k}.jpg'
            copie.enregistrer(image, sortie, pose)
            neuf = sortie.read_bytes()
            assert apres_sos(neuf) == apres_sos(octets)
            attendu = poser(avant, pose)
            assert np.array_equal(debout(sortie), attendu), (genre, orientation, k)
            assert np.array_equal(fichier.charger(sortie).valeurs, attendu), (genre, orientation, k)
            if pose == DROIT:
                assert neuf == octets
            voulus[sortie] = fichier.charger(sortie).orientation
        assert source.read_bytes() == octets
    if EXIFTOOL:
        lus = subprocess.run([EXIFTOOL, '-j', '-n', '-G1', '-Orientation', *map(str, voulus)], capture_output=True,
                             text=True, check=True)
        for vu in json.loads(lus.stdout):
            attendu = next(o for c, o in voulus.items() if str(c) == vu['SourceFile'])
            orientations = {v for cle, v in vu.items() if cle.endswith('Orientation')}
            assert orientations <= {attendu} and (orientations or attendu == 1), (vu, attendu)


def jpeg_renseigne(chemin, profil):
    exif = Image.Exif()
    exif.update({271: 'Marque', 306: '2024:05:01 10:11:12', 315: 'Auteur', 33432: 'Droits', 274: 6})
    exif.get_ifd(0x8769).update({36867: '2024:05:01 10:11:12', 34855: 100, 37500: b'note' * 9})
    exif.get_ifd(0x8825).update({1: 'N', 2: (48.0, 51.0, 30.0)})
    Image.fromarray(fabrique.hasard(60, 80)).save(chemin, exif=exif, icc_profile=profil, dpi=(300, 200),
                                                  xmp=XMP.split(b'\0', 1)[1] % 6)
    iim = b'\x1c\x02\x78\x00\x07legende'
    bloc = b'Photoshop 3.0\0' + b'8BIM\x04\x04\0\0' + struct.pack('>I', len(iim)) + iim + b'\0' * (len(iim) % 2)
    d = chemin.read_bytes()
    apres = 4 + int.from_bytes(d[4:6], 'big')
    chemin.write_bytes(d[:apres] + b'\xff\xed' + struct.pack('>H', len(bloc) + 2) + bloc + d[apres:])
    return chemin


def test_e23_07_metadonnees_conservees(tmp_path):
    source = jpeg_renseigne(tmp_path / 'a.jpg', fabrique.profil('adobe'))
    sortie = copier(source, 'c.jpg', DROITE)
    neuf, octets = sortie.read_bytes(), source.read_bytes()
    assert len(neuf) == len(octets) and sum(x != y for x, y in zip(neuf, octets, strict=True)) <= 2
    lu = balises.lire(sortie)
    assert lu.icc == fabrique.profil('adobe') and 37500 in lu.exif and 33723 in lu.principal


def test_e23_07_recompresse_avec_cadre_ou_tons(tmp_path):
    source = jpeg_renseigne(tmp_path / 'a.jpg', None)
    image = fichier.charger(source)
    for nom, options in (('r.jpg', {'cadre': cadre.Cadre(0, 0, 30, 20)}),
                         ('t.jpg', {'reglages': rendu.Reglages(negatif=True)})):
        copie.enregistrer(image, tmp_path / nom, **options)
        assert apres_sos((tmp_path / nom).read_bytes()) != apres_sos(source.read_bytes())


def test_e23_07_mpo_index_suit(tmp_path):
    a, b = (Image.fromarray(fabrique.hasard(16, 24, graine=g)) for g in (1, 2))
    a.save(tmp_path / 'a.jpg', 'MPO', save_all=True, append_images=[b])
    sortie = copier(tmp_path / 'a.jpg', 'c.jpg', DROITE)
    with Image.open(sortie) as im, Image.open(tmp_path / 'a.jpg') as avant:
        assert im.n_frames == 2 and im.getexif()[274] == 6
        im.seek(1)
        avant.seek(1)
        assert np.array_equal(np.array(im), np.array(avant))


# E23.8 : profil, résolution, métadonnées
@pytest.mark.parametrize('cle', TOUS)
def test_e23_08_metadonnees(tmp_path, cle):
    profil = fabrique.profil('adobe')
    source = jpeg_renseigne(tmp_path / 'a.jpg', profil)
    # cadre : le JPEG est alors lui aussi réécrit
    sortie = copier(source, f'c.{cle}', DROITE, cadre=cadre.Cadre(0, 0, 40, 30))
    image, lu = fichier.charger(sortie), balises.lire(sortie)
    attendu = [271, 306, 315, 33432]
    assert image.orientation == 1 and image.profil.octets == profil and (image.largeur, image.hauteur) == (30, 40)
    assert [lu.principal[b][2].rstrip(b'\0') for b in attendu] == [b'Marque', b'2024:05:01 10:11:12', b'Auteur',
                                                                  b'Droits']
    assert 36867 in lu.exif and 34855 in lu.exif and 37500 not in lu.exif and lu.gps[1][2] == b'N\0'
    assert b'tiff:Orientation="1"' in lu.principal[700][2]
    garde_iptc = cle not in ('png', 'jxl', 'webp')
    assert (33723 in lu.principal) == garde_iptc
    source_ = balises.lire(source)
    perdu = formats_copie.pertes(cle, source_, fichier.charger(source), profil) if cle != 'tif' else []
    assert perdu == ([] if garde_iptc else ['IPTC'])
    # couchée par son orientation puis par la pose : les résolutions reviennent à leur place
    assert [struct.unpack('<II', lu.principal[b][2]) for b in (282, 283)] == [(300, 1), (200, 1)]
    if not EXIFTOOL:
        pytest.skip('exiftool absent')
    vu = tags(sortie, '-all', '-ICC_Profile:all', '-IPTC:all')
    valeurs = {k.split(':', 1)[-1]: v for k, v in vu.items()}
    assert valeurs['Make'] == 'Marque' and valeurs['Artist'] == 'Auteur' and valeurs['ISO'] == 100
    assert valeurs['GPSLatitudeRef'] == 'N'
    assert {v for k, v in vu.items() if k.endswith(':Orientation')} == {1}
    assert any(k.startswith('ICC') for k in vu) or cle == 'jxl'    # profil dans le flux : exiftool ne le lit pas
    assert (valeurs.get('Caption-Abstract') == 'legende') == garde_iptc


@pytest.mark.parametrize('cle', TOUS)
def test_e23_08_profil_et_resolution_relus_ailleurs(ecrire, cle):
    profil = fabrique.profil('rec2020')
    source = ecrire('a.tif', fabrique.hasard(30, 40), icc_=profil, resolution=(300, 200), resolutionunit=2)
    sortie = copier(source, f'c.{cle}')
    assert fichier.charger(sortie).profil.octets == profil
    if cle == 'jxl':    # Pillow ne lit pas JPEG XL : libjxl et les boîtes EXIF
        assert balises.lire(sortie).principal[282]
        if EXIFTOOL:
            assert round(tags(sortie, '-XResolution')['IFD0:XResolution']) == 300
        return
    if EXIFTOOL:
        lu = subprocess.run([EXIFTOOL, '-b', '-ICC_Profile', str(sortie)], capture_output=True, check=True)
        assert lu.stdout == profil
    with Image.open(sortie) as im:
        assert cle == 'jp2' or im.info['icc_profile'] == profil    # Pillow ne rend pas le profil d'un JP2
        im.info.setdefault('icc_profile', profil)
        ImageCms.ImageCmsProfile(io.BytesIO(im.info['icc_profile']))
        if cle == 'webp':
            assert (im.getexif()[282], im.getexif()[283]) == (300, 200)
        else:
            assert [round(float(v)) for v in im.info['dpi']] == [300, 200]


@pytest.mark.parametrize('cle', ['png', 'jxl', 'jp2', 'jpg'])
def test_e23_08_profil_gris(ecrire, cle):
    source = ecrire('a.tif', fabrique.hasard(30, 40, 1), icc_=gris_icc())
    copier(source, f'c.{cle}')
    assert fichier.charger(source.parent / f'c.{cle}').profil.octets == gris_icc()


def test_e23_08_profil_d_un_autre_espace(ecrire):
    """libjxl le refuse : la perte est nommée, pas tue."""
    profil = fabrique.profil('adobe')
    source = ecrire('a.tif', fabrique.hasard(30, 40, 1), icc_=profil)
    image = fichier.charger(source)
    assert formats_copie.pertes('jxl', balises.lire(source), image, profil) == [textes.PROFIL_ICC]
    assert np.array_equal(lu_ailleurs(copier(source, 'c.jxl')), image.valeurs)


def test_e23_08_jpeg_trop_de_metadonnees(tmp_path):
    """EXIF et XMP de plus de 64 Ko : nommés ; profil de plus de 64 Ko : en plusieurs segments."""
    profil = fabrique.profil('adobe')
    profil = struct.pack('>I', len(profil) + 200_000) + profil[4:] + bytes(200_000)
    xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/">' + b' ' * 70_000 + b'</x:xmpmeta>'
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(20, 30), photometric='rgb', iccprofile=profil, description='d' * 70_000,
                     extratags=[(700, 'B', len(xmp), xmp, True)], metadata=None)
    image = fichier.charger(source)
    assert formats_copie.pertes('jpg', balises.lire(source), image, profil) == ['EXIF', 'XMP']
    with Image.open(copier(source, 'c.jpg')) as im:
        assert im.info['icc_profile'] == profil


@pytest.mark.parametrize('cle', TOUS)
def test_e23_08_rognage(tmp_path, cle):
    """Règles de E19.6 : ni dimensions ni miniature de l'image entière."""
    exif = Image.Exif()
    exif.get_ifd(0x8769).update({40962: 80, 40963: 60, 37396: (1, 2, 3, 4), 34855: 100})
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><a xmlns="urn:a" xmlns:tiff="http://ns.adobe.com/tiff/1.0/" '
           b'tiff:ImageWidth="80" tiff:Make="M"/></x:xmpmeta>')
    Image.fromarray(fabrique.hasard(60, 80)).save(tmp_path / 'a.jpg', exif=exif, xmp=xmp)
    lu = balises.lire(copier(tmp_path / 'a.jpg', f'c.{cle}', cadre=cadre.Cadre(1, 2, 30, 20)))
    assert set(lu.exif) == {34855} and b'ImageWidth' not in lu.principal[700][2] and b'Make' in lu.principal[700][2]


def test_e23_08_jp2_relit_ses_boites(tmp_path):
    source = jpeg_renseigne(tmp_path / 'a.jpg', None)
    premiere = copier(source, 'b.jp2')
    seconde = balises.lire(copier(premiere, 'c.tif'))
    assert seconde.principal[271][2] == b'Marque\0' and 33723 in seconde.principal and 36867 in seconde.exif


# E23.9 : garanties du lot 5
@pytest.mark.parametrize('cle', TOUS)
def test_e23_09_rien_ne_reste(tmp_path, monkeypatch, cle):
    source = jpeg_renseigne(tmp_path / 'a.jpg', None)
    image = fichier.charger(source)
    (tmp_path / f'pris.{cle}').write_bytes(b'x')
    avant = fichiers_de(tmp_path)

    def echoue(erreur, **options):
        with pytest.raises(erreur):
            copie.enregistrer(image, tmp_path / f'c.{cle}', **options)
        assert fichiers_de(tmp_path) == avant

    with pytest.raises(copie.Echec, match=textes.NOM_PRIS):
        copie.enregistrer(image, tmp_path / f'PRIS.{cle}')
    annule = threading.Event()
    annule.set()
    echoue(Annule, annule=annule)

    def disque_plein(*_):
        raise OSError(28, 'plein')

    with monkeypatch.context() as m:
        m.setattr(copie.os, 'fsync', disque_plein)
        echoue(copie.Echec)
    # annulation demandée pendant la relecture : rien n'est mis en place
    tard = threading.Event()
    with monkeypatch.context() as m:
        fsync = copie.os.fsync
        m.setattr(copie.os, 'fsync', lambda fd: (tard.set(), fsync(fd)))
        echoue(Annule, annule=tard)
    assert (tmp_path / f'pris.{cle}').read_bytes() == b'x'


@pytest.mark.parametrize('cle', (*SANS_PERTE, 'jpg'))
def test_e23_09_relecture(ecrire, tmp_path, monkeypatch, cle):
    """Un fichier qui ne redonne pas l'image n'est pas mis en place."""
    source = ecrire('a.tif', fabrique.hasard(40, 50))
    ecrire_vrai = formats_copie.ecrire

    def fausse(cle_, f, a, *args):
        return ecrire_vrai(cle_, f, a[:-1] if cle_ == 'jpg' else a ^ 1, *args)

    monkeypatch.setattr(formats_copie, 'ecrire', fausse)
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        copier(source, f'c.{cle}')
    assert fichiers_de(tmp_path) == ['a.tif']


def test_e23_09_relecture_recopie(tmp_path, monkeypatch):
    source = jpeg_renseigne(tmp_path / 'a.jpg', None)
    image = fichier.charger(source)

    def abime(fd):
        import os

        os.ftruncate(fd, 100)

    monkeypatch.setattr(copie.os, 'fsync', abime)
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        copie.enregistrer(image, tmp_path / 'c.jpg')
    assert fichiers_de(tmp_path) == ['a.jpg']


def test_e23_09_memoire_avant_d_encoder(ecrire, monkeypatch):
    from depoli.lecture import memoire

    source = ecrire('a.tif', fabrique.hasard(40, 50))
    image = fichier.charger(source)
    monkeypatch.setattr(memoire.systeme, 'memoire_disponible', lambda: memoire.RESERVE + 1000)
    monkeypatch.setattr(formats_copie, 'ecrire', lambda *_: pytest.fail('encodé'))
    with pytest.raises(copie.Echec):
        copie.enregistrer(image, source.parent / 'c.jxl')


# E23.2 : extension et contenu
def test_e23_02_extension(ecrire, tmp_path):
    source = ecrire('a.tif', fabrique.hasard(20, 30))
    signatures = {'tif': b'II', 'png': b'\x89PNG', 'jxl': b'\xff\x0a', 'jp2': b'\0\0\0\x0cjP', 'webp': b'RIFF',
                  'jpg': b'\xff\xd8\xff'}
    for cle, debut in signatures.items():
        for ext in formats_copie.EXTENSIONS[cle]:
            sortie = copier(source, f'{ext[1:]}{ext.upper()}')
            tete = sortie.read_bytes()[:16]
            assert tete.startswith(debut) or cle == 'jxl' and tete[4:8] == b'JXL '
    avant = fichiers_de(tmp_path)
    for nom in ('x.bmp', 'x', 'x.j2k'):
        with pytest.raises(copie.Echec, match=textes.EXTENSION):
            copier(source, nom)
    assert fichiers_de(tmp_path) == avant
    assert copie.nommer('x.bmp', 'jp2') == ('x.bmp.jp2', 'jp2') and copie.nommer('x.JPEG', 'tif') == ('x.JPEG', 'jpg')
    assert copie.proposer(source, ext='.png') == str(tmp_path / 'a_copie.png')


# E23.10 : ouverture rapide et images hors mémoire
def test_e23_10_rapide_et_hors_memoire(ecrire, monkeypatch):
    source = ecrire('a.tif', fabrique.hasard(3000, 2000), tile=(256, 256), compression='adobe_deflate')
    image = fichier.charger(source, type('B', (threading.Event,), {'budget': 1 << 20})())
    assert isinstance(image, zones.ImageZones)
    for cle in (*SANS_PERTE, 'jpg'):
        with pytest.raises(copie.Echec, match=textes.RAPIDE_TIFF):
            copie.enregistrer(image, source.parent / f'r.{cle}', rapide=True)
    libre = 3000 * 2000    # moins que les 18 Mo de l'image, plus que ceux du cadre
    monkeypatch.setattr(zones.systeme, 'memoire_disponible', lambda: zones.memoire.RESERVE + libre)
    for cle in (*SANS_PERTE, 'jpg'):
        assert formats_copie.empeche(cle, image, DROIT) == textes.FORMAT_GRAND
        with pytest.raises(copie.Echec, match=textes.FORMAT_GRAND):
            copie.enregistrer(image, source.parent / f'c.{cle}')
        assert formats_copie.empeche(cle, image, DROIT, cadre.Cadre(0, 0, 100, 100)) == ''
    assert formats_copie.empeche('tif', image, DROIT) == ''
    sortie = copie.enregistrer(image, source.parent / 'c.png', cadre=cadre.Cadre(10, 20, 100, 50))
    assert np.array_equal(imagecodecs.png_decode((source.parent / 'c.png').read_bytes()),
                          tifffile.imread(source)[20:70, 10:110]), sortie


def test_e23_11_tiff_sans_passer_par_les_autres_formats(ecrire, monkeypatch):
    """La copie TIFF ne lit ni n'écrit rien par le module des autres formats."""
    for nom in ('ecrire', 'exiger', 'pixels', 'recopie', 'verifier_fichier'):
        monkeypatch.setattr(formats_copie, nom, lambda *_a, nom=nom, **_k: pytest.fail(nom))
    a = fabrique.hasard(50, 70, 3, np.uint16)
    assert np.array_equal(lu_ailleurs(copier(ecrire('a.tif', a), 'c.tif')), a)


@pytest.mark.parametrize('cle', (*SANS_PERTE, 'jpg'))
def test_e23_03_rti(ptm, tmp_path, cle):
    """Le rendu d'un RTI s'écrit dans chaque format, comme en TIFF."""
    image = fichier.charger(ptm[0]).eclairer((.5, .2))
    temoin = tifffile.imread(copie.enregistrer(image, tmp_path / 't.tif'))
    lu = lu_ailleurs(tmp_path / copie.enregistrer(image, tmp_path / f'c.{cle}'))
    assert lu.shape == temoin.shape and (cle == 'jpg' or np.array_equal(lu, temoin))


def test_e23_07_xmp_etendu_intact_et_miniature(tmp_path):
    """Le XMP étendu garde son condensat ; la miniature déjà debout le reste."""
    suite = (b'http://ns.adobe.com/xmp/extension/\0' + b'0' * 32 + bytes(8)
             + b'<a xmlns:tiff="http://ns.adobe.com/tiff/1.0/" tiff:Orientation="6"/>')

    def exif(principale, miniature):
        bloc = bytearray(exif_brut('<', principale, True))
        bloc[-8] = miniature    # la valeur de la balise de la miniature, dernière entrée du bloc
        return b'Exif\0\0' + bytes(bloc)

    for miniature, attendue in ((6, 8), (1, 1), (3, 3)):
        source = jpeg_avec(tmp_path / f'{miniature}.jpg', exif(6, miniature), XMP % 6, suite)
        neuf = copier(source, f'c{miniature}.jpg', composer(DROITE, DROITE)).read_bytes()
        assert suite in neuf and XMP % 8 in neuf
        debut = neuf.index(b'Exif\0\0') + 6
        ifd0 = struct.unpack_from('<I', neuf, debut + 4)[0]
        total = struct.unpack_from('<H', neuf, debut + ifd0)[0]
        ifd1 = struct.unpack_from('<I', neuf, debut + ifd0 + 2 + 12 * total)[0]
        assert struct.unpack_from('<H', neuf, debut + ifd1 + 10)[0] == attendue, miniature


@pytest.mark.parametrize('faute', ['orientation', 'donnees'])
def test_e23_09_recopie_relue(tmp_path, monkeypatch, faute):
    """Des octets fidèles à la mémoire mais faux ne sont pas mis en place."""
    source = jpeg_renseigne(tmp_path / 'a.jpg', None)
    image = fichier.charger(source)
    fausse = source.read_bytes() if faute == 'orientation' else b'\xff\xd8\xff\xe0rien'
    monkeypatch.setattr(formats_copie.conteneurs, 'jpeg_tourne', lambda *_: fausse)
    with pytest.raises(copie.Echec, match=textes.VERIFICATION):
        copie.enregistrer(image, tmp_path / 'c.jpg', DROITE)
    assert fichiers_de(tmp_path) == ['a.jpg']
