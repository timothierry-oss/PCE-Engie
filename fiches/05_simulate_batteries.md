# 05 · Simuler un parc de batteries sur un jour (`scripts/05_simulate_batteries.py`)

**À quoi il sert.** Une démonstration pédagogique sur un jour, le 15/05/2025 par défaut. On ajoute 0, 2, 5, 10 puis 17 GW de batteries sur les courbes OMIE, et on regarde le prix avant et après ainsi que les courbes déplacées.

**Entrées.** Les courbes du jour (script 02) et `config/base.yaml`, section `simulation`.

**Sorties** (dans `reports/simulation/`).
- `prices_*.csv` et `summary_*.csv`.
- `profile_*.png` (le prix de la journée), `curves_*.png` (les courbes avant et après) et `summary_*.png`.
- Un classeur `simulation_*.xlsx`.

**Hypothèses** (en tête de `pce68.dispatch.fleet`).
- Le parc est découpé en tranches de 250 MW. Chacune fait au mieux un cycle dans la journée, en voyant les prix laissés par les précédentes.
- Prévision parfaite des prix.
- Le reste du marché ne réagit pas aux batteries.

**Commande.** `uv run python scripts/05_simulate_batteries.py [--day 2025-05-15 --gw 0 5 17] [--from-csv]`

**Durée.** 2 s.
