# 04 · Analyse exploratoire en Excel (`scripts/04_export_excel.py`)

**À quoi il sert.** Il produit un classeur lisible sur les prix depuis 2021 :
- les régimes de marché (avant la crise, crise du gaz, exception ibérique, normalisation) ;
- les statistiques annuelles et mensuelles ;
- la courbe en canard par heure.

**Entrées.** `data/processed/omie_prices.parquet` (script 01). Avec `--demo`, des prix synthétiques.

**Sorties.** `reports/exploratory_analysis.xlsx`. C'est une sortie, non versionnée : on ne l'édite jamais à la main.

**Hypothèses.**
- Les dates qui séparent les régimes sont des dates de politique ou de marché (`pce68.features.regimes`).
- Le revenu d'une batterie y est celui d'un seul MW qui ne fait pas bouger les prix, avec un cycle par jour (`pce68.dispatch.battery`).

**Commande.** `uv run python scripts/04_export_excel.py [--demo]`

**Durée.** 3 s.
