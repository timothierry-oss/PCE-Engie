# PCE 68 · ENGIE España: battery-driven price cannibalisation in Spain

Projet Commande Entreprise no. 68 (IMT Atlantique, 2026-2027), for the Data, AI & Advanced Analytics team of ENGIE SEM Iberia. French version: [README.md](README.md).

**Question.** How does a large battery deployment change Spanish day-ahead prices (OMIE), and therefore a battery's revenue? The project follows the client's three-stage roadmap:
1. Simulate the effect of an X GW fleet on OMIE's historical supply and demand curves.
2. Learn an approximation of that simulator.
3. Apply the approximation to ENGIE's 2027-2040 price forecast.

## Main assumptions

- **ENGIE's forecast is assumed to contain no batteries.** It is the "0 GW" world, and a scenario of X GW means X GW installed in total in Spain. This is an open question to ENGIE. Our checks of the forecast show a midday surplus that is never given back, and positive prices in those hours after 2030. Both hint at flexible demand already being in the forecast.
- **Batteries are scheduled by a linear programme (LP)** that respects energy, power and a budget of about one cycle per day. The round-trip efficiency is 0.85 (assumed) and the default duration is 2 h. The LP has perfect foresight of prices over the optimised period (a month by default, a day with `--horizon day`), so the revenue is a **ceiling**.
- **The rest of the market does not react.** Interconnection flows stay fixed, and neither pumped hydro, nor hydro, nor curtailment adjusts to the batteries. The batteries' price effect is therefore probably overestimated.
- **Gas and the energy mix are not levers of the model.** Changing gas in the explanatory variables does not change ENGIE's forecast price, which already carries ENGIE's own gas assumption. A different gas or mix scenario needs another ENGIE forecast file; several cases are supported (`forecast.cases`).
- Every parameter lives in `config/base.yaml` or in the header of its module. Missing ones (PNIEC trajectory, battery costs, discount rate…) are `null`, marked "A FOURNIR", and the code then skips the step and says so.

## Reference chain: "route B" (script 14)

| | Route B (reference): `14_lp_forecast.py` | Cross-check: `12_adjust_forecast.py` |
|---|---|---|
| Principle | An LP schedules the fleet; a **price response** learned from OMIE curves (`13_price_response.py`) says how much the price moves; the equilibrium is computed. | An **emulator** (gradient boosting, `10_impact_model.py`) predicts the price with X GW directly, as in the client's roadmap. |
| Battery schedule | Computed and physically consistent: energy, power and cycles respected | None: the emulator does not say when batteries charge |
| Validation on test months (Aug-Nov 2026), 17 GW, against the curve simulator | Revenue 133.9 vs 144.3 €/MW/day (−7 %), spread 94.0 vs 98.5 €/MWh, price error 8.3 €/MWh | Spread 106.6 vs 98.5 €/MWh, price error 9.7 €/MWh |

Route B is retained for three reasons:
- it yields a consistent charging and discharging schedule, which is needed to compute a revenue on the forecast;
- it validates better on history;
- it handles GW trajectories and battery durations directly.

Script 12 remains a cross-check.

## Sensitivities

| Sensitivity | Command | What it measures |
|---|---|---|
| Damping α (0.75 and 0.5) | `14_lp_forecast.py --damping 0.5 --gw 5 10 17` | Flexibility the curves keep fixed (pumped hydro, hydro, curtailment) would absorb part of the batteries' effect. α is not an estimate: it is a range. |
| Learning period | `13_price_response.py --train … --test …`, then `14_lp_forecast.py --response …` | How much the price response depends on the season it was learned on. |
| Daily horizon | `14_lp_forecast.py --horizon day` | One LP per day: the fleet only knows the next day's prices, as in the day-ahead market, instead of the whole month. A more cautious bound. |
| Duration | `14_lp_forecast.py --duration 4` | 4 h batteries. Only 2 h was validated against the curves. |

Historical validation of the learning period (public data; details in [fiches/13_price_response.md](fiches/13_price_response.md), in French), at 17 GW:
- learning on Oct 2025-Apr 2026 and testing on May-Nov 2026: revenue 13 % below the simulator;
- the other way round: −26 %, i.e. −8 €/MW/day on a low winter revenue;
- reference: −7 %.

The method therefore always underestimates the revenue of large fleets, more so when the tested season was not seen in training. At 2 and 5 GW the difference stays between −8 % and +1 %.

## Uncertainties

ENGIE has not yet answered several questions that change the results. Rather than wait, each unknown becomes a parameter, each parameter a range, and every combination is computed: 24 variants of route B on the 9 GW grid (`make uncertainty`, fiche [16](fiches/16_uncertainty.md), in French). When ENGIE answers, the right cell only has to be read. Script 16 also says which conclusions hold in every variant; the others are classed "depends on…", with the factor responsible.

| Unknown | Why we are not sure | Which way it can play | How the code brackets it |
|---|---|---|---|
| Batteries already in the forecast, B(t) | The forecast's hourly balance does not close: energy appears in the evening with no source, as if batteries were discharging (local checks of the forecast). But the deficit may also come from generation missing from the file. | If the forecast already holds B GW, our X GW scenarios count part of them twice. A scenario of X GW in total then adds only X − B: less added cannibalisation at a given X. **Limit**: the price response was learned on 2025-2026, a market almost without batteries; on a forecast that already holds storage it probably overstates the effect of each GW added. | `forecast.embedded_storage`: `none` (0 GW, baseline), `estimated` (mean daily deficit ÷ battery duration, an **assumed upper bound**, `data/processed/controles/implied_storage.csv`) or `manual` (ENGIE's values, `null` for now). If X ≤ B, the year is marked `already_in_forecast` and not computed. Columns `installed_gw_total` and `added_gw`. |
| Existing flexibility (α) | OMIE's curves keep pumped hydro, hydro, curtailment and interconnections fixed; in reality they would react to the batteries. | The batteries' effect on prices is probably overestimated: α < 1 damps it and raises the revenue per MW. | `response.damping`: 1, 0.75 and 0.5. A sensitivity, not an estimate. |
| Battery duration | Spanish projects are mostly 2 h; only 2 h was validated against the curves. | A 4 h battery shifts more energy per MW: it earns more while the fleet is small but cannibalises more in a large fleet. Script 16 gives the crossover (conclusion 2). | 2 h and 4 h. |
| Price foresight of the batteries | The monthly LP assumes perfect foresight of the month: a revenue ceiling. | The daily LP, which only knows the next day's prices, gives a lower revenue. | Horizon `month` and `day`. |
| GW trajectory | The PNIEC trajectory is still to be provided. | The revenue of a year depends on the GW installed that year. | Year × GW map of script 16: the revenue of any trajectory can be read from it. `forecast.trajectories` is drawn on it as soon as it is filled in. |
| Battery costs | Not provided. | They decide profitability. | Script 15: **maximum supportable cost**, the present value of the revenues of 1 MW commissioned in year Y. ENGIE only has to compare it with its own costs. Discount rates (5, 7 and 9 % real), lifetimes (10 and 15 years) and degradation (0): `economics.calculation_grid`, **calculation assumptions, not data**. Published costs from the literature review go to `economics.published_costs` and are drawn as bands. Revenues stop in 2040: the outputs say how many years of life are covered. |
| Model outside its training domain | After 2030 the forecast leaves the values seen in 2025-2026 by far (more solar and wind, less nuclear). | Unknown: route A (emulator) and route B diverge. | Route A vs route B figure of script 16, with the domain coverage; years with fewer than 50 % of the hours within the domain are hatched "extrapolation". |

Precision of the equilibrium: `make precision` reruns the central case with LP tranches twice finer (0.125 GW) on 2027 and 2030; script 16 compares the revenues at 10 and 17 GW.

## Results app

A local app (Streamlit) makes the results readable without opening the code or the CSV files:

```bash
uv sync --all-groups              # once: installs streamlit (dependency group "app")
uv run streamlit run app/main.py  # opens http://localhost:8501
```

Five pages, all following the scenario picked in the sidebar (B, α, duration, foresight): **Start here** (key
figures, robust conclusions, data status), **Scenarios** (any quantity against the GW or the years, two scenarios
side by side), **Profitability** (maximum supportable cost, your own cost, build now or wait, average or marginal
revenue), **Prices before / after** (average day, one day, and the 2026 back-test on the real curves),
**Uncertainty & checks** (tornado, range, route A against route B, checks). Every chart has a table under it,
downloadable as CSV.

The app reads `data/` at run time and holds no figure. It only listens on `localhost`
(`.streamlit/config.toml`): **never deploy it online**, the results derived from the ENGIE forecast are
confidential. Details (in French): [fiches/app.md](fiches/app.md).

## Set-up (macOS)

```bash
brew install uv
echo 'export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"' >> ~/.zshrc   # environment outside the project
uv sync --all-groups
uv run python -m pytest -q        # tests (not `uv run pytest`)
uv run ruff check .               # lint
```

- **ESIOS token:** one line `ESIOS_TOKEN=...` in `.env` at the project root. The file is git-ignored and must never be committed.
- **ENGIE forecast:** copy it to `data/forecast_base_case.xlsx` (confidential, git-ignored).
- **Location:** keep the project outside iCloud-synced folders (Desktop, Documents).

## Set-up (Windows)

Not tested on a Windows PC: the Python code does not depend on the system; only the set-up and the shortcuts
change. In PowerShell:

```powershell
winget install --id Git.Git -e          # if git is not installed
winget install --id astral-sh.uv -e     # uv, which installs Python 3.11+ itself
# close and reopen PowerShell, then:
mkdir $HOME\Projets; cd $HOME\Projets
git clone https://github.com/timothierry-oss/PCE-Engie.git
cd PCE-Engie
git switch ameliorations-equipe
uv sync --all-groups
uv run python -m pytest -q
uv run streamlit run app/main.py        # results app, http://localhost:8501
```

- **Environment:** no need for `UV_PROJECT_ENVIRONMENT`; uv creates `.venv` in the project (git-ignored).
- **Location:** keep the project outside OneDrive-synced folders (Desktop, Documents), for example in
  `C:\Users\<name>\Projets\`.
- **Data:** it is in the repository; no need to run the downloads again for the tests and the app.
- **`make` shortcuts:** `make` does not exist on Windows. Run the commands of the `Makefile` one by one (they are
  only `uv run python scripts/...`); they are written the same way in PowerShell.
- **Uncertainty grid (one night):** `caffeinate` is Mac-only; turn off sleep in the Windows power settings, or
  leave this run to a Mac.

## Running order

Shortcut: `make all`, or one stage at a time: `make data`, `make validation`, `make simulation`, `make models`, `make forecast`, `make profitability`, `make uncertainty`, `make precision`, `make test`. Durations were measured on a MacBook M1 (8 GB); details per script are in [fiches/](fiches/README.md) (in French).

| Stage | Command `uv run python scripts/…` | Duration |
|---|---|---|
| OMIE prices | `01_download_omie.py` | 11 min the first time |
| OMIE curves | `02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1` | 18 min (8 GB downloaded) |
| Curve validation | `03_validate_curves.py --day … --csv reports/validation/curve_validation.csv` | seconds |
| Exploratory outputs | `04_export_excel.py`, `05_simulate_batteries.py`, `06_simulate_lp.py` | seconds to 1 min |
| ESIOS fundamentals | `07_download_fundamentals.py` | 10 min |
| Fleet grid (stage 1) | `08_simulate_grid.py`, then with `--start 2025-10-01 --end 2025-12-31` | 2 min + 22 s |
| Gas and CO2 | `09_download_fuels.py` | 12 s |
| Emulator (stage 2) | `10_impact_model.py`, then with `--periods 2026-01-01:2026-11-12`; then `11_compare_models.py` | 4.5 + 3 min |
| Price response and validation | `13_price_response.py` | 1.5 min |
| Cross-check (stage 3) | `12_adjust_forecast.py` | 80 s |
| Reference (stage 3) | `14_lp_forecast.py [--scenario grid\|<trajectory>] [--duration 4] [--damping 0.5 --gw 5 10 17]` | 10 min for the 9-GW grid |
| Sensitivities (`make sensitivity`) | `13_price_response.py --train … --test …` (×2), `14_lp_forecast.py --response …` (×2), `14_lp_forecast.py --horizon day [--duration 4]` | 2 + 10 + 15 min |
| Profitability | `15_profitability.py [--duration 4]` | seconds |
| Uncertainties (`make uncertainty`) | `run_uncertainty.py [--jobs 2]`, `15_profitability.py --uncertainty`, `16_uncertainty.py` | 2 h 19 min with `--jobs 2` (measured on 30/11/2026); about 3.5 h without (estimate); `--years 2027` test: 13 min |
| Precision (`make precision`) | `14_lp_forecast.py --years 2027 2030 --step-gw 0.125` | about 5 min |

## Where the outputs are

| Folder | Content | Git |
|---|---|---|
| `reports/` (validation, simulation, simulation_lp, grid, model, response) | Outputs of scripts 03 to 13 (public OMIE, ESIOS, MIBGAS data) | versioned, regenerated by the scripts, never edited by hand |
| `data/processed/forecast_lp/<case>_<duration>h_<scenario>/` | Route B on the ENGIE forecast | **confidential**, ignored |
| `data/processed/forecast_adjusted/<case>/` | Cross-check on the ENGIE forecast | **confidential**, ignored |
| `data/processed/profitability/<case>_<duration>h/` | Average and marginal revenue, maximum supportable cost, break-even, NPV | **confidential**, ignored |
| `data/processed/forecast_lp/uncertainty/<variant>/`, `data/processed/uncertainty/` | Uncertainty grid and its summary (`summary.md`) | **confidential**, ignored |

## Structure

- `src/pce68/` holds the code: `data/` (OMIE, ESIOS, MIBGAS), `dispatch/` (battery, LP, equilibrium), `model/` (emulator, price response, ENGIE forecast), `scenarios.py`, `economics.py` and `units.py`.
- Each module starts with a header describing its assumptions.
- `tests/` holds one test file per module.
- Old Spanish names: [fiches/glossaire_es_en.md](fiches/glossaire_es_en.md).
