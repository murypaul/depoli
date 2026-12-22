"""Lot 14 : le réglage de la finesse sur les durées, à horloge fictive (E14.1, E14.3)."""
import pytest

from depoli.interface.finesse import Finesse

REDUIT, AGRANDI = (False,), (True,)


class Banc:
    """Des rendus enchaînés, 30 par seconde au mieux ; leur durée dépend du cran."""

    def __init__(self):
        self.t = 0.0
        self.finesse = Finesse(lambda: self.t)
        self.changements = []    # (instant, cran)

    def rendre(self, durees, n=1, cle=REDUIT):
        for _ in range(n):
            cran = self.finesse.cran(cle)
            ms = durees[cran] if isinstance(durees, dict) else durees
            self.t += max(ms / 1000, 1 / 30)
            self.finesse.noter(cle, ms)
            if self.finesse.cran(cle) != cran:
                self.changements.append((self.t, self.finesse.cran(cle)))
        return self.finesse.cran(cle)


def test_e14_3_machine_rapide_rien_ne_change():
    banc = Banc()
    assert banc.rendre(15, 500) == 0 and banc.rendre(20, 500) == 0    # 20 ms : la transparence (N1)
    assert banc.rendre(30, 500, AGRANDI) == 0 and banc.changements == []


@pytest.mark.parametrize(('cle', 'durees', 'attendus'), [
    (REDUIT, {0: 60, 1: 35, 2: 14}, [1, 2]), (REDUIT, {0: 45, 1: 15, 2: 8}, [1]),
    (AGRANDI, {0: 60, 2: 18}, [2])])
def test_e14_1_machine_lente_descend_vite_et_s_y_tient(cle, durees, attendus):
    banc = Banc()
    banc.rendre(durees, 3000, cle)
    assert [c for _, c in banc.changements] == attendus
    assert banc.changements[-1][0] < .3    # deux rendus lents par cran suffisent


def test_e14_1_un_rendu_isole_lent_ne_degrade_pas():
    banc = Banc()
    for _ in range(20):
        banc.rendre(8, 5)
        banc.rendre(900)
    assert banc.changements == []


def test_e14_1_retour_apres_une_charge_passagere():
    banc = Banc()
    banc.rendre(9, 20)
    banc.rendre({0: 70, 1: 35, 2: 15}, 100)    # un autre programme calcule
    assert banc.finesse.cran(REDUIT) == 2
    fin = banc.t
    assert banc.rendre({0: 9, 1: 5, 2: 3}, 200) == 0
    assert [c for _, c in banc.changements] == [1, 2, 1, 0]
    montees = [t for t, _ in banc.changements[2:]]
    assert montees[0] - fin < 1.5 and montees[1] - montees[0] >= 1    # un délai entre deux remontées


def test_e14_1_pas_d_oscillation():
    """Le cran plus fin paraît tenir et ne tient pas : les essais s'espacent de plus en plus."""
    banc = Banc()
    banc.rendre({0: 23, 1: 4}, 30 * 300)
    montees = [t for t, c in banc.changements if c == 0]
    ecarts = [round(b - a) for a, b in zip(montees, montees[1:], strict=False)]
    assert len(montees) < 14 and ecarts == sorted(ecarts) and ecarts[-1] > 30


def test_e14_1_essai_apres_une_prevision_faussee():
    """La charge a cessé entre la descente et la mesure du gain : un essai tardif ramène au plus fin."""
    banc = Banc()
    banc.rendre(100, 2)
    assert banc.rendre(6, 30 * 10) == 1    # gain surévalué : la prévision retient
    assert banc.rendre(6, 30 * 25) == 0


def test_e14_1_chaque_cle_garde_son_reglage():
    banc = Banc()
    banc.rendre({0: 60, 1: 15}, 10)
    assert banc.finesse.cran(REDUIT) == 1 and banc.finesse.cran(AGRANDI) == 0
    assert banc.finesse.cran((False, 'autre')) == 0
