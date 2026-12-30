"""Lot 24 : enregistrer sur l'original. Tous les fichiers sont fabriqués ici.

La référence est la somme SHA-256 du fichier d'origine : tant qu'il n'a pas été supprimé à la demande, un
exemplaire complet existe sous son nom, sous le nom de garde ou sous le nom `_original`."""
import errno
import hashlib
import io
import os
import shutil
import signal
import struct
import subprocess
import sys
import time

import fabrique
import imagecodecs
import numpy as np
import pytest
import tifffile
from conftest import RACINE
from PIL import Image, ImageCms, PngImagePlugin

from depoli import acceleration, cadre, copie, inventaire, original, remplacement, rendu, systeme, textes
from depoli.lecture import dossier, fichier
from depoli.lecture.erreurs import Annule
from depoli.orientation import DROIT, DROITE, composer

ECRITS = ('tif', 'png', 'jxl', 'jp2', 'webp', 'jpg')
PAS_GARDE = ('provisoire', 'ecrit', 'attributs', 'preuve', 'marque', 'avant_garde', 'garde', 'place', 'controle',
             'nomme')
PAS_SUPPRIME = (*PAS_GARDE[:-1], 'suppression')
TOUS_LES_PAS = [(True, p) for p in PAS_GARDE] + [(False, p) for p in PAS_SUPPRIME]
EXIFTOOL = shutil.which('exiftool')


@pytest.fixture(autouse=True)
def _sans_attente(monkeypatch):
    monkeypatch.setattr(remplacement, 'ATTENTE', 0)
    monkeypatch.setattr(acceleration, 'JEUNE', 0)


def sha(chemin):
    return hashlib.sha256(open(chemin, 'rb').read()).hexdigest()


def noms(dossier_):
    return sorted(os.listdir(dossier_))


def fabriquer(chemin, a=None):
    """Un fichier du format que dit l'extension ; rend ses valeurs telles que Dépoli les lit."""
    a = fabrique.hasard(40, 60) if a is None else a
    ext = chemin.suffix[1:]
    plat = a[:, :, 0] if a.shape[2] == 1 else a
    if ext == 'tif':
        tifffile.imwrite(chemin, plat, photometric='rgb' if a.shape[2] >= 3 else 'minisblack')
    else:
        codeurs = {'png': imagecodecs.png_encode, 'jpg': imagecodecs.jpeg8_encode,
                   'jxl': lambda x: imagecodecs.jpegxl_encode(x, lossless=True),
                   'jp2': lambda x: imagecodecs.jpeg2k_encode(x, level=0, reversible=True, codecformat='jp2'),
                   'webp': lambda x: imagecodecs.webp_encode(x, lossless=True)}
        chemin.write_bytes(codeurs[ext](plat))
    return fichier.charger(chemin).valeurs.copy()


def sur_original(chemin, pose=DROITE, **options):
    return original.enregistrer(fichier.charger(chemin), pose, **options)


def tournee(a):
    return np.rot90(a, -1)


# E24.2
@pytest.mark.parametrize('ext', ECRITS)
def test_e24_02_original_garde_a_cote(tmp_path, ext):
    source = tmp_path / f'a.{ext}'
    a = fabriquer(source)
    empreinte, inode = sha(source), os.stat(source).st_ino
    resultat = sur_original(source)
    garde = tmp_path / f'a_original.{ext}'
    assert resultat.chemin == str(source) and resultat.conserve == str(garde)
    assert noms(tmp_path) == sorted([source.name, garde.name])
    assert sha(garde) == empreinte and os.stat(garde).st_ino == inode    # renommé, jamais réécrit
    lue = fichier.charger(source)
    assert lue.format == fichier.charger(garde).format
    if ext != 'jpg':    # recopie sans recompression : voir E24.6
        assert np.array_equal(lue.valeurs, tournee(a))


def test_e24_02_nom_pris_numerote_a_la_casse_pres(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    (tmp_path / 'A_ORIGINAL.tif').write_bytes(b'autre')
    empreinte = sha(source)
    assert sur_original(source).conserve == str(tmp_path / 'a_original_2.tif')
    assert sur_original(source).conserve == str(tmp_path / 'a_original_3.tif')
    assert sha(tmp_path / 'a_original_2.tif') == empreinte and (tmp_path / 'A_ORIGINAL.tif').read_bytes() == b'autre'


def test_e24_02_nom_pris_entre_temps(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'controle' and
                        (tmp_path / 'a_original.tif').write_bytes(b'venu entre-temps'))
    assert sur_original(source).conserve == str(tmp_path / 'a_original_2.tif')
    assert (tmp_path / 'a_original.tif').read_bytes() == b'venu entre-temps'
    assert sha(tmp_path / 'a_original_2.tif') == empreinte


def test_e24_02_nom_trop_long(tmp_path):
    source = tmp_path / ('a' * 232 + '.tif')    # 236 : `_original` passe, le témoin (22 de plus) ne passe pas
    fabriquer(source)
    empreinte = sha(source)
    with pytest.raises(copie.Echec) as e:
        sur_original(source)
    assert str(e.value) == textes.NOM_TROP_LONG and noms(tmp_path) == [source.name] and sha(source) == empreinte


def test_e24_03_case_decochee_supprime_apres_relecture(tmp_path, monkeypatch):
    source = tmp_path / 'a.png'
    a = fabriquer(source)
    vus = []

    def regarder(pas):
        vus.append((pas, os.path.exists(remplacement.garde_de(str(source)))))

    monkeypatch.setattr(original, 'JALON', regarder)
    assert sur_original(source, garder=False).conserve is None
    assert noms(tmp_path) == ['a.png'] and np.array_equal(fichier.charger(source).valeurs, tournee(a))
    # l'original existe encore après la relecture du fichier en place, et pas après la suppression
    assert dict(vus)['controle'] and not dict(vus)['suppression']


# E24.4
@pytest.mark.parametrize('quoi', ['contenu', 'date', 'droits', 'autre fichier'])
@pytest.mark.parametrize('quand', ['ecrit', 'preuve', 'marque'])
def test_e24_04_original_modifie_entre_temps(tmp_path, monkeypatch, quoi, quand):
    source = tmp_path / 'a.tif'
    fabriquer(source)

    def toucher(pas):
        if pas != quand:
            return
        if quoi == 'contenu':
            with open(source, 'ab') as f:
                f.write(b'x')
        elif quoi == 'date':
            os.utime(source, ns=(1, 1))
        elif quoi == 'droits':
            os.chmod(source, 0o600 if os.stat(source).st_mode & 0o044 else 0o644)
        else:
            (tmp_path / 'n').write_bytes(source.read_bytes())
            os.replace(tmp_path / 'n', source)

    monkeypatch.setattr(original, 'JALON', toucher)
    with pytest.raises(copie.Echec) as e:
        sur_original(source)
    assert str(e.value) == textes.ORIGINAL_CHANGE and noms(tmp_path) == ['a.tif']


def test_e24_04_modifie_depuis_l_ouverture(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    image = fichier.charger(source)
    fabriquer(source, fabrique.hasard(40, 61))
    empreinte = sha(source)
    with pytest.raises(copie.Echec) as e:
        original.enregistrer(image, DROITE)
    assert str(e.value) == textes.ORIGINAL_CHANGE and sha(source) == empreinte and noms(tmp_path) == ['a.tif']


def test_e24_04_date_de_l_ecriture_droits_et_attributs(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    os.chmod(source, 0o640)
    try:
        os.setxattr(source, 'user.note', b'gardee')
    except OSError:
        pytest.skip('pas d’attributs étendus ici')
    acl = shutil.which('setfacl')
    if acl:
        subprocess.run([acl, '-m', 'u:nobody:r', str(source)], check=True)
    attributs = {n: os.getxattr(source, n) for n in os.listxattr(source)}
    mode = os.stat(source).st_mode
    os.utime(source, ns=(10**18, 10**18))
    debut = time.time()
    sur_original(source)
    garde = tmp_path / 'a_original.tif'
    for chemin in (source, garde):
        assert os.stat(chemin).st_mode == mode
        assert {n: os.getxattr(chemin, n) for n in os.listxattr(chemin)} == attributs
    assert os.stat(garde).st_mtime_ns == 10**18
    assert os.stat(source).st_mtime >= debut - 2    # la date dit que le contenu a changé


def test_e24_04_original_jamais_ouvert_en_ecriture(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    inode, ouvrir, fautes = os.stat(source).st_ino, os.open, []

    def espion(chemin, drapeaux, *args, **options):
        fd = ouvrir(chemin, drapeaux, *args, **options)
        if drapeaux & os.O_ACCMODE and os.fstat(fd).st_ino == inode:
            fautes.append(chemin)
        return fd

    monkeypatch.setattr(os, 'open', espion)
    sur_original(source)
    assert not fautes


@pytest.mark.parametrize('pas', ['provisoire', 'ecrit', 'garde', 'place'])
@pytest.mark.parametrize('numero', [errno.ENOSPC, errno.EIO, errno.EACCES])
def test_e24_04_erreur_du_disque(tmp_path, monkeypatch, pas, numero):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)

    def echouer(vu):
        if vu == pas:
            raise OSError(numero, os.strerror(numero))

    monkeypatch.setattr(original, 'JALON', echouer)
    with pytest.raises(copie.Echec) as e:
        sur_original(source)
    assert str(e.value) == copie.cause(OSError(numero, os.strerror(numero)))
    assert noms(tmp_path) == ['a.tif'] and sha(source) == empreinte


def test_e24_04_ouvert_en_ecriture_ailleurs(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)
    with open(source, 'r+b'), pytest.raises(copie.Echec) as e:
        sur_original(source)
    assert str(e.value) == textes.OUVERT_AILLEURS and sha(source) == empreinte and noms(tmp_path) == ['a.tif']


def test_e24_04_annulation_avant_l_echange(tmp_path, monkeypatch):
    import threading

    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte, annule = sha(source), threading.Event()
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'preuve' and annule.set())
    with pytest.raises(Annule):
        sur_original(source, annule=annule)
    assert noms(tmp_path) == ['a.tif'] and sha(source) == empreinte


def test_e24_04_deux_ecritures_sur_le_meme_fichier(tmp_path, monkeypatch):
    """Deux fenêtres : la seconde est refusée tant que la première tient le provisoire."""
    source = tmp_path / 'a.tif'
    fabriquer(source)
    image, refus = fichier.charger(source), []

    def seconde(pas):
        if pas in ('ecrit', 'place') and not refus:
            monkeypatch.setattr(original, 'JALON', lambda p: None)
            with pytest.raises(copie.Echec) as e:
                original.enregistrer(image, DROITE)
            refus.append(str(e.value))
            with pytest.raises((acceleration.Echec, OSError)):
                acceleration.accelerer(source)

    monkeypatch.setattr(original, 'JALON', seconde)
    original.enregistrer(image, DROITE)
    assert refus == [textes.ECRITURE_EN_COURS] and noms(tmp_path) == ['a.tif', 'a_original.tif']


# E24.5
def abimer(chemin):
    with open(chemin, 'r+b') as f:
        f.seek(os.path.getsize(chemin) // 2)
        octet = f.read(1)
        f.seek(-1, 1)
        f.write(bytes([octet[0] ^ 1]))


@pytest.mark.parametrize('ext', ECRITS)
def test_e24_05_fichier_neuf_abime_avant_la_preuve(tmp_path, monkeypatch, ext):
    source = tmp_path / f'a.{ext}'
    fabriquer(source)
    empreinte = sha(source)
    provisoire = remplacement.partiel_de(str(source))
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'attributs' and abimer(provisoire))
    options = {}
    if ext == 'jpg':    # recompressé : un octet changé peut se décoder, un fichier coupé non
        options = {'cadre': cadre.Cadre(1, 1, 30, 20)}
        monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'attributs' and os.truncate(provisoire, 100))
    with pytest.raises(copie.Echec):
        sur_original(source, DROIT, **options)
    assert noms(tmp_path) == [source.name] and sha(source) == empreinte


@pytest.mark.parametrize('garder', [True, False])
def test_e24_05_fichier_en_place_abime(tmp_path, monkeypatch, garder):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)
    monkeypatch.setattr(original, 'JALON', lambda pas: pas == 'place' and abimer(source))
    with pytest.raises(copie.Echec) as e:
        sur_original(source, garder=garder)
    assert str(e.value) == textes.VERIFICATION and noms(tmp_path) == ['a.tif'] and sha(source) == empreinte


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
def test_e24_05_tons_en_16_bits(tmp_path, dtype):
    source = tmp_path / 'a.tif'
    a = fabriquer(source, fabrique.hasard(30, 40, 3, dtype))
    sur_original(source, DROIT, reglages=rendu.Reglages(negatif=True))
    lu = fichier.charger(source).valeurs
    attendu = (np.iinfo(dtype).max - a.astype(int)) * (65535 // np.iinfo(dtype).max)
    assert lu.dtype == np.uint16 and np.abs(lu.astype(int) - attendu).max() <= 40


@pytest.mark.parametrize('ext', ['tif', 'png', 'jxl', 'jp2', 'webp', 'jpg'])
def test_e24_05_rognage(tmp_path, ext):
    source = tmp_path / f'a.{ext}'
    a = fabriquer(source)
    zone = cadre.Cadre(3, 4, 20, 10)
    resultat = sur_original(source, DROIT, cadre=zone)
    lu = fichier.charger(source)
    assert (lu.largeur, lu.hauteur) == (20, 10) and resultat.cadre == zone
    if ext != 'jpg':
        assert np.array_equal(lu.valeurs, a[4:14, 3:23])


def test_e24_05_image_hors_memoire(tmp_path, monkeypatch):
    """Sans écriture par morceaux sur l'original : seul un cadre qui se lit d'un bloc s'écrit."""
    from depoli import systeme
    from depoli.lecture import erreurs, memoire

    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(3000, 2000, 3, np.uint16), photometric='rgb', rowsperstrip=100,
                     compression='deflate')
    attendu = tifffile.imread(source)[10:310, 20:420]
    empreinte = sha(source)
    monkeypatch.setattr(systeme, 'memoire_disponible', lambda: memoire.RESERVE + 30_000_000)
    monkeypatch.setattr(fichier, 'DIRECT', 0)
    with pytest.raises(erreurs.TropGrand) as e:
        fichier.charger(source)
    for options in ({'pose': composer(DROITE, DROITE)}, {'cadre': cadre.Cadre(0, 0, 2000, 2900)}):
        with pytest.raises(copie.Echec) as refus:
            original.enregistrer(e.value.image, **options)
        assert str(refus.value) == textes.FORMAT_GRAND and sha(source) == empreinte and noms(tmp_path) == ['a.tif']
    original.enregistrer(e.value.image, cadre=cadre.Cadre(20, 10, 400, 300))
    with tifffile.TiffFile(source) as tif:
        assert np.array_equal(tif.pages.first.asarray(), attendu) and len(tif.pages.first.pages or ()) == 0


# E24.6
@pytest.mark.parametrize('pose', [DROITE, (-1, 0, 0, 1)])
def test_e24_06_jpeg_tourne_sans_recompression(tmp_path, pose):
    source = tmp_path / 'a.jpg'
    Image.fromarray(fabrique.hasard(40, 64)).save(source, quality=80)
    avant = source.read_bytes()
    sur_original(source, pose)
    apres = source.read_bytes()
    debut = avant.index(b'\xff\xda')
    assert apres[apres.index(b'\xff\xda'):] == avant[debut:]
    with Image.open(source) as im:
        assert im.getexif()[274] in (2, 6)


# E24.7
def test_e24_07_causes_d_apres_l_image(tmp_path):
    def cause(nom, **champs):
        image = fichier.charger(nom)
        for c, v in champs.items():
            setattr(image, c, v)
        return original.empeche(image)

    source = tmp_path / 'a.tif'
    fabriquer(source)
    assert cause(source) == ''
    assert cause(source, apercu_appareil='NEF') == textes.ORIGINAL_BRUT.format('NEF')
    for format_ in ('PSD', 'PSB', 'XCF', 'HEIF', 'AVIF', 'SVS', 'NDPI', 'BMP', 'GIF'):
        assert cause(source, format=format_) == textes.ORIGINAL_FORMAT.format(format_)
    assert cause(source, pages=2) == textes.PLUSIEURS_PAGES
    assert cause(source, profondeur=12) == textes.ORIGINAL_PROFONDEUR.format(12)
    flottants = tmp_path / 'f.tif'
    tifffile.imwrite(flottants, np.random.default_rng(1).random((20, 30), np.float32))
    assert cause(flottants) == textes.ORIGINAL_VALEURS
    faux = tmp_path / 'b.jpg'
    faux.write_bytes(imagecodecs.png_encode(fabrique.hasard(20, 30)))
    assert cause(faux) == textes.ORIGINAL_EXTENSION.format('PNG')
    bmp = tmp_path / 'c.bmp'
    Image.fromarray(fabrique.hasard(20, 30)).save(bmp)
    assert cause(bmp) == textes.ORIGINAL_FORMAT.format('BMP')


def refuse(chemin, cause):
    empreinte, avant = sha(chemin), noms(chemin.parent)
    image = fichier.charger(chemin)
    with pytest.raises(copie.Echec) as e:
        original.enregistrer(image, DROITE)
    assert str(e.value) == cause and noms(chemin.parent) == avant and sha(chemin) == empreinte


def test_e24_07_refus_du_contenu(tmp_path):
    pyramide = tmp_path / 'p.tif'
    with tifffile.TiffWriter(pyramide) as t:
        t.write(fabrique.hasard(64, 64), photometric='rgb', subifds=1)
        t.write(fabrique.hasard(32, 32), photometric='rgb', subfiletype=1)
    refuse(pyramide, textes.PYRAMIDE)
    pages = tmp_path / 'm.tif'
    with tifffile.TiffWriter(pages) as t:
        t.write(fabrique.hasard(20, 20), photometric='rgb')
        t.write(fabrique.hasard(20, 20), photometric='rgb')
    refuse(pages, textes.PLUSIEURS_PAGES)
    palette = tmp_path / 'i.png'
    Image.fromarray(fabrique.hasard(20, 30)).convert('P').save(palette)
    refuse(palette, textes.ORIGINAL_PALETTE)
    transparence = tmp_path / 't.png'
    Image.fromarray(fabrique.hasard(20, 30, 1)[:, :, 0]).save(transparence, transparency=3)
    refuse(transparence, textes.ORIGINAL_TRANSPARENCE)
    anime = tmp_path / 'g.webp'
    images = [Image.fromarray(fabrique.hasard(20, 30, graine=k)) for k in range(2)]
    images[0].save(anime, save_all=True, append_images=images[1:], lossless=True)
    refuse(anime, textes.PLUSIEURS_PAGES)


def test_e24_07_liens_protection_et_disque(tmp_path, monkeypatch):
    from depoli import systeme

    source = tmp_path / 'a.tif'
    fabriquer(source)
    lien = tmp_path / 'lien.tif'
    lien.symlink_to(source)
    refuse(lien, textes.LIEN)
    lien.unlink()
    os.link(source, lien)
    refuse(source, textes.LIENS)
    lien.unlink()
    os.chmod(source, 0o400)
    refuse(source, textes.PROTEGE)
    os.chmod(source, 0o644)
    if os.geteuid():
        os.chmod(tmp_path, 0o500)
        try:
            refuse(source, textes.PROTEGE)
        finally:
            os.chmod(tmp_path, 0o700)
    (tmp_path / 'a.tif.depoli-original').write_bytes(b'reste')
    refuse(source, textes.GARDE_PRESENTE.format('a.tif.depoli-original'))
    (tmp_path / 'a.tif.depoli-original').unlink()
    for genre in ('ntfs', 'exfat', 'vfat', 'nfs4', ''):
        monkeypatch.setattr(systeme, 'genre_disque', lambda chemin, g=genre: g)
        refuse(source, textes.DISQUE)


@pytest.mark.parametrize('genre', ['unspecified', 'assocalpha', 'unassalpha'])
def test_e24_07_canal_supplementaire(tmp_path, genre):
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(20, 30, 4), photometric='rgb', extrasamples=[genre])
    if genre == 'unspecified':
        with pytest.raises(copie.Echec) as e:
            original.examiner(str(source))
        assert str(e.value) == textes.CANAUX_PYRAMIDE
    else:
        original.examiner(str(source))
        sur_original(source)


# E24.8
def test_e24_08_rien_a_enregistrer(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)
    for options in ({}, {'reglages': rendu.NEUTRE}):
        with pytest.raises(copie.Echec) as e:
            sur_original(source, DROIT, **options)
        assert str(e.value) == textes.RIEN_A_ENREGISTRER
    assert noms(tmp_path) == ['a.tif'] and sha(source) == empreinte


# E24.10 : arrêt brutal à chaque pas
def exemplaire(dossier_, empreinte):
    """Noms sous lesquels l'original complet se trouve."""
    return [n for n in noms(dossier_) if not n.startswith('.') and sha(dossier_ / n) == empreinte]


TUER = '''
import os, signal, sys
sys.path.insert(0, {racine!r})
from depoli import acceleration, original, rendu
from depoli.lecture import fichier
from depoli.orientation import DROITE
acceleration.JEUNE = 0
original.JALON = lambda pas: os.kill(os.getpid(), signal.SIGKILL) if pas == {pas!r} else None
original.enregistrer(fichier.charger({source!r}), DROITE, garder={garder})
'''


def arreter(source, pas, garder):
    script = TUER.format(racine=str(RACINE), pas=pas, source=str(source), garder=garder)
    fin = subprocess.run([sys.executable, '-c', script], capture_output=True, text=True, timeout=120)
    assert fin.returncode == -signal.SIGKILL, fin.stderr


def reprendre(source):
    """Ce que Dépoli fait à l'ouverture suivante du dossier, puis « Terminer » s'il est proposé."""
    restes = []
    dossier.lister(str(source), restes)
    gardes = [g for g in restes if g.endswith(remplacement.GARDE)]
    remis, nommes = remplacement.reprendre(gardes)
    for garde in nommes:
        assert original.concerne(garde)
        original.terminer(garde)
    return remis, nommes


@pytest.mark.parametrize('garder,pas', TOUS_LES_PAS, ids=[f'{"garde" if g else "supprime"}-{p}'
                                                         for g, p in TOUS_LES_PAS])
def test_e24_10_arret_brutal(tmp_path, monkeypatch, garder, pas):
    source = tmp_path / 'a.tif'
    a = fabriquer(source)
    empreinte = sha(source)
    arreter(source, pas, garder)
    supprime = pas == 'suppression'
    assert bool(exemplaire(tmp_path, empreinte)) != supprime, noms(tmp_path)
    # le nom porte toujours un fichier complet, sauf entre les deux renommages
    if pas != 'garde':
        assert np.array_equal(fichier.charger(source).valeurs, a if sha(source) == empreinte else tournee(a))
    reprendre(source)
    assert os.path.exists(source) and not os.path.exists(remplacement.garde_de(str(source)))
    if supprime:
        assert np.array_equal(fichier.charger(source).valeurs, tournee(a))
    else:
        ou = exemplaire(tmp_path, empreinte)
        assert ou in (['a.tif'], ['a_original.tif']), noms(tmp_path)
    # plus tard, les provisoires et témoins abandonnés disparaissent
    monkeypatch.setattr(remplacement, 'AGE', 0)
    restes = []
    dossier.lister(str(source), restes)
    remplacement.nettoyer([r for r in restes if not r.endswith(remplacement.GARDE)])
    assert [n for n in noms(tmp_path) if n.startswith('.')] == []


class Coupure(BaseException):
    """Que rien ne rattrape."""


@pytest.mark.parametrize('garder,pas', TOUS_LES_PAS, ids=[f'{"garde" if g else "supprime"}-{p}'
                                                         for g, p in TOUS_LES_PAS])
def test_e24_10_exception_a_chaque_pas(tmp_path, monkeypatch, garder, pas):
    source = tmp_path / 'a.tif'
    a = fabriquer(source)
    empreinte = sha(source)

    def couper(vu):
        if vu == pas:
            raise Coupure

    monkeypatch.setattr(original, 'JALON', couper)
    with pytest.raises(Coupure):
        sur_original(source, garder=garder)
    fait = pas in ('nomme', 'suppression')    # l'échange est fini
    if fait:
        assert np.array_equal(fichier.charger(source).valeurs, tournee(a))
        assert exemplaire(tmp_path, empreinte) == (['a_original.tif'] if garder else [])
    else:
        assert exemplaire(tmp_path, empreinte) == ['a.tif'] and noms(tmp_path) == ['a.tif']


def test_e24_10_ordre_des_pas(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte, garde = sha(source), remplacement.garde_de(str(source))
    etats = {}

    def regarder(pas):
        etats[pas] = (os.path.exists(source) and sha(source) == empreinte, os.path.exists(garde),
                      os.path.exists(tmp_path / 'a_original.tif'), remplacement.marquee(str(source)))

    monkeypatch.setattr(original, 'JALON', regarder)
    sur_original(source)
    assert list(etats) == list(PAS_GARDE)
    assert etats['preuve'] == (True, False, False, False) and etats['marque'] == (True, False, False, True)
    assert etats['garde'] == (False, True, False, True) and etats['controle'] == (False, True, False, True)
    assert etats['nomme'] == (False, False, True, True)
    assert noms(tmp_path) == ['a.tif', 'a_original.tif']


@pytest.mark.parametrize('pas', ['place', 'controle'])
def test_e24_10_terminer_du_lot_17_ne_supprime_pas(tmp_path, pas):
    source = tmp_path / 'a.tif'
    fabriquer(source)
    empreinte = sha(source)
    arreter(source, pas, False)    # case décochée : même là, rien n'est supprimé après un arrêt
    garde = remplacement.garde_de(str(source))
    with pytest.raises(acceleration.Echec):
        acceleration.terminer(garde)
    os.unlink(remplacement.marque_de(str(source)))    # sans témoin non plus, la preuve du lot 17 ne passe pas
    with pytest.raises(acceleration.Echec):
        acceleration.terminer(garde)
    assert sha(garde) == empreinte


def test_e24_10_terminer_garde_marquee_meme_identique(tmp_path):
    """Une garde marquée que la preuve du lot 17 accepterait n'est pas supprimée par lui."""
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.coordonnees(1100, 1400), photometric='rgb')
    vieux = source.read_bytes()
    acceleration.accelerer(source)
    garde = tmp_path / 'a.tif.depoli-original'
    garde.write_bytes(vieux)
    shutil.copystat(source, garde)
    remplacement.marquer(str(source))
    with pytest.raises(acceleration.Echec):
        acceleration.terminer(str(garde))
    assert garde.read_bytes() == vieux
    assert original.terminer(str(garde)) == str(tmp_path / 'a_original.tif')
    assert (tmp_path / 'a_original.tif').read_bytes() == vieux and not remplacement.marquee(str(source))


def test_e24_10_temoin_ancien_retire_par_le_lot_17(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.coordonnees(1100, 1400), photometric='rgb')
    remplacement.marquer(str(source))
    assert acceleration.accelerer(source) is None
    assert noms(tmp_path) == ['a.tif']


@pytest.mark.parametrize('faux', ['taille', 'date', 'nombre de liens'])
def test_e24_10_terminer_numeros_peu_fiables(tmp_path, monkeypatch, faux):
    """Un partage qui rend le même numéro à deux fichiers ne fait rien supprimer."""
    source, garde = tmp_path / 'a.tif', tmp_path / 'a.tif.depoli-original'
    fabriquer(source)
    os.rename(source, garde)
    empreinte = sha(garde)
    a = fabrique.hasard(40, 60 if faux != 'taille' else 61, graine=3)
    fabriquer(source, a)
    remplacement.marquer(str(source))
    etat = os.stat(garde)
    os.utime(source, ns=(etat.st_atime_ns, etat.st_mtime_ns + (faux == 'date')))
    monkeypatch.setattr(os.path, 'samestat', lambda a, b: True)
    if faux != 'nombre de liens':
        monkeypatch.setattr(os, 'lstat', _deux_liens(os.lstat))
    assert original.terminer(str(garde)) == str(tmp_path / 'a_original.tif')
    assert sha(tmp_path / 'a_original.tif') == empreinte and os.path.exists(source)


def _deux_liens(lstat):
    def lire(chemin, *args, **options):
        e = lstat(chemin, *args, **options)
        champs = list(e)
        champs[3] = 2
        return os.stat_result(champs, {'st_mtime_ns': e.st_mtime_ns, 'st_ctime': e.st_ctime})

    return lire


class Arret:
    """Lève Coupure avant ou après le n-ième appel qui change un nom."""

    def __init__(self, monkeypatch, rang, apres, lien):
        self.reste, self.apres = rang, apres
        renommer = systeme.renommer_sans_remplacer

        def refuser(source, destination):
            raise OSError(errno.EPERM, 'pas ici')

        monkeypatch.setattr(systeme, 'renommer_sans_remplacer', refuser if lien else self.couper(renommer))
        monkeypatch.setattr(os, 'link', self.couper(os.link))
        unlink = os.unlink
        monkeypatch.setattr(os, 'unlink', self.couper(
            unlink, lambda c, *a, **k: not os.path.basename(c).startswith('.')))

    def couper(self, vrai, compte=lambda *a, **k: True):
        def appel(*args, **options):
            if not compte(*args, **options):
                return vrai(*args, **options)
            self.reste -= 1
            if self.reste == 0 and not self.apres:
                raise Coupure
            vrai(*args, **options)
            if self.reste == 0:
                raise Coupure

        return appel


@pytest.mark.parametrize('lien', [False, True], ids=['renommage', 'lien'])
@pytest.mark.parametrize('apres', [False, True], ids=['avant', 'apres'])
@pytest.mark.parametrize('rang', [1, 2])
@pytest.mark.parametrize('depart', ['nom libre', 'nom pris'])
def test_e24_10_arret_pendant_la_reprise(tmp_path, depart, rang, apres, lien):
    """`reprendre` puis `terminer`, coupés à chaque renommage, puis relancés."""
    source, garde = tmp_path / 'a.tif', tmp_path / 'a.tif.depoli-original'
    fabriquer(source)
    empreinte = sha(source)
    os.rename(source, garde)
    if depart == 'nom pris':
        fabriquer(source, fabrique.hasard(20, 30, graine=9))
    remplacement.marquer(str(source))
    with pytest.MonkeyPatch.context() as m:
        m.setattr(remplacement, 'ATTENTE', 0)
        Arret(m, rang, apres, lien)
        try:
            reprendre(source)
        except Coupure:
            pass
    assert exemplaire(tmp_path, empreinte), noms(tmp_path)
    reprendre(source)
    ou = exemplaire(tmp_path, empreinte)
    assert os.path.exists(source) and not os.path.lexists(garde) and ou, noms(tmp_path)
    assert all(n == 'a.tif' or n.startswith('a_original') for n in ou)


# E24.11
def test_e24_11_tiff(tmp_path):
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(20, 30), photometric='rgb', metadata=None,
                     extratags=[(33550, 12, 3, (1.0, 1.0, 0.0), True), (42113, 2, 0, '-9999', True),
                                (65000, 2, 0, 'prive', True), (297, 3, 2, (0, 1), True)])
    assert set(inventaire.inventorier(str(source))) == {'GeoTIFF', 'GDAL', textes.PRIVEES, textes.TIFF_AUTRES}
    nu = tmp_path / 'b.tif'
    tifffile.imwrite(nu, fabrique.hasard(20, 30), photometric='rgb')    # description de tifffile : rien à dire
    assert inventaire.inventorier(str(nu)) == []


@pytest.mark.skipif(not EXIFTOOL, reason='exiftool absent')
def test_e24_11_note_du_fabricant_et_vignette(tmp_path):
    source, petite = tmp_path / 'a.jpg', tmp_path / 'v.jpg'
    Image.fromarray(fabrique.hasard(60, 80)).save(source)
    Image.fromarray(fabrique.hasard(12, 16)).save(petite)
    assert inventaire.inventorier(str(source)) == []
    subprocess.run([EXIFTOOL, '-q', '-overwrite_original', '-Artist=x', f'-ThumbnailImage<={petite}', str(source)],
                   check=True)
    assert inventaire.inventorier(str(source)) == [textes.VIGNETTE]


def test_e24_11_jpeg(tmp_path):
    source = tmp_path / 'a.jpg'
    Image.fromarray(fabrique.hasard(20, 30)).save(source, comment=b'bonjour')
    octets = source.read_bytes()

    def segment(marqueur, contenu):
        return struct.pack('>BBH', 0xff, marqueur, len(contenu) + 2) + contenu

    ajout = (segment(0xe1, b'http://ns.adobe.com/xmp/extension/\0' + b'x' * 40)
             + segment(0xe2, b'MPF\0' + bytes(20)) + segment(0xeb, b'JP' + bytes(20)))
    source.write_bytes(octets[:2] + ajout + octets[2:] + b'video')
    assert set(inventaire.inventorier(str(source))) == {textes.XMP_ETENDU, textes.ANNEXES_MPF, textes.COMMENTAIRE,
                                                        textes.SEGMENTS.format('APP11'), textes.APRES_IMAGE}


def test_e24_11_png_webp_jxl(tmp_path):
    source = tmp_path / 'a.png'
    info = PngImagePlugin.PngInfo()
    info.add_text('Comment', 'x')
    info.add_text('Author', 'repris')
    Image.fromarray(fabrique.hasard(20, 30)).save(source, pnginfo=info)
    assert inventaire.inventorier(str(source)) == [textes.TEXTES_PNG.format('Comment')]
    for ext in ('png', 'jxl', 'jp2', 'webp'):
        nu = tmp_path / f'n.{ext}'
        fabriquer(nu)
        assert inventaire.inventorier(str(nu)) == [], ext


def test_e24_11_copie_tiff_inchangee(tmp_path):
    """Nommer ne change rien à ce qui est écrit."""
    source = tmp_path / 'a.tif'
    tifffile.imwrite(source, fabrique.hasard(20, 30), photometric='rgb', extratags=[(65000, 2, 0, 'prive', True)])
    image = fichier.charger(source)
    premiere = open(copie.enregistrer(image, tmp_path / 'c.tif'), 'rb').read()
    inventaire.inventorier(str(source))
    assert open(copie.enregistrer(image, tmp_path / 'd.tif'), 'rb').read() == premiere
    assert 65000 not in tifffile.TiffFile(io.BytesIO(premiere)).pages[0].tags    # nommée à juste titre
    assert textes.PRIVEES in inventaire.inventorier(str(source))


def test_e24_11_profil_conserve(tmp_path):
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    source = tmp_path / 'a.jpg'
    Image.fromarray(fabrique.hasard(20, 30)).save(source, icc_profile=icc)
    assert inventaire.inventorier(str(source)) == []
    sur_original(source, DROIT, cadre=cadre.Cadre(0, 0, 10, 10))
    with Image.open(source) as im:
        assert im.info['icc_profile'] == icc
