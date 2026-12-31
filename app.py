import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import streamlit as st

from dispatch import Battery, schedule

ROOT = Path(__file__).parent
DATA = json.loads((ROOT / "results.json").read_text())
ink, blue, teal, amber = "#142c46", "#3359c4", "#00776d", "#b84318"
plt.rcParams.update(
    {
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": "#b3c2d0",
        "axes.labelcolor": ink,
        "xtick.color": ink,
        "ytick.color": ink,
        "text.color": ink,
        "axes.titleweight": "bold",
        "axes.titlepad": 14,
        "figure.dpi": 125,
        "legend.frameon": False,
    }
)


def axes(title, ylabel):
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    ax.grid(axis="y", color="#e2e8ee")
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", fontsize=15)
    ax.set_ylabel(ylabel)
    return fig, ax


def figure():
    fig, ax = axes(
        "How much does perfect price information buy?", "Cumulative modeled margin (€)"
    )
    for key, label, color in [
        ("net", "Full foresight", blue),
        ("pair", "One pair with foresight", amber),
        ("forecast_net", "Historical forecast", teal),
    ]:
        y = np.cumsum([r[key] for r in DATA["days"]])
        ax.plot(np.arange(1, len(y) + 1), y, color=color, label=label, lw=2.4)
    ax.legend(loc="upper left")
    ax.set_xlabel("Complete market days in 2019  ·  Germany–Luxembourg")
    return fig


def main():
    st.set_page_config(page_title="Battery dispatch")
    st.caption("ENERGY SYSTEMS   /   DAY-AHEAD MARKET")
    st.title("The value of foresight")
    st.write(
        "2019 price replay with a 1 MW / 2 MWh battery. Historical bids use only earlier days. The two upper curves use realized prices to plan."
    )
    st.pyplot(figure())
    st.subheader("Stress-test the optimizer")
    st.write(
        "Change a synthetic midday price trough and the throughput cost. Each run solves a fresh mixed-integer schedule."
    )
    low = st.slider("Midday price (€/MWh)", -150, 80, -25)
    cost = st.slider("Wear cost per MWh charged or discharged (€)", 0, 30, 5)
    prices = np.repeat([32, 68, low, 46, 87, 42], [6, 4, 5, 3, 3, 3])
    plan = schedule(prices, Battery(cost=cost))
    a, b = st.columns(2)
    a.metric("Scenario margin", f"€{plan['net_eur']:.2f}")
    b.metric("Grid throughput", f"{plan['throughput_mwh']:.2f} MWh")
    fig, ax = axes("Charge, discharge and stored energy", "Average power (MW)")
    t = np.arange(24)
    ax.bar(t + 0.5, plan["charge"], color=teal, label="Charge")
    ax.bar(t + 0.5, -np.array(plan["discharge"]), color=amber, label="Discharge")
    ax.set(xlabel="Hour", xticks=np.arange(0, 25, 3), ylim=(-1.5, 1.5))
    ax.legend(ncol=2, loc="upper left")
    right = ax.twinx()
    right.plot(np.arange(25), [1.0] + plan["soc"], color=blue, lw=2)
    right.set_ylim(-0.1, 2.4)
    right.set_ylabel("Stored energy (MWh)", color=blue)
    st.pyplot(fig)
    st.caption(
        "Positive bars draw power. The battery ends at 1 MWh. Simulated economics exclude fees and capital costs."
    )
    plt.close("all")


if __name__ == "__main__":
    main()
