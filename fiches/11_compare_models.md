# 11 · Comparer les émulateurs (`scripts/11_compare_models.py`)

**À quoi il sert.** Il compare les modèles du script 10, entraînés sur deux périodes (« 2026 » et « T4 2025 + 2026 »), **sur exactement les mêmes lignes**. Sinon, un modèle entraîné sur plus de mois serait aussi évalué sur plus de données.

**Entrées.** `data/processed/cv_predictions_*.parquet` (script 10) et les panels du script 08. Les entraînements et les modèles comparés sont dans `config/base.yaml`, section `comparison`.

**Sorties.** `reports/model/comparison/` : `summary.csv`, `by_gw.csv`, `by_month.csv`, trois figures et `model_comparison.xlsx`.

**Hypothèses.**
- Les erreurs sont mesurées par rapport au simulateur, pas au marché réel.
- Le revenu est calculé en appliquant le programme du parc simulé à chaque jeu de prix prédit.

**Commande.** `uv run python scripts/11_compare_models.py`

**Durée.** 7 s.
