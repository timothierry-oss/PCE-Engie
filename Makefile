# One target per stage of the pipeline; same commands as the README and the fiches (fiches/).
# Needs: uv, and `export UV_PROJECT_ENVIRONMENT="$$HOME/.venvs/pce68"` in the shell profile.
# Durations measured on a MacBook M1 (8 GB) on 26/11/2026.
RUN = uv run python
JOBS ?= 1    # variants of the uncertainty grid run at the same time: make uncertainty JOBS=2

.PHONY: all data validation simulation models forecast sensitivity profitability uncertainty precision \
	exploratory test lint

all: data validation simulation models forecast sensitivity profitability uncertainty

# public data: OMIE prices (~11 min the first time), curves (~18 min, 8 GB downloaded), ESIOS (~10 min), gas/CO2
data:
	$(RUN) scripts/01_download_omie.py
	$(RUN) scripts/02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1
	$(RUN) scripts/07_download_fundamentals.py
	$(RUN) scripts/09_download_fuels.py

# reading of the curves against the published price (needs the validation days, see fiches/03)
validation:
	$(RUN) scripts/03_validate_curves.py --day 2025-05-15 2026-02-18 2026-09-02 2026-09-13

# stage 1: fleets on the historical curves (~2.5 min)
simulation:
	$(RUN) scripts/08_simulate_grid.py
	$(RUN) scripts/08_simulate_grid.py --start 2025-10-01 --end 2025-12-31

# stage 2: emulators and price response (~10 min)
models:
	$(RUN) scripts/10_impact_model.py
	$(RUN) scripts/10_impact_model.py --periods 2026-01-01:2026-11-12
	$(RUN) scripts/11_compare_models.py
	$(RUN) scripts/13_price_response.py

# stage 3 on the CONFIDENTIAL ENGIE forecast (data/forecast_base_case.xlsx needed; ~35 min)
forecast:
	$(RUN) scripts/12_adjust_forecast.py
	$(RUN) scripts/14_lp_forecast.py
	$(RUN) scripts/14_lp_forecast.py --duration 4
	$(RUN) scripts/14_lp_forecast.py --damping 0.75 --gw 5 10 17
	$(RUN) scripts/14_lp_forecast.py --damping 0.5 --gw 5 10 17

# sensitivities: learning period of the price response (two disjoint periods: public validation in
# reports/response/train*, then the CONFIDENTIAL forecast) and a daily LP horizon (phases 3.3 and 3.4; ~27 min)
sensitivity:
	$(RUN) scripts/13_price_response.py --train 2025-10-01:2026-04-30 --test 2026-05-01:2026-11-12
	$(RUN) scripts/13_price_response.py --train 2026-05-01:2026-11-12 --test 2025-10-01:2026-04-30
	$(RUN) scripts/14_lp_forecast.py --gw 5 10 17 --response 20251001_20261112_train20251001_20260430
	$(RUN) scripts/14_lp_forecast.py --gw 5 10 17 --response 20251001_20261112_train20260501_20261112
	$(RUN) scripts/14_lp_forecast.py --horizon day
	$(RUN) scripts/14_lp_forecast.py --horizon day --duration 4

profitability:
	$(RUN) scripts/15_profitability.py
	$(RUN) scripts/15_profitability.py --duration 4

# phase 5 on the CONFIDENTIAL forecast: 24 variants of script 14 (storage already in the forecast x damping x
# duration x horizon; resumable: finished variants are skipped), then the maximum supportable cost and
# the summary (fiches/16_uncertainty.md). Night run, Mac plugged in, lid open:
#   caffeinate -is make uncertainty JOBS=2      (2 h 19 min measured on 30/11/2026; ~3.5 h with JOBS=1)
uncertainty:
	$(RUN) scripts/run_uncertainty.py --jobs $(JOBS)
	$(RUN) scripts/15_profitability.py --uncertainty
	$(RUN) scripts/16_uncertainty.py

# precision of the equilibrium: the central 2 h case with LP tranches twice finer, 2027 and 2030 (~5 min);
# script 16 compares it with the grid (config uncertainty.precision)
precision:
	$(RUN) scripts/14_lp_forecast.py --years 2027 2030 --step-gw 0.125

# exploratory outputs (independent of the rest)
exploratory:
	$(RUN) scripts/04_export_excel.py
	$(RUN) scripts/05_simulate_batteries.py
	$(RUN) scripts/06_simulate_lp.py
	$(RUN) scripts/06_simulate_lp.py --start 2026-01-01 --end 2026-11-12

test:
	$(RUN) -m pytest -q

lint:
	uv run ruff check .
