import numpy as np
import pandas as pd

import set_statarb as sa


def _pair(n=900, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2019-01-01", periods=n)
    r50 = rng.normal(0, 0.01, n)
    ou = np.zeros(n)
    for i in range(1, n):                      # mean-reverting mid-cap gap
        ou[i] = 0.9 * ou[i - 1] + rng.normal(0, 0.002)
    log100 = np.cumsum(0.95 * r50) + ou + rng.normal(0, noise, n)
    return pd.DataFrame({"set100": 1000 * np.exp(log100),
                         "set50": 1000 * np.exp(np.cumsum(r50))}, index=dates)


def test_beta_recovered_and_z_bounded():
    frame = sa.build_spread(_pair())
    assert abs(frame["beta"].iloc[-1] - 0.95) < 0.05
    z = sa.zscore(frame["spread"], 20).dropna()
    assert (z.abs() < 4.5).all()


def test_real_reversion_survives_one_day_lag():
    frame, trades = sa.backtest(_pair(), sa.Params(lookback=20, entry=1.5,
                                                   lag=1, cost_bps=0))
    assert len(trades) > 10
    assert frame["pnl"].sum() > 0


def test_signal_waits_for_lag():
    frame, _ = sa.backtest(_pair(), sa.Params(lag=1))
    first = frame["signal"].ne(0).idxmax()
    position = frame["position"]
    assert position.loc[first] == 0
    assert position.shift(-1).loc[first] == frame["signal"].loc[first]


def test_signals_exit_and_stop():
    z = pd.Series([0, 2, 1, 0.2, -0.1, -2, -5, 0])
    out = sa.signals(z, entry=1.5, exit=0.0, stop=4, max_hold=10).tolist()
    assert out == [0, -1, -1, -1, 0, 1, 0, 0]


def test_duplicate_dividend_kept_once_on_drop_day():
    dates = pd.bdate_range("2024-01-22", periods=10)
    relative = pd.Series(0.0, index=dates)
    relative.iloc[3] = -0.025                    # real ex-date
    records = pd.Series([0.2, 0.2], index=[dates[4], dates[6]])
    placed = sa._place_dividends(records, relative)
    assert placed.to_dict() == {dates[3]: 0.2}
