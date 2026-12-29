"""JPEG XL par la libjxl livrée avec imagecodecs : imagecodecs ne rend ni le profil, ni la profondeur, ni la
courbe HDR, ni le nombre d'images."""
import ctypes as c
import ctypes.util
import functools
from pathlib import Path

import numpy as np

INFOS, COULEUR, VUE, IMAGE = 0x40, 0x100, 0x400, 0x1000    # évènements demandés
FINI, ERREUR, MANQUE, TAMPON = 0, 1, 2, 5
FLOTTANT, OCTET, MOT = 0, 2, 3
PQ, HLG = 16, 18
LINEAIRE, SRGB, BT2100 = 8, 13, 9


class Infos(c.Structure):
    _fields_ = [(n, t) for t, noms in (
        (c.c_int, 'conteneur'), (c.c_uint32, 'largeur hauteur bits exposant'), (c.c_float, 'intensite mini'),
        (c.c_int, 'relatif'), (c.c_float, 'lineaire'),
        (c.c_int, 'profil_origine apercu animation orientation'),
        (c.c_uint32, 'couleurs extras alpha_bits alpha_exposant'), (c.c_int, 'alpha_associe'),
        (c.c_uint32, 'apercu_x apercu_y tps_n tps_d boucles'), (c.c_int, 'codes'),
        (c.c_uint32, 'x_voulu y_voulu')) for n in noms.split()] + [('reserve', c.c_uint8 * 100)]


class Format(c.Structure):
    _fields_ = [('canaux', c.c_uint32), ('type', c.c_int), ('boutisme', c.c_int), ('alignement', c.c_size_t)]


class Profondeur(c.Structure):
    _fields_ = [('genre', c.c_int), ('bits', c.c_uint32), ('exposant', c.c_uint32)]


class Encodage(c.Structure):
    _fields_ = [('espace', c.c_int), ('blanc', c.c_int), ('blanc_xy', c.c_double * 2), ('primaires', c.c_int),
                ('rvb', c.c_double * 6), ('transfert', c.c_int), ('gamma', c.c_double), ('intention', c.c_int)]


@functools.cache
def bibliotheque():
    import imagecodecs

    imagecodecs.jpegxl_version()    # charge les bibliothèques dont libjxl dépend
    trouvees = sorted(Path(imagecodecs.__file__).parent.parent.glob('imagecodecs.libs/libjxl-*'))
    chemin = str(trouvees[0]) if trouvees else ctypes.util.find_library('jxl')
    if not chemin:
        return None
    lib = c.CDLL(chemin)
    p, taille = c.c_void_p, c.c_size_t
    for nom, arguments, retour in (
            ('Create', [p], p), ('Destroy', [p], None), ('SubscribeEvents', [p, c.c_int], c.c_int),
            ('SetInput', [p, p, taille], c.c_int), ('CloseInput', [p], None), ('ProcessInput', [p], c.c_int),
            ('GetBasicInfo', [p, p], c.c_int), ('ImageOutBufferSize', [p, p, p], c.c_int),
            ('SetImageOutBuffer', [p, p, p, taille], c.c_int), ('SetImageOutBitDepth', [p, p], c.c_int),
            ('GetICCProfileSize', [p, c.c_int, p], c.c_int),
            ('GetColorAsICCProfile', [p, c.c_int, p, taille], c.c_int),
            ('GetColorAsEncodedProfile', [p, c.c_int, p], c.c_int), ('SetPreferredColorProfile', [p, p], c.c_int)):
        f = getattr(lib, 'JxlDecoder' + nom)
        f.argtypes, f.restype = arguments, retour
    return lib


class Lecture:
    """Un décodeur ouvert sur des octets. Lève ValueError pour un fichier abîmé ou incomplet."""

    def __init__(self, donnees, evenements):
        self.lib = bibliotheque()
        self.octets = bytes(donnees)
        self.d = self.lib.JxlDecoderCreate(None)
        self.lib.JxlDecoderSubscribeEvents(self.d, evenements)
        self.lib.JxlDecoderSetInput(self.d, self.octets, len(self.octets))
        self.lib.JxlDecoderCloseInput(self.d)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.lib.JxlDecoderDestroy(self.d)

    def suivant(self):
        e = self.lib.JxlDecoderProcessInput(self.d)
        if e in (ERREUR, MANQUE):
            raise ValueError('incomplet' if e == MANQUE else 'illisible')
        return e

    def infos(self):
        i = Infos()
        if self.lib.JxlDecoderGetBasicInfo(self.d, c.byref(i)):
            raise ValueError('en-tête')
        return i

    def elargir(self):
        """Image à pertes au profil que libjxl ne sait pas rendre : il la donnerait en sRGB linéaire, gamme rognée
        et ombres grossières sur 8 bits. Demande à la place les primaires BT.2100 et la courbe sRGB ; vrai si fait,
        les pixels se lisent alors sur 16 bits."""
        encodage = Encodage()
        if (self.lib.JxlDecoderGetColorAsEncodedProfile(self.d, 1, c.byref(encodage)) or encodage.transfert != LINEAIRE
                or encodage.espace):    # espace 0 : RVB
            return False
        encodage.primaires, encodage.transfert = BT2100, SRGB
        return not self.lib.JxlDecoderSetPreferredColorProfile(self.d, c.byref(encodage))

    def profil(self):
        """(profil ICC des pixels rendus, courbe de transfert déclarée ou None)."""
        encodage, taille = Encodage(), c.c_size_t()
        transfert = None
        if not self.lib.JxlDecoderGetColorAsEncodedProfile(self.d, 0, c.byref(encodage)):
            transfert = encodage.transfert
        if self.lib.JxlDecoderGetICCProfileSize(self.d, 1, c.byref(taille)) or not taille.value:
            return None, transfert
        tampon = c.create_string_buffer(taille.value)
        if self.lib.JxlDecoderGetColorAsICCProfile(self.d, 1, tampon, taille.value):
            return None, transfert
        return tampon.raw, transfert

    def destination(self, forme, genre, origine=True):
        """Tableau (h, w, c) que la suite de la lecture remplira ; origine : dans la profondeur du fichier."""
        fmt = Format(forme[2], genre, 0, 0)
        a = np.empty(forme, {FLOTTANT: np.float32, OCTET: np.uint8, MOT: np.uint16}[genre])
        if self.lib.JxlDecoderSetImageOutBuffer(self.d, c.byref(fmt), a.ctypes.data, a.nbytes):
            raise ValueError('tampon')
        depuis_le_fichier = c.byref(Profondeur(1, 0, 0))
        if origine and genre != FLOTTANT and self.lib.JxlDecoderSetImageOutBitDepth(self.d, depuis_le_fichier):
            raise ValueError('profondeur')
        return a


def nombre_d_images(donnees):
    with Lecture(donnees, VUE) as lecture:
        n = 0
        while lecture.suivant() == VUE:
            n += 1
    return max(n, 1)
