# Battery dispatch · What is perfect foresight worth?

A mixed-integer optimization benchmark on **8,737 hourly prices** in the Germany–Luxembourg bidding zone. Compare dispatch based on historical prices with two schedules that see the full day in advance.

**The historical policy captures 38.6% of the modeled upper bound and loses money on 96 days.** A hindsight-only evaluation would conceal most of the forecasting risk.

![Cumulative modeled margin over the 2019 replay](benchmark.png)

| Dispatch rule | Prices available at decision time | Modeled margin |
|---|---|---:|
| Idle | None | €0 |
| Weekly median forecast + MILP | Previous days | €3,155.26 |
| Best single charge/discharge pair or idle | Realized daily prices | €5,617.93 |
| Full MILP | Realized daily prices | €8,181.47 |

The [daily ledger](results.json) includes net margin, throughput and a relaxation audit. The [app](app.py) also solves a synthetic price scenario interactively. Change the midday price and wear cost to see when cycling stops paying.

## Formulation

The 1 MW / 2 MWh store starts and finishes each day at 1 MWh. Hourly grid charge and discharge energies are c and d. A binary mode prevents simultaneous flows. SciPy calls HiGHS to maximize the sum of p(d − c) − 5(c + d) in euros.

- **State** evolves by 0.95c − d/0.95 MWh and stays between 0 and 2 MWh.
- **Cycle cap** limits daily internal charge to 2 MWh, equivalent to one full cycle with the terminal constraint.
- **Forecast** uses the median price for each local hour over up to four previous matching weekdays. During warm-up it uses yesterday or idles. The recorded schedule is evaluated at realized prices. No realized price from the decision day enters this forecast.
- **Independent audit** reconstructs state and cash flows, checks mutually exclusive modes and tests that the full-information optimum dominates feasible alternatives.

## A failure case for continuous relaxation

With wear cost set to zero, the relaxed LP produced **no value gap** in the observed days. A separate synthetic one-hour test at −€90/MWh exposes the issue. The LP makes €4.61 by charging and discharging simultaneously to dissipate energy. The physical model must idle to restore its initial state. The test protects against removing the binary variable on the strength of the historical sample alone.

## Data and scope

[Open Power System Data, Time series 2020-10-06](https://data.open-power-system-data.org/time_series/2020-10-06) · ENTSO-E Transparency Platform · DE_LU_price_day_ahead. The replay verifies the CSV digest, constructs local days from UTC and retains 364 complete days of 2019, including 211 negative hours. March 31 is excluded due to missing values. Both hours of the October clock change are retained and receive the same forecast.

Assumes price-taking, full execution and no fees, capital costs, price impact or ancillary revenue. The €5/MWh throughput penalty is illustrative. Results describe a historical simulation and do not estimate investment returns. The data download is about 94 MB.

## Run locally

Use Python 3.12 in a clean virtual environment. The dashboard and tests work with the checked-in results.

```bash
python -m pip install -r requirements.txt
python -m unittest -v
streamlit run app.py
```

To rebuild the experiment and the chart, run these commands from the repository root.

```bash
python dispatch.py
python -c 'from app import figure; figure().savefig("benchmark.png", dpi=150)'
```

Alternatively, launch the dashboard on [localhost:8501](http://localhost:8501) with Docker.

```bash
docker build -t battery-dispatch .
docker run --rm -p 127.0.0.1:8501:8501 battery-dispatch
```
