"""Historical battery scheduling on German and Luxembourg day-ahead prices."""

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

ROOT = Path(__file__).parent
URL = "https://data.open-power-system-data.org/time_series/2020-10-06/time_series_60min_singleindex.csv"
SHA = "6a7f2bc571314cbf9c321cc03437691cd4be95c3a6f075e60ff99e8035c704c8"


@dataclass(frozen=True)
class Battery:
    capacity: float = 2.0
    initial: float = 1.0
    power: float = 1.0
    efficiency: float = 0.95
    cost: float = 5.0
    cycles: float = 1.0

    def __post_init__(self):
        if not np.isfinite(list(vars(self).values())).all() or not (
            0 <= self.initial <= self.capacity
            and self.capacity > 0
            and self.power > 0
            and 0 < self.efficiency <= 1
            and self.cost >= 0
            and self.cycles >= 0
        ):
            raise ValueError("Invalid asset parameters")


def market_days(file=None):
    if file is None:
        file = ROOT / ".cache" / "opsd.csv"
        if not file.exists():
            file.parent.mkdir(exist_ok=True)
            with urlopen(URL, timeout=120) as conn:
                data = conn.read(120_000_000)
            if hashlib.sha256(data).hexdigest() != SHA:
                raise ValueError("Unexpected OPSD release")
            file.write_bytes(data)
    if hashlib.sha256(Path(file).read_bytes()).hexdigest() != SHA:
        raise ValueError("Price data checksum failed")
    col = "DE_LU_price_day_ahead"
    df = pd.read_csv(file, usecols=["utc_timestamp", col])
    df.index = pd.to_datetime(df.utc_timestamp, utc=True).dt.tz_convert("Europe/Berlin")
    year = df.loc["2019", col]
    expected = pd.date_range(
        "2019-01-01", "2020-01-01", tz="Europe/Berlin", freq="h", inclusive="left"
    )
    if not year.index.equals(expected):
        raise ValueError("Missing or repeated timestamp")
    return year.groupby(year.index.date)


def validate(p, b, c, d, strict=True, tol=1e-6):
    """Recompute state and cash flows independently of solver variables."""
    if not (p.shape == c.shape == d.shape and np.isfinite([p, c, d]).all()):
        raise ValueError("Invalid schedules")
    if min(c.min(), d.min()) < -tol or max(c.max(), d.max()) > b.power + tol:
        raise ValueError("Power constraint failed")
    if strict and np.any(np.minimum(c, d) > tol):
        raise ValueError("Simultaneous charging and discharging")
    soc = b.initial + np.cumsum(b.efficiency * c - d / b.efficiency)
    if (
        soc.min() < -tol
        or soc.max() > b.capacity + tol
        or abs(soc[-1] - b.initial) > tol
    ):
        raise ValueError("State of charge constraint failed")
    if b.efficiency * c.sum() > b.capacity * b.cycles + tol:
        raise ValueError("Cycle budget failed")
    return {
        "net_eur": float(p @ (d - c) - b.cost * (c + d).sum()),
        "throughput_mwh": float((c + d).sum()),
        "overlap_hours": int(np.sum(np.minimum(c, d) > tol)),
        "soc": soc.tolist(),
    }


def schedule(prices, b=Battery(), relax=False):
    """Solve the hourly problem with HiGHS. Mode variables separate charge and discharge."""
    p = np.asarray(prices, dtype=float)
    if p.ndim != 1 or not 1 <= p.size <= 25 or not np.isfinite(p).all():
        raise ValueError("Expected 1 to 25 finite hourly prices")
    n = len(p)
    eye = np.eye(n)
    zero = np.zeros_like(eye)
    lower = np.tril(np.ones_like(eye))
    capacity = np.hstack([b.efficiency * lower, -lower / b.efficiency, zero])
    gates = np.block([[eye, zero, -b.power * eye], [zero, eye, b.power * eye]])
    constraints = [
        LinearConstraint(capacity, -b.initial, b.capacity - b.initial),
        LinearConstraint(capacity[-1], 0.0, 0.0),
        LinearConstraint(gates, -np.inf, np.repeat([0.0, b.power], n)),
        LinearConstraint(
            np.r_[np.full(n, b.efficiency), np.zeros(2 * n)],
            -np.inf,
            b.capacity * b.cycles,
        ),
    ]
    result = milp(
        np.r_[p + b.cost, b.cost - p, np.zeros(n)],
        integrality=np.r_[np.zeros(n * 2), np.full(n, int(not relax))],
        bounds=Bounds(0, np.repeat([b.power, b.power, 1.0], n)),
        constraints=constraints,
        options={"mip_rel_gap": 1e-9},
    )
    if not result.success:
        raise RuntimeError(result.message)
    c, d, _ = np.split(result.x, 3)
    checked = validate(p, b, c, d, strict=not relax)
    if not np.isclose(-result.fun, checked["net_eur"], atol=1e-5):
        raise RuntimeError("Independent cash flow check failed")
    return {**checked, "charge": c.tolist(), "discharge": d.tolist()}


def best_pair(prices, b=Battery()):
    """Strong baseline: best one-hour buy and sell, in either order, or idle."""
    p = np.asarray(prices)
    i, j = np.indices((len(p), len(p)))
    stored = np.minimum(
        np.where(i < j, b.capacity - b.initial, b.initial),
        min(b.power * b.efficiency, b.capacity * b.cycles),
    )
    margins = stored * ((p[j] - b.cost) * b.efficiency - (p[i] + b.cost) / b.efficiency)
    return max(0.0, float(np.max(np.where(i != j, margins, 0.0))))


def bid_prices(date, hours, history):
    """Median by wall-clock hour over four prior matching weekdays. Fall back to yesterday."""

    def available(lags):
        return [
            history[date - timedelta(days=i)]
            for i in lags
            if date - timedelta(days=i) in history
        ]

    candidates = available([7, 14, 21, 28]) or available([1])
    if not candidates:
        return None
    return np.median(candidates, axis=0)[hours]


def replay(path=None):
    days = []
    missing = []
    history = {}
    for date, block in market_days(path):
        prices = block.to_numpy()
        if not np.isfinite(prices).all():
            missing.append(date.isoformat())
            continue
        forecast = bid_prices(date, block.index.hour, history)
        if forecast is None:
            realized = 0.0
        else:
            bid = schedule(forecast)
            realized = validate(
                prices, Battery(), np.array(bid["charge"]), np.array(bid["discharge"])
            )["net_eur"]
        history[date] = (
            block.groupby(block.index.hour)
            .mean()
            .reindex(range(24))
            .interpolate()
            .to_numpy()
        )
        plan = schedule(prices)
        pair = best_pair(prices)
        if plan["net_eur"] + 1e-5 < pair:
            raise RuntimeError("Feasible baseline exceeds optimum")
        free = schedule(prices, Battery(cost=0))
        relaxed = schedule(prices, Battery(cost=0), relax=True)
        gap = relaxed["net_eur"] - free["net_eur"]
        row = {
            "date": date.isoformat(),
            "hours": len(prices),
            "negative": int((prices < 0).sum()),
            "forecast_net": realized,
            "net": plan["net_eur"],
            "pair": pair,
            "throughput": plan["throughput_mwh"],
            "zero_cost_milp": free["net_eur"],
            "zero_cost_lp": relaxed["net_eur"],
            "overlap": relaxed["overlap_hours"],
        }
        if gap < -1e-5 or realized > plan["net_eur"] + 1e-5:
            raise RuntimeError("Invalid optimality bound")
        row["relaxation_gap"] = gap
        days.append(row)
    summary = {
        k: sum(day[k] for day in days)
        for k in (
            "net",
            "forecast_net",
            "pair",
            "throughput",
            "negative",
            "hours",
            "overlap",
        )
    }
    summary.update(
        days=len(days),
        missing=missing,
        worst_relaxation_gap=max(r["relaxation_gap"] for r in days),
        loss_days=sum(r["forecast_net"] < -1e-6 for r in days),
    )
    stress = {
        "synthetic_prices": [-90.0],
        "lp": schedule([-90.0], Battery(cost=0), relax=True),
        "milp": schedule([-90.0], Battery(cost=0)),
    }
    return {"summary": summary, "stress": stress, "days": days}


if __name__ == "__main__":
    result = replay()
    print(result["summary"])
    (ROOT / "results.json").write_text(
        json.dumps(result, allow_nan=False, indent=2) + "\n"
    )
