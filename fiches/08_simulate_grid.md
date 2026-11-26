# 08 · Grille de parcs sur l'historique, étape 1 du client (`scripts/08_simulate_grid.py`)

**À quoi il sert.** Il simule, sur les vraies courbes OMIE, l'effet de 1, 2, 3, 5, 7,5, 10, 12,5, 15 et 17 GW de batteries. Le résultat est le panel d'apprentissage (p0, p^X) demandé par le client.

**Entrées.** Les courbes (script 02) et `config/base.yaml`, sections `grid`, `simulation_lp` et `battery`.

**Sorties.**
- `data/processed/panel_bess_*.parquet`, le panel d'apprentissage.
- Dans `reports/grid/` :
  - `summary_gw_*.csv` : revenu en €/MW/jour et en k€/MW/an, spread, prix ;
  - les mêmes résultats **par mois** et **par saison** ;
  - les figures `grid_*.png`, `ratio_by_hour_*.png` et `grid_by_month_*.png`.

**Hypothèses.**
- Ce sont celles du script 06.
- Une seule LP est résolue pour le parc de 17 GW, avec une « photo » du parc à chaque puissance de la grille ; comme les tranches ne sont jamais réoptimisées, la photo à 5 GW est exactement le parc de 5 GW simulé seul.

**Résultats clés (2026).**
- Revenu par MW : 232 €/MW/jour à 1 GW, contre 98 à 17 GW.
- À 17 GW, il est inférieur de 84 % en hiver à celui d'un parc de 1 GW, contre 51 % en été.

**Commande.** `uv run python scripts/08_simulate_grid.py`, puis la même commande avec `--start 2025-10-01 --end 2025-12-31`. Avec `--from-panel`, on refait les synthèses sans resimuler.

**Durée.** 2 min pour 2026, 22 s pour le T4 2025, 2 s avec `--from-panel`.
