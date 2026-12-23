"""Accélérer l'ouverture d'un fichier, sur place (lot 17) : aucune perte, à aucune étape.

Tous les fichiers sont fabriqués ici. La référence est le fichier d'origine : ses octets, ce qu'exiftool en lit,
ses pixels tels que tifffile les décode."""
import errno
import fcntl
import hashlib
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time

import fabrique
import numpy as np
import pytest
import tifffile
from conftest import RACINE
from PIL import ImageCms

from depoli import acceleration, copie, remplacement, systeme, textes
from depoli.lecture import dossier, fichier, formats
from depoli.lecture.erreurs import Annule

ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
NOTE = b'FabriqueMakerNote\0' + bytes(range(256)) * 3
ETAPES = ('provisoire', 'copie', 'niveaux', 'entete', 'attributs', 'preuve', 'avant_garde', 'garde', 'place',
          'controle', 'suppression')
META = ['-Artist=Essai', '-Copyright=droits', '-ExposureTime=1/125', '-FNumber=8', '-UserComment=' + 'x' * len(NOTE),
        '-GPSLatitude=48.5', '-GPSLatitudeRef=N', '-GPSLongitude=2.25', '-GPSLongitudeRef=E', '-XMP:Title=Titre',
        '-IPTC:Keywords=mot', '-IPTC:Caption-Abstract=legende']


@pytest.fixture(autouse=True)
def _sans_attente(monkeypatch):
    monkeypatch.setattr(remplacement, 'ATTENTE', 0)
    monkeypatch.setattr(acceleration, 'JEUNE', 0)


def sha(chemin):
    return hashlib.sha256(open(chemin, 'rb').read()).hexdigest()


def pixels(h=1100, w=1400, canaux=3, type_=np.uint16):
    y, x = np.mgrid[0:h, 0:w]
    bruit = np.random.default_rng(3).integers(0, 40, (h, w, canaux))
    return np.stack([(x // 3 + y // 5 + 60 * k) % 200 for k in range(canaux)], 2).astype(type_) * \
        (257 if type_ == np.uint16 else 1) + bruit.astype(type_)


def note_du_fabricant(chemin, ordre):
    """Le commentaire de la place réservée devient la note du fabricant, avec les octets fabriqués."""
    octets = bytearray(chemin.read_bytes())
    e = '<' if ordre == '<' else '>'
    i = octets.find(struct.pack(e + 'HH', 0x9286, 7))
    assert i > 0
    nombre, position = struct.unpack_from(e + 'II', octets, i + 4)
    struct.pack_into(e + 'HHII', octets, i, 0x927c, 7, len(NOTE), position)
    assert nombre >= len(NOTE)
    octets[position:position + len(NOTE)] = NOTE
    chemin.write_bytes(octets)


def fabriquer(chemin, ordre='<', gros=False, canaux=3, type_=np.uint16, orientation=None, meta=True,
              taille=(1100, 1400), **options):
    a = pixels(*taille, canaux, type_)
    b = a[:, :, 0] if canaux == 1 else a
    options.setdefault('photometric', 'rgb' if canaux >= 3 else 'minisblack')
    if canaux in (2, 4):
        options.setdefault('extrasamples', ['unassalpha'])
    if options.get('planarconfig') == 'separate':
        b = np.moveaxis(b, -1, 0)
    prives = [(65000, 2, 0, 'champ prive inconnu', True), (65001, 7, 64, bytes(range(64)), True),
              (65002, 12, 3, (1.5, -2.25, 1e30), True)]
    if orientation:
        prives.append((274, 3, 1, orientation, True))
    if gros or not meta:    # exiftool n'écrit pas les BigTIFF
        prives += [(700, 1, 20, b'<x:xmpmeta></x:xm>  ', True), (33723, 7, 9, b'\x1c\x02\x05\x00\x04Test', True)]
    tifffile.imwrite(chemin, b, byteorder=ordre, bigtiff=gros, iccprofile=ICC, metadata=None, resolution=(600, 600),
                     extratags=prives, **options)
    if meta and not gros:
        subprocess.run(['exiftool', '-q', '-overwrite_original', *META, str(chemin)], check=True)
        note_du_fabricant(chemin, ordre)
    return a


VARIANTES = {
    'II-lzw-16-rvb': dict(compression='lzw', rowsperstrip=16),
    'MM-deflate-16-rvb-tuiles-o6': dict(ordre='>', compression='zlib', tile=(256, 256), orientation=6),
    'II-brut-8-gris': dict(canaux=1, type_=np.uint8, rowsperstrip=4000),
    'MM-brut-16-gris-alpha': dict(ordre='>', canaux=2),
    'II-deflate-8-rvba': dict(canaux=4, type_=np.uint8, compression='zlib', predictor=True, rowsperstrip=64),
    'II-gros-16-rvb-plans': dict(gros=True, planarconfig='separate'),
    'MM-gros-lzw-8-rvb': dict(ordre='>', gros=True, compression='lzw', type_=np.uint8, tile=(128, 128)),
    'II-blanc-vaut-0': dict(canaux=1, type_=np.uint8, photometric='miniswhite'),
}


def exif(chemin):
    sortie = subprocess.run(['exiftool', '-a', '-u', '-U', '-G1', '-ee', '-j', '-b', str(chemin)], check=True,
                            capture_output=True, text=True)
    return json.loads(sortie.stdout)[0]


def verifier_neuf(chemin, origine, a):
    """Le fichier neuf contient l'original à sa place, et se lit : pleine définition et pyramide."""
    neuf = chemin.read_bytes()
    gros = origine[2:4] in (b'+\0', b'\0+')
    debut, fin = (8, 16) if gros else (4, 8)
    assert neuf[:debut] == origine[:debut] and neuf[fin:len(origine)] == origine[fin:]
    with tifffile.TiffFile(chemin) as tif:
        page = tif.pages.first
        lue = page.asarray()
        if page.planarconfig == 2:
            lue = np.moveaxis(lue, 0, -1)
        assert np.array_equal(lue.reshape(a.shape), a)
        niveaux = formats.niveaux_fichier(tif)
        assert sorted(niveaux) == [1, 2] and len(tif.pages) == 1
        for m, n in niveaux.items():
            assert n.subfiletype == 1 and n.is_tiled and n.dataoffsets[0] >= len(origine)
            v = n.asarray()
            if n.planarconfig == 2:
                v = np.moveaxis(v, 0, -1)
            v = v.reshape((-(-a.shape[0] >> m), -(-a.shape[1] >> m), a.shape[2]))
            # moyenne en lumière linéaire : proche de la moyenne des codes sur une image douce
            assert abs(v.astype(float).mean() - a.astype(float).mean()) < .03 * np.iinfo(a.dtype).max


@pytest.mark.parametrize('nom', VARIANTES)
def test_e17_01_04_un_seul_fichier_tous_les_octets_d_origine(tmp_path, nom):
    options = dict(VARIANTES[nom])
    source = tmp_path / 'vue é.tif'
    a = fabriquer(source, **options)
    origine, avant = source.read_bytes(), exif(source)
    inode = os.stat(source).st_ino
    assert acceleration.accelerer(source) is None
    assert os.listdir(tmp_path) == ['vue é.tif'] and os.stat(source).st_ino != inode
    verifier_neuf(source, origine, a)
    # outil indépendant : tout ce qu'exiftool lisait se lit encore, à l'identique
    apres = exif(source)
    du_disque = {'System:FileSize', 'System:FileAccessDate', 'System:FileInodeChangeDate'}
    assert {k: v for k, v in avant.items() if k not in du_disque} == {k: apres.get(k) for k in avant
                                                                      if k not in du_disque}
    if not options.get('gros'):
        assert 'MakerNotes' in avant['ExifTool:Warning'] and NOTE in origine    # note présente, non reconnue
        assert avant['GPS:GPSLatitude'] and avant['IPTC:Keywords'] == 'mot'
    # le répertoire d'origine, entrée par entrée
    fd = os.open(source, os.O_RDONLY)
    try:
        neuf = acceleration.tiff_brut.lire(fd, os.fstat(fd).st_size)
    finally:
        os.close(fd)
    vieux = tmp_path / 'origine'
    vieux.write_bytes(origine)
    fd = os.open(vieux, os.O_RDONLY)
    try:
        ancien = acceleration.tiff_brut.lire(fd, len(origine))
    finally:
        os.close(fd)
    assert {b: e for b, e in neuf.entrees.items() if b != 330} == ancien.entrees
    assert list(neuf.entrees) == sorted(neuf.entrees)
    image = fichier.charger(source)
    assert image.orientation == options.get('orientation', 1)


def test_e17_01_depoli_tire_parti_de_la_pyramide(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(1600, 3000), meta=False)
    assert fichier.decrire(str(source))[1] == 'echantillon'
    acceleration.accelerer(source)
    assert fichier.decrire(str(source))[1] == 'pyramide'
    with pytest.raises(copie.Echec, match=textes.DEJA_SUBIFD):
        acceleration.examiner(source)


def test_e17_02_propose_seulement_pour_un_long_tiff_sans_pyramide(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    assert not acceleration.proposable(str(source))    # moins de 256 Mio
    monkeypatch.setattr(fichier, 'LONG', 1 << 20)
    assert acceleration.proposable(str(source))
    autre = tmp_path / 'a.png'
    fabrique.ecrire(autre, fabrique.hasard(900, 900, 3, np.uint16))
    assert not acceleration.proposable(str(autre)) and not acceleration.proposable(str(tmp_path / 'absent.tif'))
    acceleration.accelerer(source)
    assert not acceleration.proposable(str(source))


def test_e17_04_entree_de_type_inconnu_recopiee(tmp_path):
    source = tmp_path / 'a.tif'
    a = fabriquer(source, meta=False)
    octets = bytearray(source.read_bytes())
    i = octets.find(struct.pack('<HH', 65001, 7))
    struct.pack_into('<HHI4s', octets, i, 65001, 99, 7, b'abcd')
    source.write_bytes(octets)
    acceleration.accelerer(source)
    assert struct.pack('<HHI4s', 65001, 99, 7, b'abcd') in source.read_bytes()[len(octets):]
    verifier_neuf(source, bytes(octets), a)


def refuse(chemin, cause, monkeypatch):
    """Refus affiché avant toute écriture : rien ne change dans le dossier, et aucune donnée n'est copiée."""
    monkeypatch.setattr(acceleration, '_copier', lambda *a: pytest.fail('écriture commencée'))
    dossier_ = os.path.dirname(chemin)
    avant = {n: os.lstat(os.path.join(dossier_, n)).st_mtime_ns for n in os.listdir(dossier_)}
    empreinte = sha(chemin)
    with pytest.raises(copie.Echec) as e:
        acceleration.accelerer(chemin)
    assert str(e.value) == cause
    assert {n: os.lstat(os.path.join(dossier_, n)).st_mtime_ns for n in os.listdir(dossier_)} == avant
    assert sha(chemin) == empreinte


def test_e17_05_refus_avant_toute_ecriture(tmp_path, monkeypatch):
    def neuf(nom, **options):
        chemin = tmp_path / nom / 'a.tif'
        chemin.parent.mkdir()
        fabriquer(chemin, meta=False, **options)
        return chemin

    pages = neuf('pages')
    tifffile.imwrite(pages, pixels(900, 900), append=True)
    refuse(pages, textes.PLUSIEURS_PAGES, monkeypatch)
    sous = tmp_path / 'sub.tif'
    with tifffile.TiffWriter(sous) as tif:
        tif.write(pixels(900, 900), subifds=1)
        tif.write(pixels(450, 450), subfiletype=1)
    refuse(sous, textes.DEJA_SUBIFD, monkeypatch)
    source = neuf('liens')
    os.symlink(source, source.parent / 'lien.tif')
    refuse(source.parent / 'lien.tif', textes.LIEN, monkeypatch)
    os.link(source, source.parent / 'dur.tif')
    refuse(source, textes.LIENS, monkeypatch)
    source = neuf('protege')
    source.chmod(0o444)
    refuse(source, textes.PROTEGE, monkeypatch)
    source.chmod(0o644)
    source.parent.chmod(0o555)
    try:
        refuse(source, textes.PROTEGE, monkeypatch)
    finally:
        source.parent.chmod(0o755)
    source = neuf('garde')
    (source.parent / 'a.tif.depoli-original').write_bytes(b'reste')
    refuse(source, textes.GARDE_PRESENTE.format('a.tif.depoli-original'), monkeypatch)
    source = neuf('petite', taille=(400, 500))
    refuse(source, textes.PETITE, monkeypatch)
    source = neuf('cmjn', canaux=4, photometric='separated', extrasamples=None)
    refuse(source, textes.CMJN, monkeypatch)
    source = neuf('canaux', canaux=5, photometric='rgb', planarconfig='contig')
    refuse(source, textes.CANAUX_PYRAMIDE, monkeypatch)


@pytest.mark.parametrize('genre', ['smb3', 'nfs4', 'fuse.sshfs', 'fuseblk', 'ntfs3', 'exfat', 'vfat', ''])
def test_e17_05_disque_sans_garantie(tmp_path, monkeypatch, genre):
    """Un disque où une partie du fichier peut rester invisible : refus, et « Terminer » ne supprime rien."""
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    monkeypatch.setattr(systeme, 'genre_disque', lambda chemin: genre)
    refuse(source, textes.DISQUE, monkeypatch)
    garde = tmp_path / ('a.tif' + remplacement.GARDE)
    shutil.copy2(source, garde)
    with pytest.raises(copie.Echec, match=textes.DISQUE):
        acceleration.terminer(str(garde))
    assert sha(garde) == sha(source)


@pytest.mark.parametrize('flux, cause', [
    ([':Zone.Identifier:$DATA'], textes.FLUX), (OSError(25, 'non'), textes.DISQUE)])
@pytest.mark.parametrize('quand', ['avant', 'preuve', 'place', 'terminer'])
def test_e17_05_flux_nommes_d_un_partage(tmp_path, monkeypatch, flux, cause, quand):
    """Partage SMB : fichier à flux nommés, ou liste illisible : refus, avant d'écrire comme avant de supprimer."""
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    origine, vus = sha(source), []

    def flux_nommes(fd):
        if isinstance(flux, OSError) and vus:
            raise flux
        return flux if vus else []

    monkeypatch.setattr(systeme, 'genre_disque', lambda chemin: 'cifs')
    monkeypatch.setattr(systeme, 'flux_nommes', flux_nommes)
    monkeypatch.setattr(systeme, 'liens_smb', lambda fd: 1)
    if quand == 'terminer':
        garde = tmp_path / ('a.tif' + remplacement.GARDE)
        shutil.copy2(source, garde)
        vus.append(1)
        with pytest.raises(copie.Echec, match=cause):
            acceleration.terminer(str(garde))
        assert sha(garde) == origine
        return
    if quand == 'avant':
        vus.append(1)
        refuse(source, cause, monkeypatch)
        return
    monkeypatch.setattr(acceleration, 'JALON', lambda nom: vus.append(1) if nom == quand else None)
    with pytest.raises(copie.Echec, match=cause):
        acceleration.accelerer(source)
    assert sha(source) == origine and os.listdir(tmp_path) == ['a.tif']


def test_e17_05_partage_sans_flux(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    monkeypatch.setattr(systeme, 'genre_disque', lambda chemin: 'cifs')
    monkeypatch.setattr(systeme, 'flux_nommes', lambda fd: [])
    with monkeypatch.context() as m:
        m.setattr(systeme, 'liens_smb', lambda fd: 2)    # le client du partage croit encore à un seul nom
        refuse(source, textes.LIENS, m)
    monkeypatch.setattr(systeme, 'liens_smb', lambda fd: 1)
    assert acceleration.accelerer(source) is None
    assert os.listdir(tmp_path) == ['a.tif']


def reponse(*flux, fin=0):
    octets = b''
    for i, nom in enumerate(flux):
        n = nom.encode('utf-16le')
        bloc = struct.pack('<IIqq', 0, len(n), 5, 8) + n
        bloc += bytes(-len(bloc) % 8)
        octets += (struct.pack('<I', len(bloc)) + bloc[4:]) if i < len(flux) - 1 else bloc
    return octets[:len(octets) - fin]


@pytest.mark.parametrize('octets, attendus', [
    (reponse('::$DATA'), []), (reponse('::$DATA', ':Zone.Identifier:$DATA'), [':Zone.Identifier:$DATA']),
    (reponse(':a:$DATA', '::$DATA', ':é:$DATA'), [':a:$DATA', ':é:$DATA']),
    (b'', None), (reponse(':a:$DATA'), None), (reponse('::$DATA', ':Zone:$DATA', fin=20), None)])
def test_e17_05_liste_des_flux(monkeypatch, octets, attendus):
    import fcntl

    def ioctl(fd, code, tampon, mutation):
        struct.pack_into('<I', tampon, 16, len(octets))
        tampon[24:24 + len(octets)] = octets

    monkeypatch.setattr(fcntl, 'ioctl', ioctl)
    if attendus is None:
        with pytest.raises(OSError):
            systeme.flux_nommes(0)
    else:
        assert systeme.flux_nommes(0) == attendus


def test_e17_05_structure_inattendue(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    bon = source.read_bytes()
    # une valeur désigne au-delà de la fin : la pyramide ajoutée prendrait sa place
    octets = bytearray(bon)
    i = octets.find(struct.pack('<HH', 65001, 7))
    struct.pack_into('<I', octets, i + 8, len(bon) - 10)
    source.write_bytes(octets)
    refuse(source, textes.STRUCTURE, monkeypatch)
    # deux fois la même balise
    octets = bytearray(bon)
    struct.pack_into('<H', octets, octets.find(struct.pack('<HH', 65001, 7)), 65000)
    source.write_bytes(octets)
    refuse(source, textes.STRUCTURE, monkeypatch)
    source.write_bytes(bon[:len(bon) // 2])    # tronqué
    with pytest.raises(copie.Echec):
        acceleration.accelerer(source)
    assert source.read_bytes() == bon[:len(bon) // 2] and os.listdir(tmp_path) == ['a.tif']


def test_e17_05_quatre_gio_place_et_disque(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    with monkeypatch.context() as m:
        m.setattr(acceleration, 'QUATRE_GIO', source.stat().st_size + 1000)
        refuse(source, textes.QUATRE_GIO, m)
    with monkeypatch.context() as m:
        m.setattr(shutil, 'disk_usage', lambda d: shutil._ntuple_diskusage(10**9, 10**9, 10**6))
        with pytest.raises(copie.Echec, match=textes.PLACE.split(':')[0]):
            acceleration.accelerer(source)

    def refus(*_):
        raise OSError(errno.EINVAL, 'non')

    with monkeypatch.context() as m:    # ni renommage sans écrasement, ni lien
        m.setattr(systeme, 'renommer_sans_remplacer', refus)
        m.setattr(os, 'link', refus)
        refuse(source, textes.DOSSIER_SANS_GARANTIE, m)
    with monkeypatch.context() as m:    # un attribut que le disque ne sait pas reposer
        os.setxattr(source, 'user.note', b'x')
        m.setattr(os, 'setxattr', refus)
        refuse(source, textes.ATTRIBUTS, m)
    assert os.listdir(tmp_path) == ['a.tif']


def test_e17_05_disque_sans_renommage_exclusif(tmp_path, monkeypatch):
    """NFS et consorts : lien puis retrait de l'ancien nom."""
    source = tmp_path / 'a.tif'
    a = fabriquer(source, meta=False)
    origine = source.read_bytes()

    def refus(*_):
        raise OSError(errno.EINVAL, 'non')

    monkeypatch.setattr(systeme, 'renommer_sans_remplacer', refus)
    acceleration.accelerer(source)
    assert os.listdir(tmp_path) == ['a.tif'] and os.stat(source).st_nlink == 1
    verifier_neuf(source, origine, a)


def acl(uid):
    """ACL POSIX : le propriétaire lit et écrit, un utilisateur et le groupe lisent."""
    return struct.pack('<I', 2) + b''.join(struct.pack('<HHI', *e) for e in (
        (1, 6, 0xffffffff), (2, 4, uid), (4, 4, 0xffffffff), (0x10, 4, 0xffffffff), (0x20, 0, 0xffffffff)))


def test_e17_11_date_droits_attributs_acl(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    os.chmod(source, 0o640)
    os.setxattr(source, 'user.xdg.tags', 'relevé,été'.encode())
    os.setxattr(source, 'system.posix_acl_access', acl(65534))
    os.utime(source, ns=(1_600_000_000_123_456_789, 1_500_000_000_987_654_321))
    avant = os.stat(source)
    attributs = {n: os.getxattr(source, n) for n in os.listxattr(source)}
    examen = acceleration.examiner(source)
    assert examen.mentions == [textes.CREATION]
    acceleration.accelerer(source)
    apres = os.stat(source)
    assert (apres.st_mtime_ns, apres.st_mode, apres.st_uid, apres.st_gid) == \
        (avant.st_mtime_ns, avant.st_mode, avant.st_uid, avant.st_gid)
    assert {n: os.getxattr(source, n) for n in os.listxattr(source)} == attributs


def test_e17_11_attributs_herites_du_dossier_retires(tmp_path):
    """Le dossier impose une ACL aux fichiers neufs ; l'original n'en avait pas : le fichier final non plus."""
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    os.chmod(source, 0o600)
    os.setxattr(tmp_path, 'system.posix_acl_default', acl(65534))
    acceleration.accelerer(source)
    assert os.listxattr(source) == [] and os.stat(source).st_mode & 0o777 == 0o600


# coupures

def etat(dossier_, origine):
    """{nom: 'original', 'neuf' ou 'autre'} des fichiers du dossier."""
    sortie = {}
    for nom in sorted(os.listdir(dossier_)):
        octets = (dossier_ / nom).read_bytes()
        neuf = len(octets) > len(origine) and octets[8:len(origine)] == origine[8:]
        sortie[nom] = 'original' if octets == origine else 'neuf' if neuf else 'autre'
    return sortie


@pytest.mark.parametrize('genre', [OSError, KeyboardInterrupt, Annule])
@pytest.mark.parametrize('etape', ETAPES)
def test_e17_07_erreur_a_chaque_etape(tmp_path, monkeypatch, etape, genre):
    source = tmp_path / 'a.tif'
    a = fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()

    def couper(nom):
        if nom == etape:
            raise genre

    monkeypatch.setattr(acceleration, 'JALON', couper)
    attendu = copie.Echec if genre is OSError else genre
    with pytest.raises(attendu):
        acceleration.accelerer(source)
    if etape == 'suppression':    # après le point de non-retour, le fichier neuf est en place, contrôlé
        assert etat(tmp_path, origine) == {'a.tif': 'neuf'}
        with tifffile.TiffFile(source) as tif:
            assert np.array_equal(tif.pages.first.asarray(), a)
    else:
        assert etat(tmp_path, origine) == {'a.tif': 'original'}


TUEUR = """import os, signal, sys
from depoli import acceleration
def couper(nom):
    if nom == sys.argv[2]:
        os.kill(os.getpid(), signal.SIGKILL)
acceleration.JALON = couper
acceleration.accelerer(sys.argv[1])
"""


@pytest.mark.parametrize('etape', ETAPES)
def test_e17_07_processus_tue_a_chaque_etape(tmp_path, etape):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    fin = subprocess.run([sys.executable, '-c', TUEUR, str(source), etape], cwd=RACINE, timeout=60)
    assert fin.returncode == -signal.SIGKILL
    apres = etat(tmp_path, origine)
    visibles = {n: v for n, v in apres.items() if not n.startswith('.')}
    if etape == 'garde':
        assert visibles == {'a.tif.depoli-original': 'original'}
    elif etape in ('place', 'controle'):
        assert visibles == {'a.tif': 'neuf', 'a.tif.depoli-original': 'original'}
    elif etape == 'suppression':
        assert visibles == {'a.tif': 'neuf'}
    else:
        assert visibles == {'a.tif': 'original'}
    # l'ouverture suivante du dossier
    gardes = []
    dossier.lister(str(source), gardes)
    gardes = [g for g in gardes if g.endswith(remplacement.GARDE)]
    remis, nommes = remplacement.reprendre(gardes)
    if etape == 'garde':
        assert remis == [str(source)] and not nommes and etat(tmp_path, origine)['a.tif'] == 'original'
    elif etape in ('place', 'controle'):    # rien n'est supprimé, le fichier est nommé
        assert not remis and nommes == [f'{source}.depoli-original']
        assert etat(tmp_path, origine)['a.tif.depoli-original'] == 'original'
        return
    else:
        assert (remis, nommes) == ([], [])
    if etape != 'suppression':    # le provisoire laissé ne gêne pas l'essai suivant, qui le retire
        acceleration.accelerer(source)
        assert etat(tmp_path, origine) == {'a.tif': 'neuf'}


def test_e17_07_reprise_attend_une_operation_en_cours(tmp_path, monkeypatch):
    """Une autre fenêtre est entre deux renommages : la garde n'est pas touchée."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    vus = []

    def regarder(nom):
        if nom in ('garde', 'place', 'controle'):
            vus.append(remplacement.reprendre([f'{source}.depoli-original']))
            with pytest.raises(copie.Echec):    # et une seconde accélération est refusée
                acceleration.accelerer(source)

    monkeypatch.setattr(acceleration, 'JALON', regarder)
    assert acceleration.accelerer(source) is None
    assert vus == [([], [])] * 3 and os.listdir(tmp_path) == ['a.tif']


def test_e17_07_original_non_supprime_nomme(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    retirer = os.unlink

    def refus(chemin, *a, **k):
        if str(chemin).endswith(remplacement.GARDE):
            raise PermissionError(errno.EACCES, 'non')
        return retirer(chemin, *a, **k)

    monkeypatch.setattr(os, 'unlink', refus)
    assert acceleration.accelerer(source) == f'{source}.depoli-original'
    assert etat(tmp_path, origine) == {'a.tif': 'neuf', 'a.tif.depoli-original': 'original'}


@pytest.mark.parametrize('ou', ['entete', 'original', 'fin', 'niveau', 'repertoire', 'ajoute', 'tronque'])
@pytest.mark.parametrize('quand', ['attributs', 'preuve'])
def test_e17_10_un_seul_octet_different(tmp_path, monkeypatch, ou, quand):
    """Avant la preuve, ou après elle : le contrôle du fichier en place le voit encore."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()

    def abimer(nom):
        if nom != quand:
            return
        partiel = remplacement.partiel_de(str(source))
        dates = os.stat(partiel)
        taille = dates.st_size
        with open(partiel, 'r+b') as f:
            if ou == 'tronque':
                f.truncate(taille - 1)
            elif ou == 'ajoute':
                f.seek(taille)
                f.write(b'\0')
            else:
                f.seek({'entete': 5, 'original': 100, 'fin': len(origine) - 1, 'niveau': len(origine) + 40,
                        'repertoire': taille - 1}[ou])
                octet = f.read(1)
                f.seek(-1, 1)
                f.write(bytes([octet[0] ^ 1]))
        os.utime(partiel, ns=(dates.st_atime_ns, dates.st_mtime_ns))    # seule la lecture du contenu peut le voir

    monkeypatch.setattr(acceleration, 'JALON', abimer)
    with pytest.raises(copie.Echec):
        acceleration.accelerer(source)
    assert etat(tmp_path, origine) == {'a.tif': 'original'}


def test_e17_10_niveaux_relus(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    a_plat = acceleration._Niveaux.a_plat

    def fausser(self, valeurs, m):
        sortie = a_plat(self, valeurs, m)
        return [s ^ 1 for s in sortie] if valeurs is self.sommes else sortie

    monkeypatch.setattr(acceleration._Niveaux, 'a_plat', fausser)
    with pytest.raises(copie.Echec, match=textes.PREUVE):
        acceleration.accelerer(source)
    assert etat(tmp_path, origine) == {'a.tif': 'original'}


@pytest.mark.parametrize('quoi', ['contenu', 'date', 'droits', 'attribut', 'remplace', 'lien'])
@pytest.mark.parametrize('quand', ['copie', 'preuve', 'avant_garde'])
def test_e17_06_original_modifie_entre_temps(tmp_path, monkeypatch, quoi, quand):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    autre = []

    def toucher(nom):
        if nom != quand:
            return
        dates = os.stat(source)
        if quoi == 'contenu':    # même taille, même date
            with open(source, 'r+b') as f:
                f.seek(2000)
                f.write(b'autre')
            os.utime(source, ns=(dates.st_atime_ns, dates.st_mtime_ns))
        elif quoi == 'date':
            os.utime(source, ns=(dates.st_atime_ns, dates.st_mtime_ns + 1))
        elif quoi == 'droits':
            os.chmod(source, 0o600)
        elif quoi == 'attribut':
            os.setxattr(source, 'user.ajout', b'1')
        elif quoi == 'remplace':
            source.unlink()
            source.write_bytes(b'autre programme')
        else:
            os.link(source, tmp_path / 'b')
        autre.append(source.read_bytes())

    monkeypatch.setattr(acceleration, 'JALON', toucher)
    with pytest.raises(copie.Echec):
        acceleration.accelerer(source)
    assert source.read_bytes() == autre[0]
    assert sorted(os.listdir(tmp_path)) == (['a.tif', 'b'] if quoi == 'lien' else ['a.tif'])


def test_e17_06_original_jamais_ouvert_en_ecriture(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    noms = {str(source), f'{source}.depoli-original'}
    vus, actif = [], [True]

    def guetter(evenement, arguments):
        if not actif[0]:
            return
        if evenement == 'open' and str(arguments[0]) in noms:
            _, mode, drapeaux = arguments
            vus.append(bool(drapeaux & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
                       or bool(set(mode or '') & set('wax+')))
        elif evenement in ('os.truncate', 'os.chmod', 'os.chown', 'os.utime', 'os.setxattr', 'os.removexattr'):
            vus.append(str(arguments[0]) in noms)

    sys.addaudithook(guetter)    # reste posé : inerte ensuite
    try:
        acceleration.accelerer(source)
    finally:
        actif[0] = False
    assert vus and not any(vus)


def test_e17_08_avancement_priorite_et_annulation(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, meta=False)
    origine = source.read_bytes()
    parts, cedes = [], []
    monkeypatch.setattr(acceleration, 'BLOC', 1 << 16)
    annule = threading.Event()

    def avancer(part):
        parts.append(part)
        if part > .3:
            annule.set()

    with pytest.raises(Annule):
        acceleration.accelerer(source, annule, avancer, lambda: cedes.append(1))
    assert etat(tmp_path, origine) == {'a.tif': 'original'} and len(cedes) > 10
    parts.clear()
    acceleration.accelerer(source, avancer=parts.append)
    assert parts == sorted(parts) and parts[-1] == 1.0 and len(parts) > 10


def test_e17_06_fichier_tenu_en_ecriture_par_un_autre(tmp_path, monkeypatch):
    """Ce qu'il écrirait après le remplacement serait perdu : refus, avant d'écrire ou avant de supprimer."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    with monkeypatch.context() as m, open(source, 'r+b'):
        refuse(source, textes.OUVERT_AILLEURS, m)
    tenu = []
    monkeypatch.setattr(acceleration, 'JALON', lambda nom: nom == 'place' and tenu.append(
        open(f'{source}.depoli-original', 'r+b')))
    with pytest.raises(copie.Echec, match=textes.OUVERT_AILLEURS):
        acceleration.accelerer(source)
    tenu[0].close()
    assert etat(tmp_path, origine) == {'a.tif': 'original'}


# E17.13 : un partage SMB, contrefait

VALEURS_SMB = {'system.cifs_ntsd': b'NTSD' + bytes(range(172)), 'system.cifs_acl': b'ACL' + bytes(117),
               'user.cifs.creationtime': struct.pack('<Q', 132_000_000_000_000_000),
               'user.cifs.dosattrib': struct.pack('<I', 0x22)}    # caché, archive
NEUF_SMB = {'system.cifs_ntsd': b'NTSD neuf', 'system.cifs_acl': b'ACL neuve',
            'user.cifs.creationtime': struct.pack('<Q', 1), 'user.cifs.dosattrib': struct.pack('<I', 0x20)}


class FauxCifs:
    """Attributs lus et posés par nom, jamais listés ; les deux noms cifs et smb3 désignent la même chose."""

    def __init__(self, source):
        self.lire, self.poser, self.lister = os.getxattr, os.setxattr, os.listxattr
        self.original = os.stat(source).st_ino
        self.fichiers = {self.original: dict(VALEURS_SMB)}
        self.poses, self.refuses, self.oublies = [], set(), set()

    def _de(self, cible):
        etat = os.stat(cible)    # descripteur ou chemin
        return etat.st_ino, self.fichiers.setdefault(etat.st_ino, dict(NEUF_SMB))

    def getxattr(self, cible, nom):
        cle = nom.replace('smb3', 'cifs').replace('_full', '')
        if nom.endswith('_full'):
            raise PermissionError(errno.EPERM, 'non')
        if cle not in VALEURS_SMB:
            return self.lire(cible, nom)
        return self._de(cible)[1][cle]

    def setxattr(self, cible, nom, valeur, *a, **k):
        cle = nom.replace('smb3', 'cifs')
        if cle not in VALEURS_SMB:
            return self.poser(cible, nom, valeur, *a, **k)
        inode, valeurs = self._de(cible)
        assert inode != self.original, "attribut posé sur l'original"
        if cle in self.refuses:
            raise PermissionError(errno.EACCES, 'non')
        self.poses.append(nom)
        if cle not in self.oublies:
            valeurs[cle] = bytes(valeur)

    def installer(self, monkeypatch):
        monkeypatch.setattr(os, 'getxattr', self.getxattr)
        monkeypatch.setattr(os, 'setxattr', self.setxattr)


def test_e17_13_attributs_non_listes_repris(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    faux = FauxCifs(source)
    faux.installer(monkeypatch)
    assert os.listxattr(source) == []
    assert acceleration.examiner(source).mentions == []    # la date de création se repose
    assert acceleration.accelerer(source) is None
    assert os.stat(source).st_ino != faux.original
    assert faux.fichiers[os.stat(source).st_ino] == VALEURS_SMB
    assert not any('smb3' in n for n in faux.poses)    # un seul des deux noms
    assert faux.poses.index('system.cifs_ntsd') < faux.poses.index('user.cifs.dosattrib')


@pytest.mark.parametrize('cas', ['refuses', 'oublies'])
@pytest.mark.parametrize('nom', VALEURS_SMB)
def test_e17_13_attribut_non_reproductible_refus_avant_la_copie(tmp_path, monkeypatch, cas, nom):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    faux = FauxCifs(source)
    getattr(faux, cas).add(nom)
    if nom == 'system.cifs_acl':    # la poser seule, sans le descripteur complet qui la contient
        faux.fichiers[faux.original].pop('system.cifs_ntsd')
        faux.fichiers[faux.original]['system.cifs_ntsd'] = NEUF_SMB['system.cifs_ntsd']
    faux.installer(monkeypatch)
    refuse(source, textes.ATTRIBUTS, monkeypatch)


@pytest.mark.parametrize('quand', ['attributs', 'preuve', 'avant_garde', 'place'])
@pytest.mark.parametrize('qui', ['original', 'neuf'])
def test_e17_13_controles_avant_le_remplacement_et_en_place(tmp_path, monkeypatch, quand, qui):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    faux = FauxCifs(source)
    faux.installer(monkeypatch)

    def changer(nom):
        if nom != quand:
            return
        inode = faux.original
        if qui == 'neuf':
            chemin = source if quand == 'place' else remplacement.partiel_de(str(source))
            inode = os.stat(chemin).st_ino
        faux.fichiers[inode]['system.cifs_ntsd'] = b'change'

    monkeypatch.setattr(acceleration, 'JALON', changer)
    with pytest.raises(copie.Echec):
        acceleration.accelerer(source)
    assert etat(tmp_path, origine) == {'a.tif': 'original'}


def test_e17_13_lecture_seule_du_partage(tmp_path, monkeypatch):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    faux = FauxCifs(source)
    faux.fichiers[faux.original]['user.cifs.dosattrib'] = struct.pack('<I', 0x21)
    faux.installer(monkeypatch)
    refuse(source, textes.PROTEGE, monkeypatch)


def test_e17_13_date_reposee_a_la_fermeture_du_fichier_ecrit(tmp_path, monkeypatch):
    """Le serveur change la date quand le descripteur d'écriture se ferme : reprise ensuite, et contrôlée."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    os.utime(source, ns=(1, 1_500_000_000_000_000_000))
    fermer, ecrivains, changes = os.close, set(), []
    ouvrir = os.open

    def ouverture(chemin, drapeaux, *a):
        fd = ouvrir(chemin, drapeaux, *a)
        if drapeaux & os.O_RDWR:
            ecrivains.add(fd)
        return fd

    def fermeture(fd):
        if fd in ecrivains:
            ecrivains.discard(fd)
            os.utime(fd)
            changes.append(fd)
        fermer(fd)

    monkeypatch.setattr(os, 'open', ouverture)
    monkeypatch.setattr(os, 'close', fermeture)
    acceleration.accelerer(source)
    assert changes and os.stat(source).st_mtime_ns == 1_500_000_000_000_000_000


def test_e17_13_verrou_obligatoire_rendu(tmp_path, monkeypatch):
    """SMB : le verrou interdit la lecture par tout autre descripteur. Il est rendu, et l'opération aboutit."""
    source = tmp_path / 'a.tif'
    a = fabriquer(source, meta=False)
    origine = source.read_bytes()
    verrou, lire = fcntl.flock, os.pread
    tenus, rendus = {}, []

    def flock(fd, operation):
        verrou(fd, operation)
        inode = os.fstat(fd).st_ino
        if operation & fcntl.LOCK_UN:
            rendus.append(tenus.pop(inode, None))
        elif operation & fcntl.LOCK_EX:
            tenus[inode] = fd

    def pread(fd, n, position):
        if tenus.get(os.fstat(fd).st_ino, fd) != fd:
            raise PermissionError(errno.EACCES, 'verrou')
        return lire(fd, n, position)

    monkeypatch.setattr(fcntl, 'flock', flock)
    monkeypatch.setattr(os, 'pread', pread)
    assert acceleration.accelerer(source) is None
    assert len(rendus) >= 2 and not tenus    # pris à l'écriture et à la relecture, rendu chaque fois
    monkeypatch.undo()
    verifier_neuf(source, origine, a)


def test_e17_07_reprise_depuis_un_autre_poste_sans_verrou(tmp_path, monkeypatch):
    """Sans verrou visible, l'original est remis pendant les deux renommages d'un autre poste : son opération
    échoue, rien n'est perdu."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    vus = []

    def autre_poste(nom):
        if nom == 'garde':
            with monkeypatch.context() as m:
                m.setattr(remplacement, 'en_cours', lambda c: False)
                vus.append(remplacement.reprendre([f'{source}.depoli-original']))

    monkeypatch.setattr(acceleration, 'JALON', autre_poste)
    with pytest.raises(copie.Echec):
        acceleration.accelerer(source)
    assert vus == [([str(source)], [])] and etat(tmp_path, origine) == {'a.tif': 'original'}


# E17.14 : rien à ranger à la main

def abandon(tmp_path, etape):
    """Arrête net (SIGKILL) à `etape` ; rend les octets d'origine."""
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    fin = subprocess.run([sys.executable, '-c', TUEUR, str(source), etape], cwd=RACINE, timeout=60)
    assert fin.returncode == -signal.SIGKILL
    return origine


PARTIEL = '.a.tif.depoli-acceleration.partiel'


@pytest.mark.parametrize('etape', ['copie', 'preuve', 'garde'])
def test_e17_14_provisoire_abandonne_retire(tmp_path, monkeypatch, etape):
    abandon(tmp_path, etape)
    partiel = str(tmp_path / PARTIEL)
    assert remplacement.nettoyer([partiel]) == [] and os.path.exists(partiel)    # moins d'une heure
    monkeypatch.setattr(remplacement, 'AGE', 0)
    assert remplacement.nettoyer([partiel]) == [partiel] and not os.path.exists(partiel)
    assert len(os.listdir(tmp_path)) == 1


def test_e17_14_provisoire_garde_au_moindre_doute(tmp_path, monkeypatch):
    abandon(tmp_path, 'copie')
    monkeypatch.setattr(remplacement, 'AGE', 0)
    partiel = tmp_path / PARTIEL
    with open(partiel, 'rb') as f:    # un programme le tient
        assert remplacement.nettoyer([str(partiel)]) == []
        fcntl.flock(f, fcntl.LOCK_EX)
    (tmp_path / 'a.tif').rename(tmp_path / 'b.tif')    # plus d'original
    assert remplacement.nettoyer([str(partiel)]) == []
    (tmp_path / 'b.tif').rename(tmp_path / 'a.tif')
    with monkeypatch.context() as m:    # écrit entre les deux regards
        m.setattr(time, 'sleep', lambda s: open(partiel, 'ab').write(b'x'))
        assert remplacement.nettoyer([str(partiel)]) == []
    (tmp_path / '.autre.partiel').write_bytes(b'x')    # pas le motif
    os.symlink(tmp_path / 'a.tif', tmp_path / '.c.depoli-acceleration.partiel')    # un lien
    (tmp_path / 'c').write_bytes(b'c')
    assert remplacement.nettoyer([str(tmp_path / '.autre.partiel'),
                                  str(tmp_path / '.c.depoli-acceleration.partiel')]) == []
    assert partiel.exists()


def test_e17_14_provisoire_recent_d_un_partage_respecte(tmp_path, monkeypatch):
    """Sur un partage, une autre machine peut écrire sans verrou : pas de nouvel essai avant une heure."""
    abandon(tmp_path, 'copie')
    monkeypatch.setattr(systeme, 'partage', lambda c: True)
    with pytest.raises(copie.Echec, match=textes.DEJA_EN_COURS):
        acceleration.accelerer(tmp_path / 'a.tif')
    monkeypatch.setattr(remplacement, 'AGE', 0)
    assert acceleration.accelerer(tmp_path / 'a.tif') is None


def test_e17_14_terminer_apres_preuve(tmp_path, monkeypatch):
    origine = abandon(tmp_path, 'place')
    garde = str(tmp_path / 'a.tif.depoli-original')
    parts = []
    acceleration.terminer(garde, avancer=parts.append)
    assert parts[-1] == 1.0 and etat(tmp_path, origine) == {'a.tif': 'neuf'}


def test_e17_14_terminer_deux_noms_du_meme_fichier(tmp_path):
    source = tmp_path / 'a.tif'
    fabriquer(source, taille=(600, 700), meta=False)
    origine = source.read_bytes()
    os.link(source, tmp_path / 'a.tif.depoli-original')
    acceleration.terminer(str(tmp_path / 'a.tif.depoli-original'))
    assert etat(tmp_path, origine) == {'a.tif': 'original'}


DOUTES = ['octet', 'entete', 'entree', 'niveau', 'sans-pyramide', 'date', 'droits', 'attribut', 'ecrivain',
          'autre', 'lien', 'annule', 'change-a-la-fin']


@pytest.mark.parametrize('doute', DOUTES)
def test_e17_14_terminer_au_moindre_doute_les_deux_restent(tmp_path, monkeypatch, doute):
    origine = abandon(tmp_path, 'place')
    source, garde = tmp_path / 'a.tif', tmp_path / 'a.tif.depoli-original'
    dates = os.stat(source)
    ouvert, annule = None, threading.Event()

    def abimer(position, octets=None):
        with open(source, 'r+b') as f:
            f.seek(position)
            avant = f.read(1)
            f.seek(position)
            f.write(octets or bytes([avant[0] ^ 1]))
        os.utime(source, ns=(dates.st_atime_ns, dates.st_mtime_ns))

    if doute == 'octet':
        abimer(len(origine) // 2)
    elif doute == 'entete':
        abimer(3)
    elif doute == 'entree':    # la valeur d'une entrée du nouveau répertoire
        abimer(source.read_bytes().rfind(struct.pack('<HH', 65000, 2)) + 4)
    elif doute == 'niveau':
        abimer(len(origine) + 20)
    elif doute == 'sans-pyramide':
        source.write_bytes(origine + b'xx')
        os.utime(source, ns=(dates.st_atime_ns, dates.st_mtime_ns))
    elif doute == 'date':
        os.utime(source, ns=(dates.st_atime_ns, dates.st_mtime_ns + 100))
    elif doute == 'droits':
        os.chmod(source, 0o600)
    elif doute == 'attribut':
        os.setxattr(source, 'user.tag', b'1')
    elif doute == 'ecrivain':
        ouvert = open(garde, 'r+b')
    elif doute == 'autre':
        source.write_bytes(b'autre programme')
    elif doute == 'lien':
        source.rename(tmp_path / 'b')
        source.symlink_to(tmp_path / 'b')
    elif doute == 'annule':
        annule.set()
    else:    # la garde change après la preuve, juste avant la suppression
        retirer = remplacement.retirer_garde

        def tard(g, inchanges):
            os.chmod(garde, 0o600)
            retirer(g, inchanges)

        monkeypatch.setattr(remplacement, 'retirer_garde', tard)
    avant = sha(source), sha(garde)
    with pytest.raises(Annule if doute == 'annule' else copie.Echec):
        acceleration.terminer(str(garde), annule)
    assert (sha(source), sha(garde)) == avant and garde.read_bytes() == origine
    if ouvert:
        ouvert.close()


def test_e17_13_verrou_exclusif_refuse_en_lecture(tmp_path, monkeypatch):
    """Un partage qui refuse le verrou à un descripteur de lecture n'empêche pas l'opération ; il attend aussi la
    fermeture différée du client avant de contrôler."""
    source = tmp_path / 'a.tif'
    a = fabriquer(source, meta=False)
    origine = source.read_bytes()
    verrou, attentes = fcntl.flock, []

    def flock(fd, operation):
        if operation & fcntl.LOCK_EX and not fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE:
            raise PermissionError(errno.EACCES, 'non')
        verrou(fd, operation)

    monkeypatch.setattr(fcntl, 'flock', flock)
    monkeypatch.setattr(systeme, 'partage', lambda c: True)
    monkeypatch.setattr(time, 'sleep', attentes.append)
    assert acceleration.accelerer(source) is None
    assert attentes == [acceleration.DELAI_PARTAGE] * 2
    monkeypatch.undo()
    verifier_neuf(source, origine, a)
