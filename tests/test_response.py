import numpy as np
import pandas as pd

from pce68.model.response import PriceResponse


def data(n=400):
    """z = one variable (a); exact effect of level d: slope a * d (in €/MWh per MW)."""
    rng = np.random.default_rng(0)
    Z = pd.DataFrame({"a": rng.uniform(0.005, 0.02, n)})
    levels = np.array([-8000.0, -3000.0, -1000.0, 0.0, 1000.0, 3000.0, 8000.0])
    dp = Z["a"].to_numpy()[:, None] * levels[None, :]
    return Z, levels, dp


def test_evaluator_zero_continuous_and_increasing():
    Z, levels, dp = data()
    ev = PriceResponse(["a"], max_iter=60, min_samples_leaf=10).fit(Z, levels, dp).evaluator(Z)
    n = len(Z)
    assert np.abs(ev(np.zeros(n))).max() < 1e-9                        # no batteries, no effect
    d = np.linspace(-9000, 9000, 181)
    values = np.stack([ev(np.full(n, x)) for x in d])                   # (181, n)
    assert (np.diff(values, axis=0) >= -1e-9).all()                     # increasing in d
    assert np.abs(np.diff(values, axis=0)).max() < 0.2 * np.abs(values).max()  # no large jumps
    np.testing.assert_allclose(ev(np.full(n, 20000.0)), ev(np.full(n, 8000.0)))  # flat outside the range


def test_evaluator_learns_the_effect():
    Z, levels, dp = data()
    ev = PriceResponse(["a"], max_iter=200, min_samples_leaf=5).fit(Z, levels, dp).evaluator(Z)
    true = Z["a"].to_numpy() * 2000.0
    assert np.abs(ev(np.full(len(Z), 2000.0)) - true).mean() < 0.15 * true.mean()


def test_damped_scales_the_response():
    import pytest

    from pce68.model.response import damped

    ev = lambda d: 0.01 * np.asarray(d)  # noqa: E731
    assert damped(ev, 1.0) is ev
    np.testing.assert_allclose(damped(ev, 0.5)(np.array([1000.0, -2000.0])), [5.0, -10.0])
    np.testing.assert_allclose(damped(ev, 0.0)(np.array([1000.0])), [0.0])
    with pytest.raises(ValueError):
        damped(ev, 1.5)
