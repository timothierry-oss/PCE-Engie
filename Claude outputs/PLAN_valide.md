# Plan validé par Paul le 26/11/2026 (PCE 68, dépôt PCE-Engie)

Document de reprise pour une nouvelle session de Claude Code. Le brief complet de Paul est dans `PROMPT_claude_code.md` (même dossier) : le relire en premier, puis `CLAUDE.md` à la racine.

Paul a répondu « Tu peux tout faire » au plan ci-dessous (décisions 1 à 6 validées, voir en bas).

## État au moment du déplacement (26/11/2026)

Fait :
- `uv` 0.13.10 installé par Homebrew. `~/.zshrc` créé (il n'existait pas) avec `export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/pce68"`.
- `uv sync --all-groups` lancé, Python 3.13.7. **71 tests passent** (53 s).
- Piège `chflags hidden` de CLAUDE.md : **absent** sur le Mac de Paul (vérifié avec `ls -lO`, aucun drapeau sur `_editable_impl_pce68.pth`).
- Branche `ameliorations-equipe` créée. Commit 900778e : `.gitignore` ignore `/Claude outputs/`.
- `.env` : créé le 26/11 à 11 h 27 (pas par Claude), contient le bon `ESIOS_TOKEN` (vérifié sans l'afficher). Il a été sur le Bureau, donc peut-être sur iCloud, pendant quelques heures.

À faire juste après le déplacement :
- `uv sync --all-groups --reinstall-package pce68` : l'installation éditable pointe encore vers `~/Desktop/PCE-Engie/src`. Ensuite, vérifier `uv run python -c "import pce68; print(pce68.__path__)"`.
- `ruff` : 1 erreur **préexistante** (E501) dans `src/data/omie.py`, une ancienne copie. La suppression de `src/data`, `src/dispatch` et `src/features` a été **bloquée par le classifieur de Claude Code** : la refaire en phase 4 après une confirmation explicite de Paul, ou la lui laisser faire (`git rm -r src/data src/dispatch src/features`). Vérifié : rien ne les importe.
- `.vscode/settings.json` a été modifié par l'extension Python de VS Code (`"python.terminal.useEnvFile": true`). Préférence locale : ne pas la committer.

## Avancement de la phase 0 (26/11/2026, session continuée après le déplacement)

Durées et mémoire maximale mesurées avec `/usr/bin/time -l`. Journaux dans `data/logs/`.

- Réinstallation éditable faite. Les 71 tests passent.
- Prévision copiée dans `data/` (empreinte SHA-256 identique à l'original).
- 01 : 643 s, 134 Mo. Il manque 3 jours : 28/05/2023, 30/10/2025 et 27/11/2025. Ils existent chez OMIE en version `.2` ou `.3` (vérifié par des requêtes HEAD), alors que `omie.py` ne cherche que `.1`. Correction à proposer à Paul.
- 02 : 1 085 s, 1,35 Go, 0 échec, 107 Mo de parquet, aucun jour manquant du 01/10/2025 au 12/11/2026. Ont aussi été téléchargés les 9 jours horaires des validations.
- 07 : 593 s, 232 Mo. Les 14 noms officiels d'ESIOS correspondent aux colonnes (la zone reste à vérifier).
- 09 : 12 s, 152 Mo.
- 03 : les 23 jours de Tim sont reproduits à l'identique, plus le 18/02/2026 (73 périodes à prix ES et PT séparés, écart maximal 0,84 €/MWh). Commit 24f0ff4. `validacion_2026_todos_los_dias.csv` n'est produit par aucun script.
- Script 10 : option `--periodos` (commit 101a2ff, 75 tests).
- Contrôles de la prévision faits : `data/processed/controles_prevision.md` et `.csv`.
- Chaîne terminée. Durées : 08 sur 2026 en 136 s (834 Mo) ; 08 sur le T4 2025 en 22 s ; 10 en 262 s et 187 s (2,9 Go) ; 11 en 6 s ; 13 en 961 s, dont seulement 209 s de calcul CPU, sans cache (1,5 Go) ; 12 en 29 s (2,0 Go) ; 14 en 135 s. Reproductibilité : revenus à 0,2 % près (08 et 13). Seul l'entraînement « 2026 » du 10 s'écarte de 2 à 4,7 %, cause non identifiée. Commit f81d8c3.
- Script 14 : l'écart à l'équilibre est grand sur la prévision (médiane 33 % à 17 GW). Le test sur 2030 à 17 GW (`scratchpad/test_brecha.py`) le montre artificiel : il passe de 39 % à 23 % puis 13 % avec des tranches de 500, 250 puis 125 MW, alors que le revenu reste à 9,5-9,6 €/MW/jour. C'est la mesure relative qui est gonflée quand le revenu est faible. À proposer en phase 1 : afficher l'écart en €/MW/jour et passer à des tranches de 250 MW.
- **Phase 0 terminée, bilan envoyé à Paul le 26/11/2026. En attente de son retour avant la phase 1.**

## Constats (lecture du 26/11/2026)

1. Le Bureau était synchronisé avec iCloud (« Bureau et Documents »). Le projet a été déplacé vers `~/Projets/PCE-Engie`, hors iCloud.
2. Le Mac de Paul : M1 (arm64), 8 Go de RAM, environ 30 Go libres, `make` présent (/usr/bin/make). Les durées notées dans CLAUDE.md viennent du Mac Intel de Tim. La RAM peut limiter les scripts 08 et 13 (environ 400 jours de courbes) : mesurer la durée et la mémoire maximale avec `/usr/bin/time -l`.
3. Le script 10 ne produit qu'un entraînement par lancement (`modelo.periodos`), alors que le script 11 en compare deux (`20260101_20261112` et `20251001_20261112`). Ajouter une option `--periodos` au 10, avec un test.
4. `int(g)` est aussi dans le script 12 (ligne 137), pas seulement dans le 14 (ligne 129). Les couleurs `AZULES` des scripts 12 et 14 ne couvrent que 5, 10 et 17 GW.
5. La réponse g(d, z) est apprise sur des déplacements statiques des courbes de d MW (`tabla_respuesta`) : elle ne dépend pas de la durée de la batterie. Seule la chaîne complète (validation du script 13 contre le simulateur du 08) a été validée avec des parcs de 2 h. Les sorties « 4 h » doivent le dire ainsi.
6. La figure `reports/simulacion/curvas_20250515.png` date du premier commit. Le code écrit déjà « complex bids: accepted volume » : il suffit de la régénérer.
7. Hypothèse à étudier en phase 0 : le surplus de midi de la prévision (+11 à +30 GW) vient peut-être en partie de stockage qui charge (pas de colonne pour la consommation de pompage) ou d'écrêtement. Regarder le profil horaire du bilan (excédent à midi, déficit le soir ?) et le lier à l'hypothèse « prévision = 0 GW ». Ne rien corriger.

## Phase 0 (restant)

1. Copier `~/Downloads/PCE - Engie/Documents/Data/forecast_base_case.xlsx` vers `data/forecast_base_case.xlsx`.
2. Téléchargements, dans l'ordre : `01_descarga_omie.py` ; `02_descarga_curvas.py --desde 2025-10-01 --hasta 2026-11-12 --cada 1` (environ 8 Go transférés, bruts supprimés après réduction ; mesurer la taille des parquets sur les 3 premiers jours et l'annoncer) ; `07_descarga_fundamentales.py` ; `09_descarga_combustibles.py`. Accord de Paul déjà donné pour les 8 Go et pour les calculs longs de la phase 0, en arrière-plan.
3. Validation (script 03) : 17/01/2024 et 16/03/2025 (ancien format), 15/05/2025 (horaire, prix ES et PT séparés), 02/09/2026 et 13/09/2026 (quart d'heure), plus un jour au quart d'heure avec prix séparés si possible. Il faut télécharger ces jours horaires (`02 --desde X --hasta X --cada 1`, environ 4 Mo chacun). Sortie : `--csv reports/validacion/validacion_curvas.csv`.
4. Chaîne : 08 (2026), `08 --desde 2025-10-01 --hasta 2025-12-31`, 10 pour les deux entraînements, 11, 13, 12, 14.
5. Reproductibilité : comparer avec `git show HEAD:reports/rejilla/resumen_gw_20260101_20261112.csv` et `git show HEAD:reports/respuesta/validation_end_to_end.csv`. Références : 232,2 €/MW/jour à 1 GW et 97,8 à 17 GW (2026) ; à 17 GW sur les mois test, 144,3 (simulateur) et 133,9 (LP + réponse). Expliquer tout écart de plus de 1 %. Causes possibles (supposé) : données OMIE ou ESIOS révisées, solutions LP différentes entre arm64 et x86_64.
6. Contrôles de la prévision, résumés dans `data/processed/controles_prevision.md` (et un CSV) : la valeur texte `-4011,2vsc` dans EXPORT_ES (`lee_prevision` la répare déjà en -4011.2, ce qui est un supposé) ; HIDRO_ES égal à P_BOMBEO_ES dans environ 41 % des heures ; le bilan production − (demande + exports) à 13-14 h, de +11 GW (2027) à +30 GW (2040). Préciser les colonnes utilisées. Constat 7 ci-dessus.
7. Faire le bilan de la phase 0 à Paul, puis attendre son retour.

## Phases 1 à 4 (résumé ; détail dans le brief)

- **Phase 1** : hypothèse « 0 GW » dans `config/base.yaml` (section prevision) et le README. Route B (script 14) comme chaîne de référence, le 12 en contre-vérification ; justification : à 17 GW, revenu 7 % sous le simulateur avec un programme cohérent. Nouveau `src/pce68/escenarios.py` (`gw_por_mes`, interpolation mensuelle ; arrêt si une année n'est pas renseignée ou si X > 17 GW). Convention : valeur d'une année = puissance installée au 31/12. `prevision.trayectorias` à `null`, plus `prueba` marquée ILLUSTRATIVE. Nouveau `src/pce68/unidades.py` (`etiqueta_gw` : 7.5 -> "7.5", 5.0 -> "5" ; `eur_mw_dia_a_keur_mw_anio`). Grille `[1, 2, 3, 5, 7.5, 10, 12.5, 15, 17]`. Options `--escenario`, `--duracion`, `--caso` ; `prevision.casos` sous forme de liste. Sorties du 14 dans un sous-dossier par variante. Limite du gaz documentée. Colonnes en k€/MW/an dans les synthèses des scripts 08, 13 et 14.
- **Phase 2** : section `economia:` tout à `null  # A FOURNIR (ENGIE ou source publiée)` (par durée, fourchette basse, centrale, haute). Nouveaux `src/pce68/economia.py` et `scripts/15_rentabilidad.py`, sorties dans `data/processed/rentabilidad/`. **Décision 5** : calculer le revenu MOYEN par MW (seuil d'entrée pour un petit investisseur comme ENGIE) ET le revenu MARGINAL ΔR/ΔX (optimum pour le système), avec un nom clair pour chaque seuil. **Décision 6** : VAN tronquée à 2040 et signalée comme telle, plus un paramètre `null # A FOURNIR` pour le revenu après 2040.
- **Phase 3** : α (`respuesta.amortiguacion: [1.0, 0.75, 0.5]`, fonction `amortigua`) sur 5, 10 et 17 GW pour rester sous 30 min de calcul. Synthèses par mois et par saison (le 08 avec `--desde-panel`). Période d'apprentissage : **décision 7 à prendre avec Paul** (périodes du script 11, qui se recouvrent, ou deux périodes disjointes, T4 2025 à avril 2026 contre mai à novembre 2026). Option : LP jour par jour.
- **Phase 4** : suppression des anciennes copies (à reconfirmer, voir plus haut), README en français et en anglais (`README.en.md`) avec les durées mesurées, Makefile, régénération des figures, `fiches/` (une par script), mise à jour de CLAUDE.md.

Calendrier indicatif : phase 0 les 26 et 27/11, phase 1 le 01/12, phase 2 le 03/12, phase 3 le 08/12, phase 4 le 10/12. Répétition le 11/12, rendu le 18/12.

## Après le bilan de phase 0 (26/11/2026, soir)

Paul a répondu « oui fais tout » aux trois décisions, puis a demandé de **passer le code en anglais** (« uniquement le code » : les messages à Paul restent en français ; décision consignée dans CLAUDE.md et dans la mémoire).

- Commit fbd29c2 : suppression de `src/data`, `src/dispatch` et `src/features` (validée par Paul). `ruff check .` ne signale plus rien.
- Commit 188134a : versions OMIE `.2`/`.3` (module `pce68.data.versions`, 6 tests). Les 3 jours de prix manquants sont récupérés.
- Traduction complète du code (modules, scripts, tests, config, colonnes, noms des sorties) ; glossaire dans `fiches/glossaire_es_en.md`. Données régénérées par les scripts traduits. Courbes, fondamentaux et combustibles identiques aux précédents ; **23 sorties de la chaîne 08 → 14 identiques au bit près** (comparaison : scratchpad `compare_translation.py`).
- Durées mesurées (code traduit) : 08 sur 2026 en 121 s ; 08 sur le T4 2025 en 22 s ; 10 en 273 s et 183 s ; 11 en 7 s ; 13 en 88 s sans cache (les 961 s de la phase 0 étaient du temps d'attente) ; 12 en 29 s ; 14 en 148 s.
- Les anciens fichiers aux noms espagnols restent dans `data/processed/` : en proposer la suppression à Paul.
- Ensuite : régénérer 04, 05 et 06, committer la traduction, puis passer à la phase 1 avec le code en anglais.

## Phases 1 et 2 terminées (26/11/2026, nuit)

- Commits e112325 (phase 1), 6aae38f (sorties), 019a1df (phase 2). 107 tests passent, ruff ne signale rien.
- Durées : 14 sur la grille de 9 GW en 2 h : 608 s ; en 4 h : 643 s ; trajectoire illustrative_test : 144 s ; 12 sur 9 GW : 80 s ; 13 avec cache : 50 s ; 15 : quelques secondes.
- La trajectoire PNIEC est à null : le 14 s'arrête avec un message clair. Coûts à null : le 15 ne calcule que les revenus moyen et marginal.
- Fichiers obsolètes dans data/processed (à supprimer avec l'accord de Paul) : anciens noms espagnols, plus forecast_lp/*.csv|png|xlsx|parquet et forecast_adjusted/*, à la racine de ces dossiers (lancement d'avant la phase 1, remplacé par les sous-dossiers).
- Reste : la phase 3 (décision 7 en attente : quelles périodes d'apprentissage), puis la phase 4.

## Phases 3 (3.1, 3.2) et 4 terminées (26/11/2026, fin de soirée)

- Commits eb6ce75 (α, saisons), 08441d6 (sorties par mois et saison), 4351004 (fiches), e3219f2 (Makefile), 2b99e8f (README FR/EN, CLAUDE.md), c353225 (CLAUDE.md : export du venv), 93a32b1 (script 14 : légende des saisons, α dans le titre), 8a6e88e (config : chiffres de la prévision retirés du commentaire step_gw).
- Durées de la chaîne finale : 14 grille 2 h 642 s ; 4 h 669 s ; illustrative_test 180 s ; α = 0,75 et 0,5 sur 5/10/17 GW : environ 6,5 min chacun (le 1 387 s du premier α = 0,75 inclut 990 s de veille, capot fermé à 23 h 09) ; 15 : moins d'une seconde.
- Test des tranches en 4 h (scratchpad `test_gap_width.py`, chiffres dans `scratchpad/gap_4h_17.log`, confidentiels) : même conclusion qu'en 2 h, l'écart est un artefact de discrétisation, le revenu bouge à peine.
- **Fuite à traiter avant tout push** : le commit e112325 contient dans `config/base.yaml` des chiffres tirés de la prévision (commentaire step_gw). Corrigé dans 8a6e88e, mais toujours dans l'historique local. Proposer à Paul de réécrire l'historique de la branche (rien n'est poussé).
- Un `.venv` de 390 Mo a été créé dans le projet par erreur (shell de l'outil sans `~/.zshrc`). Ignoré par git ; suppression refusée par le classifieur : à faire par Paul (`rm -rf .venv`) ou avec son accord.
- Reste : phase 3.3 (décision 7), phase 3.4 (option), suppression des fichiers obsolètes de data/processed (accord de Paul).

## 27/11/2026 : « go » de Paul sur a, b, c, d, e

- d : `.venv` parasite supprimé. a : fichiers obsolètes de data/processed supprimés (475 -> 256 Mo).
- c : historique réécrit (e112325 amendé, commits suivants rejoués, 8a6e88e devenu vide et retiré). Contenu final identique au bit près à l'ancien HEAD ; aucun commit de la branche ne contient plus les chiffres.
- b (phase 3.3) : `13 --train/--test`, `14 --response`, `fixed_assumptions(..., end)`, `period_mask`. A = 2025-10-01:2026-04-30, B = 2026-05-01:2026-11-12. Validation publique dans reports/response/train*_test* ; à 17 GW, LP vs simulateur : référence −7 %, A->B −13 %, B->A −26 %. Mode par défaut : sorties identiques.
- e (phase 3.4) : `monthly_equilibrium(horizon="day")`, `14 --horizon day`. Plus rapide que le mois (7 min la grille).
- Commits : 88f9384, b3a3e5a, bdb7542, 0f8891f (bug de concaténation), cf08c87 (titre 13), cdad6f6 (sorties), 15e202f (docs). 113 tests.
- Résultats confidentiels : donnés à Paul dans le chat seulement.

## Phase 5 (29/11/2026) : encadrer les incertitudes sans attendre ENGIE

Brief de Paul : phase 5 (5.1 B(t), 5.2 grille de 24 variantes, 5.3 synthèse, 5.4 coût maximal supportable, 5.5 docs). Plan validé (« D'accord sur tout ») : B = déficit ÷ durée de la variante ; grille de calcul 5/7/9 %, 10/15 ans, dégradation 0 ; recalcul des 4 variantes déjà faites dans les dossiers uniformes ; conclusion 1b ajoutée ; `--jobs 2` à mesurer.
- Commits 7977fe2 (5.1), 16f9350 et 8a48162 (5.4), e355809 (5.2), 8395114 (5.3), 1ff9bd8 (correctifs du test), 32cab2e (docs). 132 tests, ruff propre.
- Test `run_uncertainty.py --years 2027` : 24/24 réussies, 13,4 min (22 variantes avec --jobs 2 : parallélisme 1,98, chaque variante ~1,3x plus lente). Sorties dans forecast_lp/uncertainty_y2027/, uncertainty_y2027/, profitability/uncertainty_y2027/.
- Précision (0,125 GW, 2027 et 2030) : 293 s ; le revenu bouge de 0,3 % au plus à 10 et 17 GW, l'écart d'équilibre est divisé par 2 (artefact de discrétisation confirmé).
- En attente : accord de Paul pour la grille complète (~2,5 h avec --jobs 2) : `caffeinate -is make uncertainty` (ou `caffeinate -is uv run python scripts/run_uncertainty.py --jobs 2`, puis 15 --uncertainty et 16). Puis bilan final : tableau des conclusions robustes et tornade.
