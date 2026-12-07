# Fiches des scripts

Une fiche par script, à lire avant d'ouvrir le code. Chaque fiche dit à quoi sert le script, ce qu'il lit et ce qu'il produit, ses hypothèses, la commande à lancer et sa durée. Les durées ont été mesurées le 26/11/2026 sur un MacBook M1 de 8 Go.

**Ordre de lancement :** 01 → 02 → 03 → 07 → 09 → 08 → 10 → 11 → 13 → 12 → 14 → 15 → 16 (grille d'incertitudes, puis synthèse). Les scripts 04, 05 et 06 sont des analyses indépendantes.

| Étape du client | Scripts |
|---|---|
| Données | [01](01_download_omie.md), [02](02_download_curves.md), [03](03_validate_curves.md), [07](07_download_fundamentals.md), [09](09_download_fuels.md) |
| Analyse exploratoire | [04](04_export_excel.md), [05](05_simulate_batteries.md), [06](06_simulate_lp.md) |
| Étape 1 : simuler l'effet des batteries sur l'historique | [08](08_simulate_grid.md) |
| Étape 2 : apprendre une approximation | [10](10_impact_model.md), [11](11_compare_models.md), [13](13_price_response.md) |
| Étape 3 : appliquer à la prévision ENGIE | [14](14_lp_forecast.md) (référence), [12](12_adjust_forecast.md) (contre-vérification) |
| Recommandations | [15](15_profitability.md), [16](16_uncertainty.md) (incertitudes et conclusions robustes) |
| Lecture des résultats | [Interface Streamlit](app.md) (`uv run streamlit run app/main.py`) |

**Correspondance avec les anciens noms espagnols :** [glossaire_es_en.md](glossaire_es_en.md).

**Règles communes :**
- Tous les paramètres sont dans `config/base.yaml`, et les hypothèses de calcul sont décrites en tête de chaque module de `src/pce68/`.
- Les sorties de `reports/` sont régénérées par les scripts : on ne les édite jamais à la main.
- Tout ce qui dérive de la prévision ENGIE reste dans `data/processed/` (confidentiel, ignoré par git).
