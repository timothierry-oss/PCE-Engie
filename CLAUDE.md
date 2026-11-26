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

Tim, étudiant en première année à IMT Atlantique (Nantes), spécialisation Énergie et Environnement prévue en deuxième année. Il travaille sur un **Mac** (Intel, x86_64) avec VS Code et `uv`. Réponds **en français**, explique les choix et les commandes simplement, et dis clairement ce qui est vérifié et ce qui est supposé.

## Idée de modélisation en cours

Tim veut une première simulation de l'impact des batteries :

1. Prendre les **courbes agrégées d'offre et de demande** de OMIE (mercado diario) comme référence : l'intersection donne le prix de chaque heure.
2. Modifier ces courbes pour simuler un parc de batteries : **demande supplémentaire** pendant le creux solaire de midi (la batterie charge, E/η pour décharger E) et **offre supplémentaire** pendant le pic du soir (elle décharge).
3. Recalculer les prix et **tracer les courbes avant/après**. Comparer le spread et le revenu par MW selon la taille du parc (scénarios envisagés : 0, 2, 5, 10 et 17 GW ; 17 GW est le chiffre du PNIEC 2030 cité dans le commentaire de `battery.py`).

Limites à garder en tête : prix aceptante dans `battery.py` (plafond de revenu), prévision parfaite, un cycle par jour, flux d'interconnexion supposés fixes, ni pompage hydraulique ni écrêtement du solaire dans la réponse du marché.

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
src/pce68/model/forecast.py          prévision ENGIE (forecast_base_case.xlsx) -> entrées des modèles, couverture
src/pce68/excel.py                   mise en forme des tableaux Excel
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
tests/                               pytest, un fichier par module
```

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
uv run python scripts/13_price_response.py      # ~4 min de calcul (cache data/processed/response_dp_*.npz)
uv run python scripts/12_adjust_forecast.py
uv run python scripts/14_lp_forecast.py [--years 2027 2028]   # ~2 min sur le Mac de Paul
```

Conventions : **le code est en anglais** (décision de Paul, chef de projet, le 26/11/2026) : noms de fonctions, de variables, de modules et de scripts, commentaires, docstrings, clés de config, colonnes des données. Le code a été traduit le 26/11/2026 sur la branche `ameliorations-equipe` ; n'écris plus de code en espagnol. Les explications à l'équipe restent en français. **Les sorties (textes des Excel, figures) sont en anglais**, comme le livrable pour ENGIE. Lint : `uv run ruff check .` (ligne maximale 110). Les hypothèses vont dans l'en-tête des modules ou dans `config/base.yaml`, pas dispersées dans le code.

## Format des courbes OMIE (`curva_pbc_AAAAMMDD.1`)

- Téléchargement : `https://www.omie.es/es/file-download?parents=curva_pbc&filename=curva_pbc_AAAAMMDD.1` ; un fichier par jour, environ 4 Mo en horaire (avant le 01/10/2025) et 18 à 20 Mo en quart d'heure. L'archive en ligne commence le **01/01/2023** (404 sur toute l'année 2022, vérifié le 12/11/2026).
- CSV en `;`, encodage latin-1, 3 lignes d'en-tête, nombres à l'espagnole (`1.991,1`).
- Colonnes : période ; date ; pays (`MI`, `ES`, `PT`) ; unité (vide) ; type (`V` vente, `C` achat) ; MW ; €/MWh ; `O` offerte / `C` casée ; typologie.
- **Période** : un nombre (`1`…`24`) en horaire ; en quart d'heure, une étiquette **`HxQy`** (`H1Q1`…`H24Q4`, `H25Qy` les jours de 25 h), soit la période (x − 1) × 4 + y. Vérifié sur `curva_pbc_20260913.1` ; `curvas.py` gère les deux depuis le 10/11/2026.
- Typologie : `S` offre simple ; `C01`, `C02`, `C04` offres complexes ; `Imp XX` / `Exp XX` flux d'interconnexion casés. Leurs MW sont réels (souvent 1000 MW = capacité saturée) : avec eux l'intersection retombe sur le prix publié, et la méthode « solde des volumes casés » donne le même résultat (vérifié le 15/05/2025).
- Les lignes `C` répètent une partie des lignes `O` : la courbe se construit avec les `O`.
- **Quand l'Espagne et le Portugal ont le même prix, le fichier ne contient que `MI`. Quand les prix divergent (typiquement 9h à 19h au printemps), il contient des lignes séparées `ES` et `PT`** (vérifié sur la période 12 du 15/05/2025).

## État de la validation

`curvas.py` utilise la courbe `ES` si elle existe, sinon `MI` (jamais `PT`). Par défaut (`complejas="casadas"`, depuis le 10/11/2026), les offres simples entrent pour tout le volume offert et les offres complexes **seulement pour leur volume casé** (lignes `C` de typologie `C0x`, gardées dans la colonne `casada`). Écart au prix publié (maximum ; périodes à moins de 0,01 €/MWh) :

| Jour | `casadas` (défaut) | `no` (ancien défaut) | `ofertadas` |
|---|---|---|---|
| 15/05/2025 (horaire) | 0,98 ; 17/24 | 0,98 ; 17/24 | 31,5 ; 5/24 |
| 02/09/2026 (quart d'heure) | 1,23 ; 82/96 | 103,3 ; 0/96 | 51,4 ; 1/96 |
| 13/09/2026 (quart d'heure) | 1,38 ; 84/96 | 15,4 ; 45/96 | 44,9 ; 9/96 |

En quart d'heure, ignorer les offres complexes n'est plus acceptable (jusqu'à 103 €/MWh d'écart).

**Ancien format (jusqu'au 16/03/2025 inclus ; le 01/04/2025 est déjà au nouveau)** : en-tête `Hora`, **pas de colonne typologie**, donc ni offres complexes ni flux identifiables. Jusqu'à 13 GW de vente offerte sous le prix ne sont pas casés (complexes rejetées) : avec toutes les offres `O`, l'intersection tombait 10 à 100 €/MWh sous le prix publié. Depuis le 12/11/2026, `curvas._curva_sin_tipologia` prend le casé dans la zone casée et l'offert au-delà.

Revalidation du 12/11/2026 sur 23 jours, 2023 à 2026, horaire et quart d'heure (`reports/validacion/validacion_curvas.csv`) : écart médian 0 partout ; maximum ≤ 1,7 €/MWh sauf 2,75 (16/03/2025), 4,87 (01/04/2025) et 4,67 (12/08/2026).

## À faire en priorité

Faits : correction ES/MI de `curvas.py`, offres complexes au volume casé, format `HxQy`, ancien format sans typologie, revalidation sur 23 jours (12/11/2026), LP 5 GW sur 2026, fondamentaux ESIOS 01/01-12/11/2026, gaz MIBGAS et CO2 2023-2026, grille de parcs 1-17 GW sur 2026 (`08_simula_rejilla.py`).

Suite (document client `docs/BESS-cannibalization.md`) :

1. Seuil du ratio y = p^X / p0 quand p0 est proche de 0 (`rejilla.umbral_ratio_eur_mwh`, 1 €/MWh par défaut) : à discuter avec ENGIE.
2. Étendre l'historique aux courbes de 2023-2025 (horaire avant le 01/10/2025 : question à poser à ENGIE).
3. Fondamentaux ESIOS sur 2023-2025 ; vérifier les identifiants ESIOS (« SIN COMPROBAR » dans la config) ; CO2 journalier (EUA) à obtenir.
4. Étape 2 du document : modèle f(t, X, z) (ridge ou GAM, validation par blocs de jours), puis étape 3 (application à la prévision ENGIE).
5. Limites à discuter dans le rapport : la flexibilité existante (pompage, hydraulique, écrêtement) ne réagit pas, d'où un effet des batteries surestimé ; flux d'interconnexion fixes ; prévision parfaite.

## Pièges connus (Mac)

- **Chemin du projet : `/Users/tim/Projets_Claude/ENGIE_68`** (déplacé le 20/11/2026 hors de `~/Documents`, qui est synchronisé par iCloud). Là-bas, macOS « allégeait » des fichiers (drapeau `dataless`, visible avec `ls -lO`), d'où des `TimeoutError: [Errno 60]` ou « Need authenticator » à la lecture. Le nouveau dossier est hors iCloud (0 fichier `dataless` vérifié) ; garde-le hors de `Documents`, `Bureau` et `iCloud Drive`. Le venv reste hors du projet : `export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"` (à mettre dans `~/.zshrc`), puis `uv sync --all-groups`. Le `.venv` du projet ne sert plus.
- `ModuleNotFoundError: No module named 'pce68'` : sur le Mac de Tim, `.venv/lib/python3.13/site-packages/_editable_impl_pce68.pth` et le dossier `pce68-0.1.0.dist-info` portent le flag macOS `hidden`, que Python 3.13 semble ignorer. Correctif : `chflags -R nohidden .venv`. Contournement : `PYTHONPATH=src uv run ...`. Si le problème revient après un `uv sync`, relancer le correctif.
- `uv run pytest` peut lancer un `pytest` hors du `.venv` : utiliser `uv run python -m pytest`, après `uv sync --all-groups`.
- `.vscode/settings.json` contient `"python-envs.defaultEnvManager": "ms-python.python:system"` : dans VS Code, choisir l'interpréteur `.venv/bin/python` (Cmd + Maj + P, « Python: Select Interpreter »).
- Fermer l'Excel avant de relancer l'export.

## Règles de travail

- Le dépôt GitHub (timothierry-oss/PCE-Engie) est **public** : n'y mets ni données confidentielles ENGIE, ni documents du client, ni coordonnées de personnes. Les dossiers `data/` et `docs/` sont ignorés par git (`.gitignore`) ; garde-les ainsi.
- Le token ESIOS est dans `.env` (racine du projet, ignoré par git) : il peut y rester, mais **ne le commite jamais** (avant un commit, vérifier avec `git status` que `.env` n'y figure pas).
- Les documents de référence (slides du client, PDF sur la crise du 28/04/2025, courbe en canard, etc.) peuvent être placés dans `docs/` pour lecture, sans les commiter.
- Avant de modifier un fichier, dis ce que tu vas changer. N'écrase pas `reports/*.xlsx` à la main : ils sont régénérés par le script.
- Pas de résultat inventé : si une donnée manque, demande-la ou indique que c'est une hypothèse.
