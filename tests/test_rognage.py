"""Lot 19, calcul et écriture : cadre, pixels gardés au bit près, métadonnées. Références en numpy seul."""
import io
import os
import shutil
import struct
import subprocess
import threading

import fabrique
import numpy as np
import pytest
import tifffile
from PIL import Image

from depoli import cadre, copie, rendu, systeme, textes
from depoli.cadre import Cadre
from depoli.lecture import elagage, fichier, memoire, segments, zones
from depoli.orientation import DROITE, GAUCHE, MIROIR_H, MIROIR_V
from outils import fichiers_de, lire_tiff

# orientations EXIF, puis poses : (matrice de la pose, son effet en numpy)
EXIF = {1: lambda a: a, 2: np.fliplr, 3: lambda a: a[::-1, ::-1], 4: np.flipud, 5: lambda a: a.swapaxes(0, 1),
        6: lambda a: np.rot90(a, -1), 7: lambda a: a[::-1, ::-1].swapaxes(0, 1), 8: np.rot90}
POSES = {
    (1, 0, 0, 1): lambda a: a, (0, -1, 1, 0): lambda a: np.rot90(a, -1), (-1, 0, 0, -1): lambda a: a[::-1, ::-1],
    (0, 1, -1, 0): np.rot90, (-1, 0, 0, 1): np.fliplr, (1, 0, 0, -1): np.flipud,
    (0, 1, 1, 0): lambda a: a.swapaxes(0, 1), (0, -1, -1, 0): lambda a: a[::-1, ::-1].swapaxes(0, 1),
}
C = Cadre(3, 5, 11, 7)


def coupe(a, c=C):
    return a[c[1]:c[1] + c[3], c[0]:c[0] + c[2]]


def copier(source, nom='c.tif', **options):
    return copie.enregistrer(fichier.charger(source), source.parent / nom, **options)


@pytest.mark.parametrize('pose', POSES)
def test_e19_04_le_cadre_suit_les_memes_pixels(pose):
    """La vue sous la pose : mêmes pixels, et le retour est exact, dimensions paires et impaires."""
    for W, H in ((29, 17), (30, 18), (29, 18)):
        a = np.arange(W * H).reshape(H, W)
        vu = cadre.tourner(C, pose, W, H)
        np.testing.assert_array_equal(coupe(POSES[pose](a), vu), POSES[pose](coupe(a)))
        assert cadre.detourner(vu, pose, W, H) == C


def test_e19_02_trace_deplacement_cotes_saisie():
    W, H = 100, 60
    assert cadre.tracer((10, 20), (4, 8), W, H) == Cadre(4, 8, 7, 13)
    assert cadre.tracer((-5, 200), (500, -3), W, H) == Cadre(0, 0, W, H)
    assert cadre.tracer((7, 7), (7, 7), W, H) == Cadre(7, 7, 1, 1)
    c = Cadre(10, 10, 20, 10)
    assert cadre.deplacer(c, 3, -2, W, H) == Cadre(13, 8, 20, 10)
    assert cadre.deplacer(c, 500, -500, W, H) == Cadre(80, 0, 20, 10)
    assert cadre.tirer(c, 'g', -4, 99, W, H) == Cadre(6, 10, 24, 10)
    assert cadre.tirer(c, 'g', 99, 0, W, H) == Cadre(29, 10, 1, 10)    # 1 pixel au moins
    assert cadre.tirer(c, 'bd', 999, 999, W, H) == Cadre(10, 10, 90, 50)
    assert cadre.tirer(c, 'hg', 999, 999, W, H) == Cadre(29, 19, 1, 1)
    assert cadre.saisir(c, 'x', 90, W, H) == Cadre(90, 10, 10, 10)
    assert cadre.saisir(c, 'largeur', 95, W, H) == Cadre(5, 10, 95, 10)
    assert cadre.saisir(c, 'hauteur', 0, W, H) == Cadre(10, 10, 20, 1)
    assert cadre.saisir(c, 'y', 999, W, H) == Cadre(10, 59, 20, 1)


def test_e19_02_ce_que_vise_le_pointeur():
    r = (100, 100, 300, 200)
    for point, attendu in (((100, 150), 'g'), ((305, 150), 'd'), ((200, 94), 'h'), ((200, 196), 'b'),
                           ((98, 98), 'hg'), ((302, 202), 'bd'), ((303, 99), 'hd'), ((99, 201), 'bg'),
                           ((200, 150), 'dedans'), ((90, 150), None), ((200, 210), None)):
        assert cadre.viser(r, point, 7) == attendu, point
    petit = (100, 100, 108, 108)    # un petit cadre garde un intérieur
    assert cadre.viser(petit, (104, 104), 7) == 'dedans' and cadre.viser(petit, (99, 104), 7) == 'g'


@pytest.mark.parametrize('dtype,nc', [(np.uint16, 3), (np.uint8, 1), (np.uint16, 4)])
def test_e19_06_tiff_au_bit_pres_profil_et_resolution(ecrire, tmp_path, dtype, nc):
    a = fabrique.hasard(60, 90, nc, dtype)
    profil = fabrique.profil('adobe') if nc > 1 else None
    source = ecrire('a.tif', a, icc_=profil, resolution=(300, 200), resolutionunit=2, byteorder='>')
    lu, balises_ = lire_tiff(copier(source, cadre=C))
    attendu = coupe(a[..., 0] if nc == 1 else a)
    np.testing.assert_array_equal(lu, attendu)
    assert lu.dtype == dtype and balises_.valueof(34675) == profil and balises_.valueof(274) == 1
    assert (balises_.valueof(282), balises_.valueof(283), balises_.valueof(296)) == ((300, 1), (200, 1), 2)


@pytest.mark.parametrize('orientation', range(1, 9))
@pytest.mark.parametrize('ext', ['jpg', 'tif', 'png'])
def test_e19_01_orientation_exif_puis_pose(ecrire, tmp_path, orientation, ext):
    """Le cadre compte dans l'image debout ; la pose vient après."""
    a = fabrique.hasard(17, 29)
    source = ecrire(f'a.{ext}', a, orientation=orientation)
    if ext == 'jpg':
        a = np.array(Image.open(source))    # ce que le décodeur rend, sans orientation
    debout = EXIF[orientation](a)
    np.testing.assert_array_equal(lire_tiff(copier(source, cadre=C))[0], coupe(debout))
    for k, (pose, geste) in enumerate(POSES.items()):
        lu = lire_tiff(copier(source, f'{k}.tif', pose=pose, cadre=C))[0]
        np.testing.assert_array_equal(lu, geste(coupe(debout)))


@pytest.mark.parametrize('mauvais', [(0, 0, 0, 1), (-1, 0, 5, 5), (20, 0, 10, 5), (0, 16, 5, 2)])
def test_e19_01_cadre_hors_de_l_image_refuse(ecrire, tmp_path, mauvais):
    source = ecrire('a.tif', fabrique.hasard(17, 29))
    with pytest.raises(copie.Echec, match=textes.ROGNAGE_HORS):
        copier(source, cadre=mauvais)
    assert fichiers_de(tmp_path) == ['a.tif']


def test_e19_05_nom_propose(tmp_path):
    source = tmp_path / 'vue.jpg'
    assert copie.proposer(source, textes.NOM_ROGNAGE) == str(tmp_path / 'vue_rognage.tif')
    (tmp_path / 'vue_rognage.tif').touch()
    assert copie.proposer(source, textes.NOM_ROGNAGE) == str(tmp_path / 'vue_rognage_2.tif')
    assert copie.proposer(source) == str(tmp_path / 'vue_copie.tif')


# métadonnées : un fichier qui porte tout ce qui dit la taille de l'image, ou la montre
MINIATURES = {nom: f'MINIATURE-{nom}-'.encode() * 4 for nom in
              ('xmp', 'iptc', 'photoshop', 'ifd1', 'remplissage', 'note', 'gimage')}


def _xmp():
    return ('''<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:tiff="http://ns.adobe.com/tiff/1.0/" xmlns:exif="http://ns.adobe.com/exif/1.0/"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xmp="http://ns.adobe.com/xap/1.0/"
 xmlns:xmpGImg="http://ns.adobe.com/xap/1.0/g/img/" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
 xmlns:GImage="http://ns.google.com/photos/1.0/image/"
 xmlns:mwg-rs="http://www.metadataworkinggroup.com/schemas/regions/"
 xmlns:stDim="http://ns.adobe.com/xap/1.0/sType/Dimensions#"
 tiff:ImageWidth="7777" tiff:Orientation="6" exif:PixelXDimension="7777" crs:CropTop="0.1" crs:Exposure="+1"
 GImage:Data="''' + MINIATURES['gimage'].decode() + '''">
<tiff:ImageLength>6666</tiff:ImageLength><exif:PixelYDimension>6666</exif:PixelYDimension>
<dc:subject><rdf:Bag><rdf:li>monnaie</rdf:li></rdf:Bag></dc:subject>
<dc:creator><rdf:Seq><rdf:li>Auteur d'essai é</rdf:li></rdf:Seq></dc:creator>
<xmp:Thumbnails><rdf:Alt><rdf:li rdf:parseType="Resource"><xmpGImg:width>256</xmpGImg:width>
<xmpGImg:image>''' + MINIATURES['xmp'].decode() + '''</xmpGImg:image></rdf:li></rdf:Alt></xmp:Thumbnails>
<mwg-rs:Regions rdf:parseType="Resource"><mwg-rs:AppliedToDimensions stDim:w="7777" stDim:h="6666"/></mwg-rs:Regions>
</rdf:Description></rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>''').encode()


def _iptc(enregistrement, numero, octets):
    return bytes((0x1c, enregistrement, numero)) + struct.pack('>H', len(octets)) + octets


IPTC = (_iptc(2, 80, b'Auteur IPTC') + _iptc(2, 202, MINIATURES['iptc']) + _iptc(3, 20, b'\x1e\x61')
        + _iptc(2, 120, b'Legende gardee'))


def _ressource(numero, octets):
    return b'8BIM' + struct.pack('>HHI', numero, 0, len(octets)) + octets + b'\0' * (len(octets) % 2)


PHOTOSHOP = _ressource(0x040c, MINIATURES['photoshop']) + _ressource(0x0404, IPTC)


def _ifd(entrees, position, suivant=0):
    """Répertoire TIFF petit-boutiste écrit à `position` : [(balise, type, nombre, octets)]."""
    dehors = position + 2 + 12 * len(entrees) + 4
    table, donnees = b'', b''
    for balise, genre, nombre, valeur in sorted(entrees):
        if len(valeur) > 4:
            champ = struct.pack('<I', dehors + len(donnees))
            donnees += valeur + b'\0' * (len(valeur) % 2)
        else:
            champ = valeur.ljust(4, b'\0')
        table += struct.pack('<HHI', balise, genre, nombre) + champ
    return struct.pack('<H', len(entrees)) + table + struct.pack('<I', suivant) + donnees


def _long(v):
    return struct.pack('<I', v)


def _exif_entrees():
    return [(36867, 2, 20, b'2020:01:02 03:04:05\0'), (37396, 3, 2, struct.pack('<HH', 7000, 6000)),
            (37500, 7, len(MINIATURES['note']), MINIATURES['note']), (40962, 4, 1, _long(7777)),
            (40963, 4, 1, _long(6666)), (41492, 3, 2, struct.pack('<HH', 7000, 6000)),
            (59932, 7, len(MINIATURES['remplissage']), MINIATURES['remplissage'])]


def tiff_bavard(chemin, a):
    """TIFF 8 bits RVB écrit octet par octet, avec EXIF, XMP, IPTC, bloc Photoshop et miniature en IFD réduite."""
    h, w, _ = a.shape
    corps = bytearray(b'II*\0\0\0\0\0')

    def ajouter(octets):
        if len(corps) % 2:
            corps.append(0)
        position = len(corps)
        corps.extend(octets)
        return position

    pixels = ajouter(a.tobytes())
    mini = ajouter(MINIATURES['ifd1'])
    exif = len(corps) + len(corps) % 2
    ajouter(_ifd(_exif_entrees(), exif))
    ifd1 = len(corps) + len(corps) % 2
    ajouter(_ifd([(513, 4, 1, _long(mini)), (514, 4, 1, _long(len(MINIATURES['ifd1'])))], ifd1))
    ifd0 = len(corps) + len(corps) % 2
    xmp = _xmp()
    ajouter(_ifd([
        (256, 4, 1, _long(w)), (257, 4, 1, _long(h)), (258, 3, 3, struct.pack('<3H', 8, 8, 8)),
        (259, 3, 1, struct.pack('<H', 1)), (262, 3, 1, struct.pack('<H', 2)), (273, 4, 1, _long(pixels)),
        (277, 3, 1, struct.pack('<H', 3)), (278, 4, 1, _long(h)), (279, 4, 1, _long(a.nbytes)),
        (315, 2, 7, b'Auteur\0'), (700, 1, len(xmp), xmp), (33723, 7, len(IPTC), IPTC),
        (34377, 1, len(PHOTOSHOP), PHOTOSHOP), (34665, 4, 1, _long(exif))], ifd0, ifd1))
    corps[4:8] = _long(ifd0)
    chemin.write_bytes(corps)


def jpeg_bavard(chemin, a):
    """JPEG avec EXIF (IFD1 : miniature), XMP et bloc Photoshop (IPTC et miniature)."""
    flux = io.BytesIO()
    Image.fromarray(a).save(flux, 'jpeg', quality=100, subsampling=0)
    exif = bytearray(b'II*\0' + _long(8))
    place_exif = 8 + 2 + 12 + 4
    bloc_exif = _ifd(_exif_entrees(), place_exif)
    ifd1 = place_exif + len(bloc_exif) + len(bloc_exif) % 2
    mini = ifd1 + 2 + 24 + 4
    exif += _ifd([(34665, 4, 1, _long(place_exif))], 8, ifd1) + bloc_exif + b'\0' * (len(bloc_exif) % 2)
    exif += _ifd([(513, 4, 1, _long(mini)), (514, 4, 1, _long(len(MINIATURES['ifd1'])))], ifd1)
    exif += MINIATURES['ifd1']

    def app(marque, octets):
        return bytes((0xff, marque)) + struct.pack('>H', len(octets) + 2) + octets

    segments_ = (app(0xe1, b'Exif\0\0' + bytes(exif)) + app(0xe1, b'http://ns.adobe.com/xap/1.0/\0' + _xmp())
                 + app(0xed, b'Photoshop 3.0\0' + PHOTOSHOP))
    brut = flux.getvalue()
    chemin.write_bytes(brut[:2] + segments_ + brut[2:])


@pytest.mark.parametrize('ecrivain', [tiff_bavard, jpeg_bavard], ids=['tif', 'jpg'])
@pytest.mark.parametrize('rapide', [False, True])
def test_e19_06_ni_dimensions_fausses_ni_miniature(tmp_path, ecrivain, rapide):
    a = fabrique.hasard(40, 56)
    source = tmp_path / ('a.tif' if ecrivain is tiff_bavard else 'a.jpg')
    ecrivain(source, a)
    avant = source.read_bytes()
    assert all(m in avant for n, m in MINIATURES.items() if n != 'ifd1' or ecrivain)    # la source les porte

    entiere = copier(source, 'entiere.tif', rapide=rapide)
    sortie = copier(source, 'rognee.tif', cadre=C, rapide=rapide)
    octets = open(sortie, 'rb').read()
    for nom, miniature in MINIATURES.items():
        assert miniature not in octets, nom
    for reste in (b'7777', b'6666', b'PixelXDimension', b'ImageWidth', b'Thumbnails', b'CropTop', b'Regions'):
        assert reste not in octets, reste
    with tifffile.TiffFile(sortie) as t:
        balises_ = t.pages.first.tags
        exif = balises_.valueof(34665)
        assert set(exif) == {'DateTimeOriginal'}
        xmp = bytes(balises_.valueof(700))
        iptc = bytes(balises_.valueof(33723))
        assert 34377 not in balises_
    # le reste est gardé
    assert 'Auteur d\'essai é'.encode() in xmp and b'monnaie' in xmp and b'crs:Exposure="+1"' in xmp
    assert b'tiff:Orientation="1"' in xmp and xmp.startswith(b'<?xpacket begin=')
    assert iptc.rstrip(b'\0') == _iptc(2, 80, b'Auteur IPTC') + _iptc(2, 120, b'Legende gardee')
    # E19.9 : sans cadre, les métadonnées reprises sont celles d'avant
    with tifffile.TiffFile(entiere) as t:
        assert bytes(t.pages.first.tags.valueof(33723)).rstrip(b'\0') == IPTC
        assert b'Thumbnails' in bytes(t.pages.first.tags.valueof(700))
    assert source.read_bytes() == avant


@pytest.mark.skipif(shutil.which('exiftool') is None, reason='exiftool absent')
def test_e19_06_relu_par_exiftool(tmp_path):
    source = tmp_path / 'a.tif'
    tiff_bavard(source, fabrique.hasard(40, 56))
    sortie = copier(source, cadre=C)
    lu = subprocess.run(['exiftool', '-a', '-u', '-G1', '-s', sortie], check=True, capture_output=True,
                        text=True).stdout
    assert '7777' not in lu and '6666' not in lu and 'Thumbnail' not in lu and 'Warning' not in lu, lu
    assert 'Legende gardee' in lu and '2020:01:02' in lu


def test_e19_06_elagage():
    sans = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><a>texte</a></x:xmpmeta>'
    assert elagage.xmp(sans) is sans
    mot_cle = b'<x xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:subject>Subject</dc:subject></x>'
    assert elagage.xmp(mot_cle) is mot_cle
    assert elagage.xmp(b'<x:Thumbnails illisible') is None
    assert elagage.xmp(b'<!DOCTYPE a [<!ENTITY b "c">]><a>Thumbnails</a>') is None
    garde = _iptc(2, 80, b'a') + b'\0\0'
    assert elagage.iptc(garde) is garde
    assert elagage.iptc(b'n\'importe quoi') is None and elagage.iptc(_iptc(2, 80, b'abc')[:-1]) is None


def _attendu_entier(source, nom, **options):
    return lire_tiff(copier(source, nom, **options))[0]


@pytest.mark.parametrize('rapide', [False, True])
@pytest.mark.parametrize('pose', [(1, 0, 0, 1), DROITE, GAUCHE, MIROIR_H, MIROIR_V], ids=str)
@pytest.mark.parametrize('tons', [None, rendu.Reglages(exposition=.7, contraste=30, negatif=True)])
def test_e19_07_comme_rogner_la_copie_entiere(ecrire, tmp_path, monkeypatch, pose, tons, rapide):
    monkeypatch.setattr(copie, 'TUILE', 64)
    c = Cadre(31, 17, 150, 90)
    source = ecrire('a.tif', fabrique.lisse(200, 300), icc_=fabrique.profil('adobe'))
    entier = _attendu_entier(source, 'e.tif', pose=pose, reglages=tons)
    # la pose en numpy : où tombe le cadre dans la copie entière
    masque = np.zeros((200, 300), bool)
    coupe(masque, c)[...] = True
    rangs, colonnes = np.nonzero(POSES[pose](masque))
    attendu = entier[rangs.min():rangs.max() + 1, colonnes.min():colonnes.max() + 1]
    sortie = copier(source, pose=pose, reglages=tons, cadre=c, rapide=rapide)
    np.testing.assert_array_equal(lire_tiff(sortie)[0], attendu)
    if rapide and tons is None:    # les réductions sont celles de la partie gardée
        seule = ecrire('s.tif', coupe(fabrique.lisse(200, 300), c), icc_=fabrique.profil('adobe'))
        reference_ = copier(seule, 'r.tif', pose=pose, rapide=True)
        with tifffile.TiffFile(sortie) as t, tifffile.TiffFile(reference_) as r:
            assert len(t.pages.first.pages) == len(r.pages.first.pages) > 0
            for a, b in zip(t.pages.first.pages, r.pages.first.pages, strict=True):
                np.testing.assert_array_equal(a.asarray(), b.asarray())


DISPOSITIONS = {'tuiles': {'tile': (128, 128), 'compression': 'deflate'},
                'bandes': {'rowsperstrip': 100, 'compression': 'deflate'},
                'une_bande': {}}


@pytest.fixture
def sans_place(monkeypatch):
    """20 Mo libres : une image de 2000 x 3000 en 16 bits (36 Mo) n'y tient pas."""
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 20_000_000)
    monkeypatch.setattr(fichier, 'DIRECT', 0)


def description(source):
    """Ce que reçoit la copie quand le fichier ne s'affiche pas."""
    from depoli.lecture import erreurs
    try:
        return fichier.charger(source)
    except erreurs.TropGrand as e:
        return e.image


@pytest.mark.parametrize('rapide', [False, True])
@pytest.mark.parametrize('orientation', [1, 3, 6])
@pytest.mark.parametrize('disposition', DISPOSITIONS)
def test_e19_08_seul_le_cadre_est_lu(ecrire, tmp_path, monkeypatch, sans_place, disposition, orientation,
                                     rapide):
    a = fabrique.coordonnees(2000, 3000).astype(np.uint16) * 257
    options = dict(DISPOSITIONS[disposition])
    source = ecrire('a.tif', a, orientation=orientation, **options)
    if orientation == 6 and disposition != 'tuiles':
        # sans cadre, ce fichier n'est pas proposé à la copie : quart de tour d'un fichier en bandes
        assert description(source) is None
        with monkeypatch.context() as m:
            m.setattr(zones.HorsMemoire, 'empeche_copie', lambda *_: '')
            image = description(source)
    else:
        image = description(source)
    assert isinstance(image, zones.HorsMemoire)
    c = Cadre(700, 400, 640, 700)
    lues, exiges = [], []
    lire, exiger = segments.Plan.lire, memoire.exiger

    def noter(plan, fd, x0, y0, x1, y1, *reste, **k):
        lues.append((x1 - x0) * (y1 - y0))
        return lire(plan, fd, x0, y0, x1, y1, *reste, **k)

    monkeypatch.setattr(segments.Plan, 'lire', noter)
    monkeypatch.setattr(memoire, 'exiger', lambda n, annule=None: (exiges.append(n), exiger(n, annule)))
    sortie = copie.enregistrer(image, tmp_path / 'c.tif', cadre=c, rapide=rapide)
    monkeypatch.setattr(segments.Plan, 'lire', lire)
    np.testing.assert_array_equal(tifffile.imread(sortie, key=0), coupe(EXIF[orientation](a), c))
    octets = c.largeur * c.hauteur * 6
    assert lues and sum(lues) <= c.largeur * c.hauteur
    assert exiges and max(exiges) <= 3 * octets


def test_e19_08_cadre_trop_grand_refuse(ecrire, tmp_path, sans_place):
    source = ecrire('a.tif', fabrique.coordonnees(2000, 3000).astype(np.uint16), rowsperstrip=100)
    image = description(source)
    assert image.tient((0, 0, 100, 100)) and not image.tient((0, 0, 3000, 2000))
    with pytest.raises(copie.Echec):
        copie.enregistrer(image, tmp_path / 'c.tif', cadre=(0, 0, 3000, 2000))
    assert fichiers_de(tmp_path) == ['a.tif']


def test_e19_08_annulation(ecrire, tmp_path, sans_place):
    source = ecrire('a.tif', fabrique.coordonnees(2000, 3000).astype(np.uint16), tile=(128, 128))
    annule = threading.Event()
    annule.set()
    from depoli.lecture.erreurs import Annule
    with pytest.raises(Annule):
        copie.enregistrer(description(source), tmp_path / 'c.tif', cadre=C, annule=annule)
    assert os.listdir(tmp_path) == ['a.tif']
