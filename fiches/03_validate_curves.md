# 03 · Valider la lecture des courbes (`scripts/03_validate_curves.py`)

**À quoi il sert.** Il vérifie qu'on lit correctement les courbes : leur intersection doit retomber sur le prix publié par OMIE. C'est la base de confiance de tout le simulateur.

**Entrées.**
- Les courbes produites par le script 02.
- Les prix produits par le script 01 (`data/raw/omie/`).

**Sorties.**
- Dans le terminal : la comparaison période par période.
- Avec `--csv` : un résumé par jour, par exemple `reports/validation/curve_validation.csv` (24 jours de 2023 à 2026) et `curve_validation_2026_all_days.csv` (316 jours).

**Résultat.**
- L'écart médian au prix publié est de 0 €/MWh.
- Sur les 24 jours de test, l'écart maximal est de 4,9 €/MWh, et la plupart des jours restent sous 1,7 €/MWh.
- Sur les 316 jours de 2026, l'écart maximal dépasse 5 €/MWh pour 4 jours, avec un pire cas à 8,7 €/MWh.
- Le mode `excluded` (offres complexes ignorées) peut s'écarter de plus de 100 €/MWh : c'est pourquoi on garde le volume accepté des offres complexes.

**Commande.** `uv run python scripts/03_validate_curves.py --day 2025-05-15 2026-02-18 --csv reports/validation/curve_validation.csv`

**Durée.** Quelques secondes, même pour 316 jours.
