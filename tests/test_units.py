import numpy as np
import pandas as pd
import pytest

from pce68.units import DAYS_PER_YEAR, eur_mw_day_to_keur_mw_year, gw_label


def test_eur_per_day_to_keur_per_year():
    assert eur_mw_day_to_keur_mw_year(100.0) == pytest.approx(100 * DAYS_PER_YEAR / 1000)
    np.testing.assert_allclose(eur_mw_day_to_keur_mw_year(np.array([0.0, 1000.0])), [0.0, 365.0])
    s = eur_mw_day_to_keur_mw_year(pd.Series([232.2]))
    assert isinstance(s, pd.Series) and s.iloc[0] == pytest.approx(84.753)


@pytest.mark.parametrize(("gw", "label"), [(5, "5"), (5.0, "5"), (7.5, "7.5"), (12.25, "12.25"), (17, "17")])
def test_gw_label_keeps_old_names_and_decimals(gw, label):
    assert gw_label(gw) == label


def test_gw_label_rejects_nan():
    with pytest.raises(ValueError):
        gw_label(float("nan"))
