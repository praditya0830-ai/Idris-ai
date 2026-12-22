"""Modal on CalculiX: the .dat reader, rigid-body split, Euler reference; no CalculiX here."""
import numpy as np
import pytest

from fea_worker.solvers import modal

DAT = """
     E I G E N V A L U E   O U T P U T

 MODE NO    EIGENVALUE                       FREQUENCY
                                     REAL PART            IMAGINARY PART
                          (RAD/TIME)      (CYCLES/TIME     (RAD/TIME)

      1   0.1662685E+07   0.1289451E+04   0.2052206E+03   0.0000000E+00
      2   0.1662690E+07   0.1289453E+04   0.2052209E+03   0.0000000E+00

     P A R T I C I P A T I O N   F A C T O R S

MODE NO.   X-COMPONENT     Y-COMPONENT     Z-COMPONENT     X-ROTATION     Y-ROTATION     Z-ROTATION

      1   0.0000000E+00   0.1000000E-02   0.2000000E-03   0.0E+00   0.0E+00   0.0E+00

     E F F E C T I V E   M O D A L   M A S S

MODE NO.   X-COMPONENT     Y-COMPONENT     Z-COMPONENT     X-ROTATION     Y-ROTATION     Z-ROTATION

      1   0.0000000E+00   0.9625000E-04   0.1000000E-05   0.0E+00   0.0E+00   0.0E+00
      2   0.0000000E+00   0.1000000E-05   0.9625000E-04   0.0E+00   0.0E+00   0.0E+00
"""


def test_reader_takes_cycles_per_time_and_effective_mass():
    f, eff, _ = modal.parse_dat(DAT)
    assert f == [205.2206, 205.2209]
    assert eff[0][1] == pytest.approx(9.625e-5) and eff[1][2] == pytest.approx(9.625e-5)


def test_rigid_modes_are_split_off():
    rows = modal.modes_from([0.0, 0.3, 1e-4, 205.2, 206.0, 1200.0], [], None)
    assert [r["rigid_body"] for r in rows] == [True, True, True, False, False, False]


def test_euler_reference():
    assert modal.euler_cantilever_f1() == pytest.approx(208.879, abs=1e-3)


def test_model_mass_from_tets():
    class M:
        nodes = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
        tets = np.array([[0, 1, 2, 3]])
    assert modal.model_mass(M(), 6.0) == pytest.approx(1.0)


def test_density_required():
    with pytest.raises(ValueError, match="density"):
        modal._material({"E_mpa": 1, "nu": 0.3})
