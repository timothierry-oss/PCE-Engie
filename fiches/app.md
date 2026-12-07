# Interface des résultats (`app/main.py`, `src/pce68/dashboard.py`)

**À quoi elle sert.** Lire et exploiter les résultats sans ouvrir le code ni les CSV : choisir un scénario, voir le revenu par MW selon les GW, tester une rentabilité avec ses propres coûts, voir les prix avant et après l'arrivée des batteries, et comprendre ce qui est incertain. Elle sert à l'équipe pour travailler, et à l'oral pour une démonstration devant ENGIE.

**Lancer.**
```
uv sync --all-groups              # une fois : installe streamlit (groupe « app » de pyproject.toml)
uv run streamlit run app/main.py  # le navigateur s'ouvre sur http://localhost:8501
```
Ctrl + C dans le terminal pour l'arrêter. Après une nouvelle grille (`make uncertainty`), recharger la page : en cas de doute, menu ⋮ puis *Clear cache*.

**Ce qu'elle lit** (rien n'est écrit, rien n'est recalculé par LP) :
- les 24 variantes de la grille d'incertitudes : `data/processed/forecast_lp/uncertainty/<variante>/` (`annual_summary.csv`, `forecast_lp.parquet`, `coverage.csv`, `done.json`) ; à défaut, `data/processed/uncertainty/all_variants.csv` ;
- les synthèses du script 16 : `data/processed/uncertainty/` (`robust_conclusions.csv`, `claims_by_variant.csv`, `model_uncertainty.csv`, `precision.csv`) ;
- le back-test 2026, données publiques : `data/processed/panel_bess_*.parquet`, `reports/grid/summary_gw_*.csv`, `reports/response/validation_end_to_end.csv` ;
- les paramètres : `config/base.yaml` (cas central, fenêtre 2027-2030, seuil d'extrapolation, grille de calcul et coûts publiés).

Si une sortie manque, la page le dit et indique le script à lancer.

**Les cinq pages.** Le scénario de la barre latérale (B, α, durée, horizon) vaut pour toutes.

| Page | Contenu | Calcul fait dans l'interface |
|---|---|---|
| Start here | Revenu par MW à 1, 5, 10 et 17 GW (moyenne 2027-2030), conclusions robustes, méthode, limites, état des données | moyenne sur la fenêtre (`pce68.uncertainty.window_mean`) |
| Scenarios | Toute grandeur du script 14 selon les GW ou les années ; bande min-max sur les variantes ; deux scénarios côte à côte ; tableau | aucun : lecture |
| Profitability | Coût maximal supportable selon les GW, votre coût (capex + O&M actualisée), taille de parc au seuil, « construire maintenant ou attendre », revenu moyen contre marginal | `pce68.economics` (`max_supportable_cost`, `npv_1mw`, `pv_cost`, `marginal_revenue`, `break_even_gw`), avec le taux, la durée de vie et la dégradation choisis |
| Prices before / after | Journée moyenne (année, saison ou mois), un jour précis, back-test 2026 sur les vraies courbes OMIE | moyennes horaires et spread 2 h quotidien |
| Uncertainty & checks | Tornade à n'importe quel point (GW, année, durée), fourchette sur les variantes, route A contre route B, chaque conclusion dans chaque variante, précision, validation 2026 | `pce68.uncertainty.tornado` |

**Hypothèses** (rappelées dans l'interface) :
- le taux, la durée de vie et la dégradation sont saisis par l'utilisateur. Leurs valeurs par défaut viennent de `economics.calculation_grid` : ce sont des **hypothèses de calcul, pas des données** ;
- aucun coût n'est rempli par défaut : les champs restent vides tant qu'on ne saisit rien, et les coûts publiés ne s'affichent que s'ils sont dans `economics.published_costs` ;
- le parc reste à X GW pendant toute la vie du MW (grille à GW constants du script 14) ;
- les revenus s'arrêtent en 2040, sauf si l'on saisit un revenu après la prévision. Les mises en service tardives sont alors sous-évaluées : elles sont signalées « truncated » et en barres claires ;
- revenus day-ahead seulement, avec une prévision parfaite.

**Confidentialité.**
- L'interface ne contient aucun chiffre : elle lit `data/`, ignoré par git, sur la machine qui la lance. Le code peut donc aller sur GitHub, mais pas les données.
- `.streamlit/config.toml` la limite à `localhost`. Elle n'est donc pas visible depuis le réseau de l'école ou d'un café. Ce fichier masque aussi le bouton *Deploy* et coupe les statistiques d'usage.
- **Ne jamais la déployer en ligne** (Streamlit Community Cloud ou autre), et ne partager des captures qu'avec l'équipe et ENGIE.

**Code.**
- `src/pce68/dashboard.py` regroupe toute la logique de données. Il est en pandas pur et testé sans Streamlit (`tests/test_dashboard.py`).
- `app/common.py` contient le cache, le choix du scénario et les graphiques (Altair, une seule échelle par graphique, un tableau sous chacun).
- `app/views/` contient une page par fichier.
- Les textes sont en anglais, comme le livrable.

**Durée.** Le premier affichage prend quelques secondes (lecture des 24 variantes). Changer de scénario dans « Prices before / after » lit un fichier horaire de 10 Mo : environ 1 s, puis il est gardé en cache.
