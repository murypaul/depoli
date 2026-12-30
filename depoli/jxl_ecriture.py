"""JPEG XL sans perte par la libjxl livrée avec imagecodecs : imagecodecs n'écrit ni profil ICC, ni EXIF, ni XMP,
ni alpha associé."""
import ctypes as c
import ctypes.util
import functools
from pathlib import Path

from depoli import noyau
from depoli.lecture import jxl
from depoli.lecture.erreurs import verifier

SUCCES, ERREUR, ENCORE = 0, 1, 2
SANS_PERTE_INVISIBLES = 12    # JXL_ENC_FRAME_SETTING_KEEP_INVISIBLE
BLOC = 1 << 20


class Canal(c.Structure):
    _fields_ = [('genre', c.c_int), ('bits', c.c_uint32), ('exposant', c.c_uint32), ('decalage', c.c_uint32),
                ('nom', c.c_uint32), ('associe', c.c_int), ('tache', c.c_float * 4), ('cfa', c.c_uint32)]


@functools.cache
def bibliotheques():
    """(libjxl, libjxl_threads ou None), signatures posées."""
    import imagecodecs

    lib = jxl.bibliotheque()
    if lib is None:
        return None, None
    p, taille, entier = c.c_void_p, c.c_size_t, c.c_int
    for nom, arguments, retour in (
            ('Create', [p], p), ('Destroy', [p], None), ('InitBasicInfo', [p], None), ('SetBasicInfo', [p, p], entier),
            ('SetICCProfile', [p, p, taille], entier), ('SetColorEncoding', [p, p], entier),
            ('InitExtraChannelInfo', [entier, p], None), ('SetExtraChannelInfo', [p, taille, p], entier),
            ('SetParallelRunner', [p, p, p], entier), ('UseBoxes', [p], entier),
            ('AddBox', [p, c.c_char_p, p, taille, entier], entier), ('CloseInput', [p], None),
            ('FrameSettingsCreate', [p, p], p), ('FrameSettingsSetOption', [p, entier, c.c_int64], entier),
            ('SetFrameLossless', [p, entier], entier), ('AddImageFrame', [p, p, p, taille], entier),
            ('ProcessOutput', [p, p, p], entier)):
        f = getattr(lib, 'JxlEncoder' + nom)
        f.argtypes, f.restype = arguments, retour
    lib.JxlColorEncodingSetToSRGB.argtypes, lib.JxlColorEncodingSetToSRGB.restype = [p, entier], None
    trouvees = sorted(Path(imagecodecs.__file__).parent.parent.glob('imagecodecs.libs/libjxl_threads-*'))
    chemin = str(trouvees[0]) if trouvees else ctypes.util.find_library('jxl_threads')
    fils = c.CDLL(chemin) if chemin else None
    if fils is not None:
        fils.JxlThreadParallelRunnerCreate.argtypes = [p, taille]
        fils.JxlThreadParallelRunnerCreate.restype = p
        fils.JxlThreadParallelRunnerDestroy.argtypes = [p]
    return lib, fils


def _exiger(statut):
    if statut != SUCCES:
        raise ValueError('encodeur JPEG XL')


def ecrire(f, a, icc=None, exif=None, xmp=None, premul=False, annule=None):
    """Écrit (h, w, c) de 8 ou 16 bits dans `f`. icc : de même espace que l'image, sinon sRGB."""
    lib, fils = bibliotheques()
    if lib is None:
        raise ValueError('libjxl absente')
    h, w, canaux = a.shape
    bits = a.dtype.itemsize * 8
    couleurs = 1 if canaux <= 2 else 3
    alpha = canaux in (2, 4)
    enc = lib.JxlEncoderCreate(None)
    coureur = None
    try:
        if fils is not None:
            coureur = fils.JxlThreadParallelRunnerCreate(None, noyau.FILS)
            _exiger(lib.JxlEncoderSetParallelRunner(
                enc, c.cast(fils.JxlThreadParallelRunner, c.c_void_p), coureur))
        infos = jxl.Infos()
        lib.JxlEncoderInitBasicInfo(c.byref(infos))
        infos.largeur, infos.hauteur, infos.bits = w, h, bits
        infos.couleurs, infos.extras = couleurs, int(alpha)
        infos.alpha_bits, infos.alpha_associe = bits if alpha else 0, int(alpha and premul)
        infos.profil_origine, infos.orientation = 1, 1
        _exiger(lib.JxlEncoderSetBasicInfo(enc, c.byref(infos)))
        if alpha:
            canal = Canal()
            lib.JxlEncoderInitExtraChannelInfo(0, c.byref(canal))
            canal.bits, canal.associe = bits, int(premul)
            _exiger(lib.JxlEncoderSetExtraChannelInfo(enc, 0, c.byref(canal)))
        if icc:
            _exiger(lib.JxlEncoderSetICCProfile(enc, icc, len(icc)))
        else:
            encodage = jxl.Encodage()
            lib.JxlColorEncodingSetToSRGB(c.byref(encodage), int(couleurs == 1))
            _exiger(lib.JxlEncoderSetColorEncoding(enc, c.byref(encodage)))
        boites = []
        if exif:
            boites.append((b'Exif', bytes(4) + exif))
        if xmp:
            boites.append((b'xml ', xmp))
        if boites:
            _exiger(lib.JxlEncoderUseBoxes(enc))
            for genre, contenu in boites:
                _exiger(lib.JxlEncoderAddBox(enc, genre, contenu, len(contenu), 0))
        reglages = lib.JxlEncoderFrameSettingsCreate(enc, None)
        _exiger(lib.JxlEncoderSetFrameLossless(reglages, 1))
        _exiger(lib.JxlEncoderFrameSettingsSetOption(reglages, SANS_PERTE_INVISIBLES, 1))
        forme = jxl.Format(canaux, jxl.OCTET if bits == 8 else jxl.MOT, 0, 0)
        verifier(annule)
        _exiger(lib.JxlEncoderAddImageFrame(reglages, c.byref(forme), a.ctypes.data, a.nbytes))
        lib.JxlEncoderCloseInput(enc)
        tampon = c.create_string_buffer(BLOC)
        statut = ENCORE
        while statut == ENCORE:
            verifier(annule)
            suite, libre = c.c_void_p(c.addressof(tampon)), c.c_size_t(BLOC)
            statut = lib.JxlEncoderProcessOutput(enc, c.byref(suite), c.byref(libre))
            f.write(memoryview(tampon)[:BLOC - libre.value])
        _exiger(statut)
    finally:
        lib.JxlEncoderDestroy(enc)
        if coureur:
            fils.JxlThreadParallelRunnerDestroy(coureur)
