# PCE 68 · ENGIE España : cannibalisation des prix par les batteries en Espagne

Projet Commande Entreprise n° 68 (IMT Atlantique, 2026-2027), pour l'équipe Data, AI & Advanced Analytics d'ENGIE SEM Iberia.

**Question :** comment un déploiement massif de batteries change-t-il les prix du marché journalier espagnol (OMIE), et donc les revenus d'une batterie ? Le projet suit la feuille de route du client, en trois étapes :
1. Simuler l'effet d'un parc de X GW sur les courbes d'offre et de demande historiques d'OMIE.
2. Apprendre une approximation de ce simulateur.
3. Appliquer cette approximation à la prévision de prix d'ENGIE pour 2027-2040.

Le code est en anglais. Les anciens noms espagnols sont listés dans [fiches/glossaire_es_en.md](fiches/glossaire_es_en.md). Version anglaise : [README.en.md](README.en.md). Une fiche par script : [fiches/](fiches/README.md).

## Hypothèses principales

- **La prévision ENGIE est supposée ne contenir aucune batterie.** Elle représente donc le monde « 0 GW », et un scénario de X GW signifie X GW installés au total en Espagne. C'est une question ouverte posée à ENGIE. Nos contrôles de la prévision montrent un surplus de midi non restitué, et des prix positifs pendant ces heures après 2030. Ce sont des indices d'une demande flexible déjà présente (`data/processed/controles_prevision.md`, local).
- **Les batteries sont modélisées par un programme linéaire (LP)** qui respecte l'énergie, la puissance et un budget d'environ un cycle par jour. Le rendement aller-retour est de 0,85 (supposé) et la durée de 2 h par défaut. Le LP suppose une prévision parfaite des prix sur la période optimisée (un mois par défaut, un jour avec `--horizon day`) : c'est un **plafond** de revenu.
- **Le reste du marché ne réagit pas aux batteries.** Les flux d'interconnexion restent fixes, et ni le pompage, ni l'hydraulique, ni l'écrêtement ne s'adaptent. L'effet des batteries sur les prix est donc probablement surestimé.
- **Le gaz et le mix ne sont pas des leviers du modèle.** Changer le prix du gaz dans les variables explicatives ne change pas le prix de la prévision ENGIE, qui contient déjà sa propre hypothèse de gaz. Un autre scénario de gaz ou de mix demande un autre fichier de prévision ENGIE. Le code accepte plusieurs cas (`forecast.cases` dans `config/base.yaml`).
- Tous les paramètres sont dans `config/base.yaml` ou en tête du module concerné. Ceux qui manquent (trajectoire du PNIEC, coûts d'une batterie, taux d'actualisation…) sont à `null` avec la mention « A FOURNIR », et le code saute alors l'étape en le disant.

## Chaîne de référence : la « route B » (script 14)

Pour appliquer l'effet des batteries à la prévision ENGIE, deux méthodes existent.

| | Route B (référence) : `14_lp_forecast.py` | Contre-vérification : `12_adjust_forecast.py` |
|---|---|---|
| Principe | Un LP planifie le parc ; une **réponse du prix** apprise sur les courbes OMIE (`13_price_response.py`) dit de combien le prix bouge ; on cherche l'équilibre. | Un **émulateur** (gradient boosting, `10_impact_model.py`) prédit directement le prix avec X GW, comme dans la feuille de route du client. |
| Programme des batteries | Calculé, et physiquement cohérent : énergie, puissance et cycles respectés | Aucun : l'émulateur ne dit pas quand les batteries chargent |
| Validation sur les mois test (août-novembre 2026), 17 GW, contre le simulateur sur courbes | Revenu 133,9 contre 144,3 €/MW/jour (−7 %), spread 94,0 contre 98,5 €/MWh, erreur de prix 8,3 €/MWh | Spread 106,6 contre 98,5 €/MWh, erreur de prix 9,7 €/MWh |

Nous retenons la route B :
- elle produit un programme de charge et de décharge cohérent, nécessaire pour calculer un revenu sur la prévision ;
- elle se valide mieux sur l'historique ;
- elle prend en charge directement les trajectoires de GW et les durées de batterie.

Le script 12 reste une contre-vérification. Sur la prévision, les deux méthodes s'écartent nettement à 17 GW, ce qui donne une idée de l'incertitude de modèle hors du domaine d'apprentissage.

## Sensibilités

| Sensibilité | Commande | Ce qu'elle mesure |
|---|---|---|
| Amortissement α (0,75 et 0,5) | `14_lp_forecast.py --damping 0.5 --gw 5 10 17` | Les flexibilités que les courbes gardent fixes (pompage, hydraulique, écrêtement) absorberaient une partie de l'effet des batteries. α n'est pas une estimation : c'est une fourchette. |
| Période d'apprentissage | `13_price_response.py --train … --test …`, puis `14_lp_forecast.py --response …` | À quel point la réponse du prix dépend de la saison sur laquelle elle a été apprise. |
| Horizon jour par jour | `14_lp_forecast.py --horizon day` | Un LP par jour : le parc ne connaît que les prix du lendemain, comme sur le marché journalier, au lieu de tout le mois. C'est une borne plus prudente. |
| Durée | `14_lp_forecast.py --duration 4` | Batteries de 4 h. Seule la durée de 2 h a été validée sur les courbes. |

Validation historique de la période d'apprentissage (données publiques ; détail dans [fiches/13_price_response.md](fiches/13_price_response.md)), à 17 GW :
- apprentissage d'octobre 2025 à avril 2026, test de mai à novembre 2026 : revenu inférieur de 13 % au simulateur ;
- dans l'autre sens : −26 %, soit −8 €/MW/jour sur un revenu d'hiver faible ;
- pour la référence : −7 %.

La méthode sous-estime donc toujours le revenu à fort parc, et d'autant plus que la saison n'a pas été vue à l'apprentissage. À 2 et 5 GW, l'écart reste entre −8 % et +1 %.

## Incertitudes

ENGIE n'a pas encore répondu à plusieurs questions qui changent les résultats. Plutôt que d'attendre, chaque inconnue devient un paramètre, chaque paramètre une fourchette, et toutes les combinaisons sont calculées : 24 variantes de la route B sur la grille de 9 GW (`make uncertainty`, fiche [16](fiches/16_uncertainty.md)). Quand ENGIE répondra, il suffira de lire la bonne case. Le script 16 dit aussi quelles conclusions restent vraies dans toutes les variantes ; les autres sont classées « dépend de… », avec le facteur responsable.

| Inconnue | Pourquoi on n'est pas sûrs | Dans quel sens ça peut jouer | Comment le code l'encadre |
|---|---|---|---|
| Batteries déjà présentes dans la prévision, B(t) | Le bilan horaire de la prévision ne boucle pas : de l'énergie apparaît le soir sans source, comme si des batteries déchargeaient (contrôles de la prévision, locaux). Mais le déficit peut aussi venir d'une production absente du fichier. | Si la prévision contient déjà B GW, nos scénarios de X GW en comptent une partie deux fois. Un scénario de X GW au total n'en ajoute alors que X − B : moins de cannibalisation ajoutée à X donné. **Limite** : la réponse du prix a été apprise sur 2025-2026, un marché presque sans batteries ; appliquée à une prévision qui contient déjà du stockage, elle surestime probablement l'effet de chaque GW ajouté. | `forecast.embedded_storage` : `none` (0 GW, hypothèse de base), `estimated` (déficit journalier moyen ÷ durée de la batterie, **borne haute supposée**, `data/processed/controles/implied_storage.csv`) ou `manual` (valeurs d'ENGIE, à `null`). Si X ≤ B, l'année est marquée `already_in_forecast` et non calculée. Colonnes `installed_gw_total` et `added_gw`. |
| Flexibilité existante (α) | Les courbes OMIE gardent fixes le pompage, l'hydraulique, l'écrêtement et les échanges, qui réagiraient en réalité aux batteries. | L'effet des batteries sur les prix est probablement surestimé : α < 1 l'atténue et relève le revenu par MW. | `response.damping` : 1, 0,75 et 0,5. C'est une sensibilité, pas une estimation. |
| Durée des batteries | Les projets espagnols sont surtout de 2 h ; seule la durée de 2 h a été validée sur les courbes. | Une batterie de 4 h déplace plus d'énergie par MW : elle gagne plus tant que le parc est petit, mais cannibalise davantage à fort parc. Le point de bascule est donné par le script 16 (conclusion 2). | 2 h et 4 h. |
| Prévision des prix par les batteries | Le LP au mois suppose une prévision parfaite du mois : c'est un plafond de revenu. | Le LP jour par jour, qui ne connaît que les prix du lendemain, donne un revenu plus faible. | Horizon `month` et `day`. |
| Trajectoire de GW | La trajectoire du PNIEC est à fournir. | Le revenu d'une année dépend des GW installés cette année-là. | Carte année × GW du script 16 : on y lit le revenu de n'importe quelle trajectoire. `forecast.trajectories` y est tracée dès qu'elle est remplie. |
| Coûts d'une batterie | Non fournis. | Décident de la rentabilité. | Script 15 : **coût maximal supportable**, la valeur actuelle des revenus d'1 MW mis en service l'année Y. ENGIE n'a qu'à le comparer à ses coûts. Taux d'actualisation (5, 7 et 9 % réels), durées de vie (10 et 15 ans) et dégradation (0) : `economics.calculation_grid`, des **hypothèses de calcul, pas des données**. Les coûts publiés de la revue de littérature vont dans `economics.published_costs` et sont tracés en bandes. Les revenus s'arrêtent en 2040 : les sorties disent combien d'années de vie sont couvertes. |
| Modèle hors du domaine d'apprentissage | Après 2030, la prévision sort largement des valeurs vues en 2025-2026 (plus de solaire et d'éolien, moins de nucléaire). | Inconnu : la route A (émulateur) et la route B s'écartent. | Figure route A contre route B du script 16, avec la couverture du domaine ; les années où moins de 50 % des heures sont dans le domaine sont hachurées « extrapolation ». |

Précision de l'équilibre : `make precision` relance le cas central avec des tranches deux fois plus fines (0,125 GW) sur 2027 et 2030 ; le script 16 compare les revenus à 10 et 17 GW.

## Interface des résultats

Une interface locale (Streamlit) rend les résultats lisibles sans ouvrir le code ni les CSV :

```bash
uv sync --all-groups              # une fois : installe streamlit (groupe « app »)
uv run streamlit run app/main.py  # s'ouvre sur http://localhost:8501
```

Cinq pages, qui suivent toutes le scénario choisi dans la barre latérale (B, α, durée, horizon) :
**Start here** (chiffres clés, conclusions robustes, état des données), **Scenarios** (toute grandeur selon les
GW ou les années, deux scénarios côte à côte), **Profitability** (coût maximal supportable, votre propre coût,
construire maintenant ou attendre, revenu moyen ou marginal), **Prices before / after** (journée moyenne, un jour,
et le back-test 2026 sur les vraies courbes), **Uncertainty & checks** (tornade, fourchette, route A contre route B,
contrôles). Sous chaque graphique, un tableau téléchargeable en CSV.

L'interface lit `data/` à l'exécution et ne contient aucun chiffre. Elle n'écoute que sur `localhost`
(`.streamlit/config.toml`) : **ne jamais la déployer en ligne**, les résultats dérivés de la prévision ENGIE sont
confidentiels. Détails : [fiches/app.md](fiches/app.md).

## Installation (macOS)

```bash
brew install uv
echo 'export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"' >> ~/.zshrc   # environnement hors du projet
uv sync --all-groups
uv run python -m pytest -q        # tests (et non `uv run pytest`)
uv run ruff check .               # lint
```

- **Jeton ESIOS :** une ligne `ESIOS_TOKEN=...` dans `.env`, à la racine du projet. Ce fichier est ignoré par git et ne doit jamais être commité.
- **Prévision ENGIE :** la copier dans `data/forecast_base_case.xlsx` (confidentielle, ignorée par git).
- **Emplacement :** garder le projet hors d'un dossier synchronisé par iCloud (Bureau, Documents).

## Installation (Windows)

Non testée sur un PC Windows : le code Python ne dépend pas du système, seules l'installation et les raccourcis
changent. Dans PowerShell :

```powershell
winget install --id Git.Git -e          # si git n'est pas installé
winget install --id astral-sh.uv -e     # uv, qui installe lui-même Python 3.11+
# fermer et rouvrir PowerShell, puis :
mkdir $HOME\Projets; cd $HOME\Projets
git clone https://github.com/timothierry-oss/PCE-Engie.git
cd PCE-Engie
git switch ameliorations-equipe
uv sync --all-groups
uv run python -m pytest -q
uv run streamlit run app/main.py        # interface des résultats, http://localhost:8501
```

- **Environnement :** pas besoin de `UV_PROJECT_ENVIRONMENT` ; uv crée `.venv` dans le projet (ignoré par git).
- **Emplacement :** garder le projet hors d'un dossier synchronisé par OneDrive (Bureau, Documents), par exemple
  dans `C:\Users\<nom>\Projets\`.
- **Données :** elles sont dans le dépôt ; inutile de relancer les téléchargements pour les tests et l'interface.
- **Raccourcis `make` :** `make` n'existe pas sous Windows. Lancer une à une les commandes du `Makefile` (ce ne sont
  que des `uv run python scripts/...`) ; elles s'écrivent de la même façon dans PowerShell.
- **Grille d'incertitudes (une nuit) :** `caffeinate` est propre au Mac ; désactiver la mise en veille dans les
  paramètres d'alimentation de Windows, ou laisser ce calcul sur un Mac.

## Ordre de lancement

Raccourci : `make all`, ou une étape à la fois (`make data`, `make validation`, `make simulation`, `make models`, `make forecast`, `make profitability`, `make uncertainty`, `make precision`, `make test`). Les durées ont été mesurées le 26/11/2026 (le 29/11 pour les incertitudes) sur un MacBook M1 de 8 Go.

| Étape | Commande `uv run python scripts/…` | Durée |
|---|---|---|
| Prix OMIE | `01_download_omie.py` | 11 min la première fois |
| Courbes OMIE | `02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1` | 18 min (8 Go transférés, 107 Mo gardés) |
| Validation des courbes | `03_validate_curves.py --day 2025-05-15 [...] --csv reports/validation/curve_validation.csv` | quelques secondes |
| Analyse exploratoire | `04_export_excel.py` | 3 s |
| Simulation sur un jour | `05_simulate_batteries.py` | 2 s |
| Simulation LP | `06_simulate_lp.py [--start 2026-01-01 --end 2026-11-12]` | 3 s (14 jours), 52 s (2026) |
| Fondamentaux ESIOS | `07_download_fundamentals.py` | 10 min |
| Grille de parcs (étape 1) | `08_simulate_grid.py` puis `08_simulate_grid.py --start 2025-10-01 --end 2025-12-31` | 2 min + 22 s |
| Gaz et CO2 | `09_download_fuels.py` | 12 s |
| Émulateur (étape 2) | `10_impact_model.py` puis `10_impact_model.py --periods 2026-01-01:2026-11-12` | 4,5 min + 3 min |
| Comparaison des émulateurs | `11_compare_models.py` | 7 s |
| Réponse du prix et validation | `13_price_response.py` | 1,5 min (puis cache) |
| Contre-vérification (étape 3) | `12_adjust_forecast.py [--case base_case]` | 80 s |
| Référence (étape 3) | `14_lp_forecast.py [--scenario grid\|<trajectoire>] [--duration 4] [--damping 0.5 --gw 5 10 17] [--case …]` | 10 min pour la grille de 9 GW en 2 h, 11 min en 4 h |
| Sensibilités (`make sensitivity`) | `13_price_response.py --train … --test …` (×2), `14_lp_forecast.py --response …` (×2), `14_lp_forecast.py --horizon day [--duration 4]` | 2 + 10 + 15 min |
| Rentabilité | `15_profitability.py [--duration 4]` | quelques secondes |
| Incertitudes (`make uncertainty`) | `run_uncertainty.py [--jobs 2]`, `15_profitability.py --uncertainty`, `16_uncertainty.py` | 2 h 19 min avec `--jobs 2` (mesuré le 30/11/2026) ; environ 3,5 h sans (estimation) ; test `--years 2027` : 13 min |
| Précision (`make precision`) | `14_lp_forecast.py --years 2027 2030 --step-gw 0.125` | environ 5 min |

Le script 14 accepte trois options :
- `--scenario grid`, la valeur par défaut, calcule les puissances constantes de `forecast.gw` (1 à 17 GW) ;
- `--scenario <nom>` calcule une trajectoire de `forecast.trajectories`. La trajectoire `pniec` est à remplir ; `illustrative_test` est **illustrative**, sert seulement à tester le code et ne doit jamais être citée ;
- `--duration 4` lance la même chose avec des batteries de 4 h, dans un dossier de sorties séparé.

## Où trouver les sorties

| Dossier | Contenu | Git |
|---|---|---|
| `reports/validation/`, `simulation/`, `simulation_lp/`, `grid/`, `model/`, `response/` | Sorties des scripts 03 à 13 (données publiques OMIE, ESIOS, MIBGAS) | versionné, régénéré par les scripts, jamais édité à la main |
| `data/processed/forecast_lp/<cas>_<durée>h_<scénario>/` | Route B sur la prévision ENGIE | **confidentiel**, ignoré |
| `data/processed/forecast_adjusted/<cas>/` | Contre-vérification sur la prévision ENGIE | **confidentiel**, ignoré |
| `data/processed/profitability/<cas>_<durée>h/` | Revenus moyen et marginal, coût maximal supportable, seuil de rentabilité, VAN | **confidentiel**, ignoré |
| `data/processed/forecast_lp/uncertainty/<variante>/`, `data/processed/uncertainty/` | Grille d'incertitudes et sa synthèse (`summary.md`) | **confidentiel**, ignoré |

Ouvrir un Excel : `open -a "Microsoft Excel" reports/simulation_lp/simulation_lp_20260901_20260914.xlsx`. Ce sont des sorties : en faire une copie pour travailler, et fermer Excel avant de relancer un script.

## Structure

- `src/pce68/` contient le code : `data/` (OMIE, ESIOS, MIBGAS), `dispatch/` (batterie, LP, équilibre), `model/` (émulateur, réponse du prix, prévision ENGIE), `scenarios.py`, `economics.py` et `units.py`.
- Chaque module commence par un en-tête qui décrit ses hypothèses.
- `tests/` contient un fichier de tests par module.
