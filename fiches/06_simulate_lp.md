# 06 · Simuler un parc planifié par programmation linéaire (`scripts/06_simulate_lp.py`)

**À quoi il sert.** Il simule un parc de 5 GW planifié par programmation linéaire (LP) sur plusieurs jours. L'état de charge est continu d'un jour à l'autre, et le budget est d'environ un cycle par jour. C'est le simulateur de référence sur l'historique.

**Entrées.**
- Les courbes de la période (script 02).
- `config/base.yaml`, sections `simulation_lp` et `battery`.
- Optionnellement, les conditions de marché ESIOS (script 07).

**Sorties** (dans `reports/simulation_lp/`).
- Des CSV par quart d'heure, par jour et par tranche, plus une synthèse.
- Les figures `profile`, `charge` et `battery`.
- Un classeur Excel commenté.

**Hypothèses** (en tête de `pce68.dispatch.lp`).
- Prévision parfaite sur toute la période : le revenu obtenu est un plafond.
- Le parc commence et finit la période chargé à 50 % ; les jours aux deux bords sont exclus des résultats.
- Les tranches sont placées une après l'autre, sans être réoptimisées ensuite.

**Commande.** `uv run python scripts/06_simulate_lp.py [--start 2026-01-01 --end 2026-11-12] [--from-csv]`

**Durée.** 3 s pour 14 jours, 52 s pour 2026.
