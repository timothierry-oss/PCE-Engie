# CLAUDE.md — Projet 68 ENGIE (pce68)

Ce fichier donne à Claude Code le contexte du projet. Mets-le à jour quand l'état change.

## Le projet

- **Cadre** : Projet Commande Entreprise (PCE), semestre 7, formation ingénieur généraliste FISE, IMT Atlantique, 2026-2027. Projet n° 68.
- **Partenaire** : ENGIE España, équipe Data, AI & Advanced Analytics de ENGIE Supply & Energy Management (SEM) Iberia. Le client supervise le groupe.
- **Titre** : *Forecasting Price Cannibalisation in the Spanish Power Market under Large-Scale Battery Deployment*.
- **Question** : comment un déploiement massif de batteries change-t-il les prix du marché espagnol (cannibalisation des spreads, revenus d'une batterie), selon différents scénarios de transition énergétique ?
- **Livrables** (pondération) : revue de littérature et analyse de marché (15 %) ; collecte de données et analyse exploratoire (20 %) ; prévision de revenus et modélisation de scénarios (35 %) ; analyse des résultats, recommandations et rapport final (15 %) ; **code reproductible** documenté, Python et/ou SQL (15 %).
- **Données fournies par le partenaire** : historique des prix et volumes du marché espagnol (public, avec un délai de 90 jours selon le cahier des charges ; les fichiers OMIE téléchargés au 12/10/2026 allaient pourtant jusqu'au 11/10/2026), caractéristiques techniques des batteries, documentation sur les marchés.

## L'utilisateur

L'interlocuteur est **Paul**, chef de projet d'une équipe de 7 élèves ingénieurs (IMT Atlantique). Le dépôt a d'abord été écrit seul par Tim (Mac Intel). Le code doit rester compréhensible et défendable par toute l'équipe : chaque script a une fiche dans `fiches/`. Réponds **en français**, simplement, et dis toujours ce qui est vérifié et ce qui est supposé. Le brief complet de Paul et le plan validé sont dans `Claude outputs/` (non versionné).

Échéances : répétition le 11/12/2026, rendu final le 18/12/2026.

## État de la modélisation (26/11/2026)

- **Étape 1** (document client `BESS-cannibalization`) : la grille de parcs de 1 à 17 GW est simulée sur les courbes OMIE (script 08), pour 2026 et pour le T4 2025, avec des synthèses par mois et par saison.
- **Étape 2** : deux approches.
  - Les émulateurs du script 10 ; le meilleur est `gbm_delta`.
  - La **réponse du prix** g(d, z) du script 13, combinée à un LP d'équilibre.
- **Étape 3** : la **route B** (script 14, LP + réponse du prix) est la **chaîne de référence** ; le script 12 (émulateur) sert de contre-vérification. Justification dans le README.
- **Hypothèse de base** : la prévision ENGIE est supposée sans batteries (0 GW). C'est une question ouverte à ENGIE (`config` → `forecast.baseline_assumption`).
- **Scénarios** : grille de GW constants, trajectoires (`forecast.trajectories`, PNIEC à `null`), durées de 2 h et 4 h, amortissement α (`response.damping`, une sensibilité).
- **Rentabilité** : script 15, avec les revenus moyen et marginal. Coûts, taux, durée de vie et dégradation sont à `null` (A FOURNIR).
- **Limites** : prévision parfaite (plafond de revenu) ; flux d'interconnexion fixes ; flexibilité existante (pompage, hydraulique, écrêtement) qui ne réagit pas ; gaz et mix contenus dans p^E ; réponse du prix apprise sur octobre 2025 à novembre 2026 seulement.

## Structure du code

Le code a été traduit en anglais le 26/11/2026 (noms, commentaires, config, colonnes, chemins des sorties).
Correspondance avec les anciens noms espagnols : `fiches/glossaire_es_en.md`.

```
config/base.yaml                     paramètres : dates, batterie (durée, rendement, cycles), sections par script
src/pce68/data/omie.py               téléchargement et lecture de marginalpdbc (prix horaires puis quart d'heure)
src/pce68/data/versions.py           versions des fichiers OMIE (.1, puis .2, .3... pour un jour corrigé)
src/pce68/data/curves.py             lecture des courbes curva_pbc et prix à l'intersection offre/demande
src/pce68/data/esios.py              fondamentaux ESIOS (demande, production par filière), token dans .env ou ESIOS_TOKEN
src/pce68/data/mibgas.py             prix du gaz : indice journalier MIBGAS-ES (Excel annuel de MIBGAS)
src/pce68/features/regimes.py        régimes : pre_crisis, gas_crisis, iberian_exception, normalisation
src/pce68/features/metrics.py        spread quotidien (N heures les plus chères moins N les moins chères)
src/pce68/dispatch/battery.py        arbitrage d'une batterie de 1 MW, un cycle par jour, preneuse de prix
src/pce68/dispatch/fleet.py          parc de batteries ajouté aux courbes OMIE (charge = demande, décharge = offre)
src/pce68/dispatch/lp.py             parc planifié par LP sur toute la période (état de charge continu, budget de cycles)
src/pce68/dispatch/equilibrium.py    LP en équilibre avec la réponse du prix : exact_equilibrium (1 LP, potentiel
                                     convexe) et fleet_equilibrium (itératif, référence)
src/pce68/model/impact.py            étapes 2-3 du document client : variables z, ridge et gradient boosting de
                                     y = p^X/p0 ou delta, validation par mois, adjust_forecast (p' = ŷ · p^E)
src/pce68/model/response.py          réponse du prix à la puissance nette du parc (g(d, z), croissante, interpolée)
src/pce68/model/forecast.py          prévision ENGIE (forecast_base_case.xlsx) -> entrées des modèles, couverture,
                                     stockage implicite B(t) (implied_storage, embedded_storage_gw)
src/pce68/uncertainty.py             grille d'incertitudes (phase 5) : variantes, tornade, conclusions robustes
src/pce68/excel.py                   mise en forme des tableaux Excel
src/pce68/dashboard.py               données de l'interface (lecture seule des sorties 08, 13 à 16), testée sans Streamlit
app/main.py, app/common.py, app/views/   interface Streamlit locale des résultats (5 pages, textes en anglais)
.streamlit/config.toml               interface limitée à localhost, sans bouton « Deploy » ni statistiques d'usage
scripts/01_download_omie.py          prix OMIE -> data/processed/omie_prices.parquet
scripts/02_download_curves.py        courbes, réduites en parquet -> data/processed/curves/
scripts/03_validate_curves.py        intersection des courbes contre le prix publié -> reports/validation/
scripts/04_export_excel.py           reports/exploratory_analysis.xlsx (SORTIE, jamais éditée à la main)
scripts/05_simulate_batteries.py     simulation avant/après sur un jour -> reports/simulation/
scripts/06_simulate_lp.py            simulation LP sur plusieurs jours -> reports/simulation_lp/
scripts/07_download_fundamentals.py  ESIOS -> data/processed/fundamentals.parquet
scripts/08_simulate_grid.py          grille de parcs (1 à 17 GW) -> data/processed/panel_bess_*.parquet + reports/grid/
scripts/09_download_fuels.py         gaz MIBGAS + CO2 ESIOS 1391 -> data/processed/fuels.parquet
scripts/10_impact_model.py           apprend f(t, X, z) -> reports/model/ + data/processed/impact_model_*.joblib
scripts/11_compare_models.py         compare les entraînements du 10 sur les MÊMES lignes -> reports/model/comparison/
scripts/12_adjust_forecast.py        émulateur appliqué à la prévision ENGIE -> data/processed/forecast_adjusted/ (CONFIDENTIEL)
scripts/13_price_response.py         réponse du prix + validation contre le simulateur -> reports/response/
scripts/14_lp_forecast.py            LP + réponse du prix sur la prévision ENGIE -> data/processed/forecast_lp/ (CONFIDENTIEL)
scripts/15_profitability.py          revenus moyen et marginal, coût maximal supportable -> data/processed/profitability/
scripts/run_uncertainty.py           lance les 24 variantes du 14 (reprise possible) -> forecast_lp/uncertainty/
scripts/16_uncertainty.py            synthèse des incertitudes -> data/processed/uncertainty/ (CONFIDENTIEL)
tests/                               pytest, un fichier par module
```

L'interface (`app/`) lit `data/` à l'exécution et ne contient aucun chiffre : elle ne doit jamais être déployée
en ligne (résultats confidentiels). Fiche : `fiches/app.md`.

Les sorties dérivées de la prévision ENGIE restent dans `data/` (ignoré par git), jamais dans `reports/`.

## Commandes

Environnement hors du projet : `export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"` (dans `~/.zshrc`).

```
uv sync --all-groups                                   # dépendances
uv run python -m pytest -q                             # tests (pas `uv run pytest`)
uv run ruff check .                                    # lint
uv run python scripts/01_download_omie.py              # ~11 min la première fois
uv run python scripts/02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1   # ~18 min, 8 Go transférés
uv run python scripts/07_download_fundamentals.py [--search "eolica"]                     # ~10 min
uv run python scripts/09_download_fuels.py
uv run python scripts/03_validate_curves.py --day 2025-05-15 [--csv reports/validation/curve_validation.csv]
uv run python scripts/04_export_excel.py [--demo]
uv run python scripts/05_simulate_batteries.py [--day 2025-05-15 --gw 0 2 5 10 17 --step-mw 250] [--from-csv]
uv run python scripts/06_simulate_lp.py [--start 2026-09-01 --end 2026-09-14] [--from-csv]
uv run python scripts/08_simulate_grid.py                                    # 2026 (~2 min)
uv run python scripts/08_simulate_grid.py --start 2025-10-01 --end 2025-12-31   # T4 2025
uv run python scripts/10_impact_model.py                                    # T4 2025 + 2026 (~4 min)
uv run python scripts/10_impact_model.py --periods 2026-01-01:2026-11-12    # 2026 seul (~3 min)
uv run python scripts/11_compare_models.py
uv run python scripts/13_price_response.py      # ~1,5 min (cache data/processed/response_dp_*.npz)
uv run python scripts/12_adjust_forecast.py [--case base_case]                        # ~80 s
uv run python scripts/14_lp_forecast.py                                               # grille 1-17 GW, 2 h (~10 min)
uv run python scripts/14_lp_forecast.py --duration 4                                  # ~11 min
uv run python scripts/14_lp_forecast.py --scenario illustrative_test                  # trajectoire (~2,5 min)
uv run python scripts/14_lp_forecast.py --damping 0.5 --gw 5 10 17                    # sensibilité alpha
uv run python scripts/14_lp_forecast.py --years 2027 2028                             # test rapide
uv run python scripts/15_profitability.py [--duration 4] [--uncertainty]              # rentabilité
uv run python scripts/14_lp_forecast.py --embedded-storage estimated                  # B(t) déjà dans la prévision
uv run python scripts/run_uncertainty.py [--years 2027] [--jobs 2]                    # grille d'incertitudes
uv run python scripts/16_uncertainty.py [--runs … --window 2027 2027]                 # synthèse
caffeinate -is make uncertainty JOBS=2                                                # grille complète (une nuit)
make precision                                                                        # tranches 2 fois plus fines
make all | make data | make simulation | make models | make forecast | make test      # raccourcis
uv run streamlit run app/main.py      # interface des résultats, http://localhost:8501
```

Conventions : **le code est en anglais** (décision de Paul, chef de projet, le 26/11/2026) : noms de fonctions, de variables, de modules et de scripts, commentaires, docstrings, clés de config, colonnes des données. Le code a été traduit le 26/11/2026 sur la branche `ameliorations-equipe` ; n'écris plus de code en espagnol. Les explications à l'équipe restent en français. **Les sorties (textes des Excel, figures) sont en anglais**, comme le livrable pour ENGIE. Lint : `uv run ruff check .` (ligne maximale 110). Les hypothèses vont dans l'en-tête des modules ou dans `config/base.yaml`, pas dispersées dans le code.

## Format des courbes OMIE (`curva_pbc_AAAAMMDD.1`)

- Téléchargement : `https://www.omie.es/es/file-download?parents=curva_pbc&filename=curva_pbc_AAAAMMDD.1` ; un fichier par jour, environ 4 Mo en horaire (avant le 01/10/2025) et 18 à 20 Mo en quart d'heure. L'archive en ligne commence le **01/01/2023** (404 sur toute l'année 2022, vérifié le 12/11/2026).
- CSV en `;`, encodage latin-1, 3 lignes d'en-tête, nombres à l'espagnole (`1.991,1`).
- Colonnes : période ; date ; pays (`MI`, `ES`, `PT`) ; unité (vide) ; type (`V` vente, `C` achat) ; MW ; €/MWh ; `O` offerte / `C` casée ; typologie.
- **Période** : un nombre (`1`…`24`) en horaire ; en quart d'heure, une étiquette **`HxQy`** (`H1Q1`…`H24Q4`, `H25Qy` les jours de 25 h), soit la période (x − 1) × 4 + y. Vérifié sur `curva_pbc_20260913.1` ; `curves.py` gère les deux.
- Typologie : `S` offre simple ; `C01`, `C02`, `C04` offres complexes ; `Imp XX` / `Exp XX` flux d'interconnexion casés. Leurs MW sont réels (souvent 1000 MW = capacité saturée) : avec eux l'intersection retombe sur le prix publié, et la méthode « solde des volumes casés » donne le même résultat (vérifié le 15/05/2025).
- Les lignes `C` répètent une partie des lignes `O` : la courbe se construit avec les `O`.
- **Quand l'Espagne et le Portugal ont le même prix, le fichier ne contient que `MI`. Quand les prix divergent (typiquement 9h à 19h au printemps), il contient des lignes séparées `ES` et `PT`** (vérifié sur la période 12 du 15/05/2025).

## État de la validation

`pce68.data.curves` utilise la courbe `ES` si elle existe, sinon `MI` (jamais `PT`). Par défaut (`complex_bids="matched"`), les offres simples entrent pour tout le volume offert, et les offres complexes **seulement pour leur volume casé** (colonne `matched`). Écart au prix publié (maximum ; périodes à moins de 0,01 €/MWh) :

| Jour | `matched` (défaut) | `excluded` | `offered` |
|---|---|---|---|
| 15/05/2025 (horaire) | 0,98 ; 17/24 | 0,98 ; 17/24 | 31,5 ; 5/24 |
| 02/09/2026 (quart d'heure) | 1,23 ; 82/96 | 103,3 ; 0/96 | 51,4 ; 1/96 |
| 13/09/2026 (quart d'heure) | 1,38 ; 84/96 | 15,4 ; 45/96 | 44,9 ; 9/96 |

En quart d'heure, ignorer les offres complexes n'est plus acceptable (jusqu'à 103 €/MWh d'écart).

**Ancien format (jusqu'au 16/03/2025 inclus ; le 01/04/2025 est déjà au nouveau)** : en-tête `Hora` et **pas de colonne typologie**. Dans la zone casée, on prend le volume casé ; au-delà, le volume offert (`_curve_without_bid_type`).

**Validation reproduite le 26/11/2026 sur le Mac de Paul**, à l'identique :
- `reports/validation/curve_validation.csv` : 24 jours de 2023 à 2026, dont le 18/02/2026 avec 73 quarts d'heure à prix ES et PT séparés (écart maximal 0,84 €/MWh) ;
- `reports/validation/curve_validation_2026_all_days.csv` : 316 jours, produits par le script 03.

## Avancement et suite

Fait les 26 et 27/11/2026, sur la branche `ameliorations-equipe`, sans rien pousser :
- **phase 0** : installation, données et reproductibilité vérifiée ;
- **traduction du code en anglais**, avec des sorties identiques au bit près ;
- **phase 1** : route B, trajectoires, grille de 9 GW, durée, cas de prévision ;
- **phase 2** : rentabilité ;
- **phase 3** : α, résultats par mois et par saison, période d'apprentissage (3.3 : deux périodes disjointes, choix de Paul), LP jour par jour (3.4, `--horizon day`) ;
- **phase 4** : fiches, README en français et en anglais, Makefile (cible `sensitivity`) ;
- fichiers obsolètes de `data/processed/` supprimés avec l'accord de Paul ;
- l'historique de la branche a été réécrit (avec l'accord de Paul) pour retirer d'un commit des chiffres tirés de la prévision.

Fait le 29/11/2026 (**phase 5 : encadrer les incertitudes** sans attendre ENGIE), sans rien pousser :
- **5.1** B(t), les batteries déjà dans la prévision : `implied_storage` (déficit du bilan horaire, imports comptés en production, borne haute supposée), `forecast.embedded_storage` (`none` / `estimated` / `manual`), script 14 `--embedded-storage`. Avec B > 0, X GW au total = X − B ajoutés ; X ≤ B marqué `already_in_forecast`. B = déficit ÷ durée de la batterie simulée (décision de Paul : même énergie en 2 h et en 4 h).
- **5.2** grille de 24 variantes (`run_uncertainty.py`, `make uncertainty`), testée sur 2027 (24/24 réussies, 13 min avec `--jobs 2`), puis **grille complète lancée dans la nuit du 29 au 30/11/2026 : 24/24 réussies en 2 h 19 min** avec `--jobs 2`. Contrôle de précision : `make precision`.
- **5.3** synthèse `16_uncertainty.py` : tornade, éventail, carte année × GW, route A contre route B, conclusions robustes, `summary.md`.
- **5.4** coût maximal supportable (script 15) ; `economics.calculation_grid` (5, 7 et 9 % ; 10 et 15 ans ; dégradation 0) validée par Paul comme hypothèses de calcul ; `published_costs` vide.
- **5.5** fiche 16, fiches 14 et 15, README français et anglais (section « Incertitudes »).

Il reste :
- relancer la grille si une hypothèse change (2 h 19 min avec `--jobs 2`, accord de Paul nécessaire : plus de 30 min) : `caffeinate -is make uncertainty JOBS=2`, Mac branché, capot ouvert ; résultats dans `data/processed/uncertainty/summary.md` (confidentiel) ;
- les réponses d'ENGIE (ci-dessous), puis le rapport et la soutenance. Ne rien pousser sans l'accord de Paul.

Questions ouvertes pour ENGIE :
- La prévision contient-elle des batteries ? (si oui, remplir `forecast.embedded_storage.manual`)
- Quelle trajectoire de GW utiliser ?
- Quels coûts pour une batterie de 2 h et de 4 h ?
- Peut-on modéliser δ plutôt que y ?
- D'autres cas de prévision sont-ils disponibles ?
- Que signifient les anomalies de la prévision (voir `data/processed/controles_prevision.md`) ?
- Un CO2 journalier (EUA) est-il disponible ?

## Pièges connus (Mac)

**Mac de Paul (M1, 8 Go, vérifié le 26/11/2026)**
- **Emplacement :** le Bureau et les Documents étaient synchronisés avec iCloud. Le projet est maintenant dans **`~/Projets/PCE-Engie`**, hors iCloud ; garde-le hors de `Documents`, du Bureau et d'iCloud Drive.
- **Environnement Python :** l'environnement virtuel est hors du projet (`export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"` dans `~/.zshrc`). Le shell de l'outil Bash de Claude Code **ne lit pas** `~/.zshrc` : préfixer chaque commande `uv` par cet export, sinon `uv` crée un `.venv` de 390 Mo dans le projet (ignoré par git, mais inutile).
- **Après un déplacement du dossier :** relancer `uv sync --all-groups --reinstall-package pce68`, car l'installation éditable garde l'ancien chemin.
- **Mémoire et durées :** 8 Go suffisent. La mémoire maximale mesurée est de 2,9 Go (script 10). Les durées sont dans le README et dans les fiches.
- **Drapeau macOS `hidden` :** le piège qui touchait le Mac de Tim (voir plus bas) est absent sur celui de Paul.

**Mac de Tim (historique)**
- Le drapeau `hidden` posé sur `_editable_impl_pce68.pth` provoquait `ModuleNotFoundError: No module named 'pce68'`. Correctif : `chflags -R nohidden` sur l'environnement.
- Le dossier synchronisé par iCloud provoquait des erreurs `Errno 60`.

**Pour tous**
- `uv run pytest` peut lancer un `pytest` extérieur à l'environnement : utilise `uv run python -m pytest`.
- Ferme l'Excel avant de relancer un export.
- L'extension Python de VS Code modifie `.vscode/settings.json` (`python.terminal.useEnvFile`) : c'est une préférence locale, ne la committe pas.

## Règles de travail

- Le dépôt GitHub (timothierry-oss/PCE-Engie) est **public**. Le 30/11/2026, Paul a indiqué qu'ENGIE autorise la publication de tout le projet, données et résultats dérivés de la prévision compris : `data/`, `docs/`, `Claude outputs/` et `reports/*.xlsx` sont versionnés depuis cette date. Restent hors du dépôt : `.env` (jeton ESIOS personnel), les caches et `.vscode/settings.json`. Pas de coordonnées de personnes.
- Le token ESIOS est dans `.env` (racine du projet, ignoré par git) : il peut y rester, mais **ne le commite jamais** (avant un commit, vérifier avec `git status` que `.env` n'y figure pas).
- Les documents de référence (slides du client, PDF sur la crise du 28/04/2025, courbe en canard, etc.) peuvent être placés dans `docs/` pour lecture, sans les commiter.
- Avant de modifier un fichier, dis ce que tu vas changer. N'écrase pas `reports/*.xlsx` à la main : ils sont régénérés par le script.
- Pas de résultat inventé : si une donnée manque, demande-la ou indique que c'est une hypothèse. Tout paramètre manquant va dans la config à `null` avec `# A FOURNIR (ENGIE ou source publiée)`, et le code s'arrête ou saute l'étape en le disant.
- Travaille sur la branche `ameliorations-equipe`, avec de petits commits. **Ne pousse jamais sans l'accord de Paul.**
- **Aucun chiffre tiré de la prévision ENGIE** dans un fichier versionné (README, fiches, CLAUDE.md, config) ni dans un message de commit. Les chiffres tirés des données publiques (OMIE, ESIOS) sont permis.
- Demande l'accord de Paul avant : un téléchargement de plusieurs Go, une suppression de fichier, un changement de méthode sur une partie validée, un calcul de plus de 30 minutes.
- Lance `uv run python -m pytest -q` et `uv run ruff check .` avant chaque commit.
