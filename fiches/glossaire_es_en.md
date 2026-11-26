# Glossaire : anciens noms espagnols → nouveaux noms anglais

Le code a été traduit en anglais le 26/11/2026, sur la branche `ameliorations-equipe`. Les calculs n'ont pas changé. Ce glossaire aide à retrouver un nom dans le code ou dans une ancienne note.

## Modules (`src/pce68/`)

| Avant | Après |
|---|---|
| `data/curvas.py` | `data/curves.py` |
| `features/regimenes.py` | `features/regimes.py` |
| `dispatch/flota.py` | `dispatch/fleet.py` |
| `dispatch/equilibrio.py` | `dispatch/equilibrium.py` |
| `modelo/impacto.py` | `model/impact.py` |
| `modelo/prevision.py` | `model/forecast.py` |
| `modelo/respuesta.py` | `model/response.py` |
| (nouveau) | `data/versions.py` (versions .2, .3 des fichiers OMIE corrigés) |

Les modules `omie.py`, `esios.py`, `mibgas.py`, `metrics.py`, `battery.py`, `lp.py` et `excel.py` gardent leur nom.

## Scripts (`scripts/`)

| Avant | Après |
|---|---|
| `01_descarga_omie.py` | `01_download_omie.py` |
| `02_descarga_curvas.py` | `02_download_curves.py` |
| `03_valida_curvas.py` | `03_validate_curves.py` |
| `04_exporta_excel.py` | `04_export_excel.py` |
| `05_simula_baterias.py` | `05_simulate_batteries.py` |
| `06_simula_lp.py` | `06_simulate_lp.py` |
| `07_descarga_fundamentales.py` | `07_download_fundamentals.py` |
| `08_simula_rejilla.py` | `08_simulate_grid.py` |
| `09_descarga_combustibles.py` | `09_download_fuels.py` |
| `10_modelo_impacto.py` | `10_impact_model.py` |
| `11_compara_modelos.py` | `11_compare_models.py` |
| `12_ajusta_prevision.py` | `12_adjust_forecast.py` |
| `13_respuesta_precio.py` | `13_price_response.py` |

Options en ligne de commande :

| Avant | Après |
|---|---|
| `--desde` / `--hasta` | `--start` / `--end` |
| `--cada` | `--every` |
| `--dia` | `--day` |
| `--paso-mw` | `--step-mw` |
| `--desde-csv` | `--from-csv` |
| `--desde-panel` | `--from-panel` |
| `--modelos` / `--objetivos` / `--ponderaciones` | `--models` / `--targets` / `--weightings` |
| `--periodos` | `--periods` |
| `--buscar` | `--search` |
| `--anios` | `--years` |
| `--guardar-raw` | `--keep-raw` |

## Sections de `config/base.yaml`

| Avant | Après |
|---|---|
| `datos` (`desde`, `hasta`) | `data` (`start`, `end`) |
| `bateria` (`duracion_horas`, `eficiencia_ida_vuelta`, `ciclos_maximos_anuales`) | `battery` (`duration_hours`, `round_trip_efficiency`, `max_cycles_per_year`) |
| `simulacion` (`dia`, `escenarios_gw`, `paso_mw`) | `simulation` (`day`, `scenarios_gw`, `step_mw`) |
| `simulacion_lp` (`carga_bordes`, `dias_descartados`, `penalizacion_eur_mwh`) | `simulation_lp` (`boundary_charge`, `boundary_days_dropped`, `penalty_eur_mwh`) |
| `rejilla` (`umbral_ratio_eur_mwh`) | `grid` (`ratio_threshold_eur_mwh`) |
| `modelo` (`periodos`, `fundamentales`, `ponderaciones: [ninguna, p0_cuadrado]`) | `model` (`periods`, `fundamentals`, `weightings: [none, p0_squared]`) |
| `comparacion` (`entrenamientos`, `modelos`) | `comparison` (`trainings`, `models`) |
| `prevision` (`archivo`, `salida`, `entrenamiento`, `respuesta_modelo`, `supuestos`) | `forecast` (`file`, `output`, `training`, `response_model`, `assumptions`) |
| `respuesta` (`niveles_gw`, `validacion_desde`, `validacion_gw`, `paso_gw`) | `response` (`levels_gw`, `validation_start`, `validation_gw`, `step_gw`) |
| `combustibles` | `fuels` |
| `fundamentales` (`indicadores`) | `fundamentals` (`indicators`) |

## Fichiers de données (`data/processed/`)

| Avant | Après |
|---|---|
| `precios_omie.parquet` | `omie_prices.parquet` |
| `curvas/curvas_AAAAMMJJ.parquet` | `curves/curves_YYYYMMDD.parquet` |
| `fundamentales.parquet` | `fundamentals.parquet` |
| `combustibles.parquet` | `fuels.parquet` |
| `predicciones_cv_*.parquet` | `cv_predictions_*.parquet` |
| `modelo_impacto_*.joblib` | `impact_model_*.joblib` |
| `respuesta_precio_*.joblib`, `respuesta_dp_*.npz` | `price_response_*.joblib`, `response_dp_*.npz` |
| `prevision_ajustada/` | `forecast_adjusted/` |
| `prevision_lp/` | `forecast_lp/` |

`panel_bess_*.parquet` garde son nom.

## Sorties (`reports/`)

| Avant | Après |
|---|---|
| `analisis_exploratorio.xlsx` | `exploratory_analysis.xlsx` |
| `simulacion/` (`precios_`, `resumen_`, `perfil_`, `curvas_`, `simulacion_`) | `simulation/` (`prices_`, `summary_`, `profile_`, `curves_`, `simulation_`) |
| `simulacion_lp/` (`cuartos_`, `dias_`, `tramos_`, `resumen_`, `perfil_`, `carga_`, `bateria_`) | `simulation_lp/` (`quarter_hours_`, `days_`, `tranches_`, `summary_`, `profile_`, `charge_`, `battery_`) |
| `rejilla/` (`resumen_gw_`, `rejilla_`, `ratio_hora_`) | `grid/` (`summary_gw_`, `grid_`, `ratio_by_hour_`) |
| `modelo/` (`metricas_`, `metricas_por_mes_`, `por_gw_`, `modelo_gw_`, `modelo_hora_`, `coeficientes_`) | `model/` (`metrics_`, `metrics_by_month_`, `by_gw_`, `model_gw_`, `model_by_hour_`, `coefficients_`) |
| `modelo/comparacion/` | `model/comparison/` |
| `respuesta/` | `response/` |
| `validacion/validacion_curvas.csv` | `validation/curve_validation.csv` |

## Colonnes et notions les plus courantes

| Avant | Après |
|---|---|
| `precio_es`, `precio_pt`, `resolucion_min` | `price_es`, `price_pt`, `resolution_min` |
| `dia`, `dia_local`, `mes` | `day`, `local_day`, `month` |
| courbes : `lado` (`oferta` / `demanda`), `precio`, `potencia_mw`, `tipologia`, `casada` | `side` (`supply` / `demand`), `price`, `mw`, `bid_type`, `matched` |
| `complejas="casadas"` / `"ofertadas"` / `"no"` | `complex_bids="matched"` / `"offered"` / `"excluded"` |
| panel : `precio_base`, `precio_parque`, `mw_parque`, `carga_mwh`, `analizado` | `base_price`, `fleet_price`, `fleet_mw`, `stored_mwh`, `analysed` |
| fondamentaux : `demanda`, `eolica`, `solar_fv`, `solar_termica`, `hidraulica`, `ciclo_combinado`, `cogeneracion`, `intercambios`, `bombeo_consumo`, `bombeo_turbinacion`, `demanda_residual` | `demand`, `wind`, `solar_pv`, `solar_thermal`, `hydro`, `combined_cycle`, `cogeneration`, `net_imports`, `pumped_consumption`, `pumped_generation`, `residual_demand` |
| régimes : `crisis_gas`, `excepcion_iberica`, `normalizacion` | `gas_crisis`, `iberian_exception`, `normalisation` |
| tramo, parque, foto, brecha | tranche, fleet, snapshot, gap |

## Fonctions principales

| Avant | Après |
|---|---|
| `omie.parsear`, `descargar`, `consolidar` | `omie.parse`, `download`, `consolidate` |
| `curvas.parsear_curvas`, `cargar`, `precio_equilibrio`, `CurvasPreparadas`, `preparar`, `preparar_dias`, `precios` | `curves.parse_curves`, `load`, `clearing_price`, `PreparedCurves`, `prepare`, `prepare_days`, `prices` |
| `battery.ciclo_optimo` | `battery.optimal_cycle` |
| `flota.ciclo`, `despacho` | `fleet.cycle`, `dispatch` |
| `lp.despacho_lp` (`fotos_mw`) | `lp.dispatch_lp` (`snapshots_mw`) |
| `equilibrio.equilibrio_exacto`, `equilibrio_parque`, `precios_marginales`, `segmentos` | `equilibrium.exact_equilibrium`, `fleet_equilibrium`, `marginal_prices`, `segments` |
| `impacto.tabla_aprendizaje`, `columnas_z`, `validacion_por_mes`, `metricas`, `por_gw`, `precio_predicho`, `ajusta_prevision` | `impact.learning_table`, `z_columns`, `monthly_cv`, `error_metrics`, `by_gw`, `predicted_price`, `adjust_forecast` |
| `RidgeImpacto`, `GBMImpacto` | `RidgeImpact`, `GBMImpact` |
| `respuesta.RespuestaPrecio` (`evaluador`), `tabla_respuesta` | `response.PriceResponse` (`evaluator`), `response_table` |
| `prevision.lee_prevision`, `a_horario`, `a_cuartos`, `a_horas`, `cobertura`, `supuestos_fijos` | `forecast.read_forecast`, `to_hourly`, `to_quarter_hours`, `to_hours`, `coverage`, `fixed_assumptions` |
| `regimenes.anotar`, `resumen` | `regimes.annotate`, `summary` |
