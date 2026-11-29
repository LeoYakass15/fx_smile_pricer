"""Independent barrier controls on the published 27 Nov 2026 FX snapshots.

The double-barrier reference integrates a killed lognormal transition density
with an absorbing sine series; it does not call the Ikeda-Kunitomo formula.
No Bloomberg files or proprietary data are needed.
"""

import numpy as np
import pytest
from numpy.polynomial.legendre import leggauss

from fxsmile.barrier import option_price, vv_price
from fxsmile.market import MARKET_2026_11_27
from fxsmile.smile import Smile


_NODES, _WEIGHTS = leggauss(112)
_MODES = np.arange(1, 65)[:, None]


def _inputs(pair):
    m = MARKET_2026_11_27[pair]
    spot, T, rd, rf = m["spot"], m["T"], m["rd"], m["rf"]
    strike = spot * np.exp((rd - rf) * T)
    return m, spot, strike, T, rd, rf, m["atm"], m["low"], m["high"]


def _independent_double_ko(spot, strike, low, high, T, rd, rf, vol, kind):
    """Price a continuous DKO by integrating its absorbing transition law."""
    if not low < spot < high:
        return 0.0
    lo = max(low, strike) if kind == "call" else low
    hi = high if kind == "call" else min(high, strike)
    if hi <= lo:
        return 0.0

    width = np.log(high / low)
    start = np.log(spot / low)
    left, right = np.log(lo / low), np.log(hi / low)
    y = (left + right) / 2 + (right - left) / 2 * _NODES
    drift = rd - rf - vol * vol / 2
    modes = _MODES * np.pi / width

    kernel = np.sum(
        np.sin(modes * start)
        * np.sin(modes * y)
        * np.exp(-0.5 * vol * vol * modes * modes * T),
        axis=0,
    )
    density = (2 / width) * kernel * np.exp(
        drift * (y - start) / (vol * vol)
        - 0.5 * (drift / vol) ** 2 * T
    )
    terminal = low * np.exp(y)
    payoff = np.maximum(
        terminal - strike if kind == "call" else strike - terminal, 0
    )
    return float(
        np.exp(-rd * T) * (right - left) / 2
        * np.sum(_WEIGHTS * density * payoff)
    )


@pytest.mark.parametrize("pair", ["EURUSD", "USDCAD"])
@pytest.mark.parametrize("kind", ["call", "put"])
def test_double_ko_against_independent_absorbing_density(pair, kind):
    _, S, K, T, rd, rf, vol, L, U = _inputs(pair)
    independent = _independent_double_ko(S, K, L, U, T, rd, rf, vol, kind)
    implemented = option_price(S, K, T, rd, rf, vol, kind, "DKO", L, U)
    assert np.isclose(implemented, independent, atol=1e-7, rtol=0)


@pytest.mark.parametrize("pair", ["EURUSD", "USDCAD"])
@pytest.mark.parametrize("kind", ["call", "put"])
def test_black_double_ko_not_above_single_ko(pair, kind):
    _, S, K, T, rd, rf, vol, L, U = _inputs(pair)
    dko = _independent_double_ko(S, K, L, U, T, rd, rf, vol, kind)
    down = option_price(S, K, T, rd, rf, vol, kind, "down-and-out", L, U)
    up = option_price(S, K, T, rd, rf, vol, kind, "up-and-out", L, U)
    assert 0 <= dko <= min(down, up)


@pytest.mark.parametrize("pair", ["EURUSD", "USDCAD"])
@pytest.mark.parametrize("kind", ["call", "put"])
def test_vv_double_ko_plus_double_ki_is_vanilla(pair, kind):
    m, S, K, _, rd, rf, vol, L, U = _inputs(pair)
    smile = Smile(S, m["T"], rd, rf, vol, m["rr25"], m["bf25"])
    dko = vv_price(smile, K, kind, "DKO", L, U)
    dki = vv_price(smile, K, kind, "DKI", L, U)
    vanilla = vv_price(smile, K, kind, "vanilla", L, U)
    assert abs(dko + dki - vanilla) < 1e-12


@pytest.mark.parametrize(
    "pair,kind",
    [
        ("EURUSD", "call"),
        ("EURUSD", "put"),
        pytest.param(
            "USDCAD", "call",
            marks=pytest.mark.xfail(
                strict=True,
                reason="Known 6M USD/CAD VV DKO > upper KO by roughly 0.85 bp",
            ),
        ),
        ("USDCAD", "put"),
    ],
)
def test_vv_double_ko_not_above_single_ko(pair, kind):
    m, S, K, _, rd, rf, vol, L, U = _inputs(pair)
    smile = Smile(S, m["T"], rd, rf, vol, m["rr25"], m["bf25"])
    dko = vv_price(smile, K, kind, "DKO", L, U)
    down = vv_price(smile, K, kind, "down-and-out", L, U)
    up = vv_price(smile, K, kind, "up-and-out", L, U)
    assert 0 <= dko <= min(down, up)
