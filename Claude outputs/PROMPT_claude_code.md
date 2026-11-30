# Mission : faire évoluer le dépôt PCE-Engie (projet 68 ENGIE)

## Qui je suis et ce qu'on attend de toi

Je suis Paul, chef de projet d'une équipe de 7 élèves ingénieurs (IMT Atlantique, PCE n° 68, client ENGIE España). Ce dépôt a été écrit par un seul membre de l'équipe. Le `CLAUDE.md` à la racine décrit son contexte à lui (son prénom, son Mac, ses chemins). Garde-le comme référence technique, mais **c'est moi ton interlocuteur**, et le code doit devenir compréhensible et défendable par toute l'équipe.

Rendu final le **18/12/2026**, répétition le **11/12**. Le travail doit être solide, reproductible et expliqué, pas seulement « qui tourne ».

Réponds-moi **en français**, simplement, en disant toujours ce qui est **vérifié** et ce qui est **supposé**.

## Avant de coder : lis, puis propose un plan

1. Lis `CLAUDE.md`, `README.md`, `config/base.yaml`, puis l'en-tête (docstring) de chaque module de `src/pce68/` et de chaque script de `scripts/`.
2. Lis les deux documents du client, qui se trouvent dans `~/Downloads/PCE - Engie/Documents/` :
   - `Infos projet et UE/BESS-cannibalization.pdf` : la feuille de route en 3 étapes (simuler → apprendre f(t, X, z) → appliquer p' = ŷ·p^E à la prévision ENGIE) ;
   - `Infos projet et UE/68 ENGIE.pdf` : la fiche sujet avec les livrables pondérés.
3. Propose-moi un plan découpé selon les phases ci-dessous, avec pour chaque étape les fichiers touchés et une estimation de durée. **Attends mon accord avant de commencer.**

## Hypothèse de travail (à écrire dans la config et dans le README)

La prévision ENGIE (`forecast_base_case.xlsx`, horaire 2027-2040) est supposée **ne contenir aucune batterie**. Elle représente donc le monde « 0 GW », et un scénario X GW veut dire X GW installés au total en Espagne. Écris cette hypothèse en clair dans `config/base.yaml` (section `prevision`) et dans le README : c'est une question ouverte posée à ENGIE.

## Règles de travail (non négociables)

- **Git** : travaille sur une branche `ameliorations-equipe`, avec des commits petits et lisibles. Ne pousse **jamais** sur le dépôt distant sans mon accord : il est public et appartient à un autre membre de l'équipe.
- **Confidentialité** : la prévision ENGIE et tout ce qui en dérive restent dans `data/` (ignoré par git), jamais dans `reports/`, jamais dans un commit. Avant chaque commit, `git status` doit montrer que `.env`, `data/` et `docs/` sont absents.
- **Conventions du dépôt** : code, noms de variables et commentaires **en espagnol** comme l'existant ; textes des figures, CSV et Excel **en anglais** (livrable ENGIE) ; explications à moi en français.
- **Hypothèses et paramètres** dans `config/base.yaml` ou dans l'en-tête du module concerné. **Aucun nombre en dur** dans le code.
- **Aucun chiffre inventé.** Tout paramètre que nous n'avons pas (trajectoire PNIEC, coût d'une batterie, taux d'actualisation…) va dans la config à `null`, avec le commentaire `# A FOURNIR (ENGIE ou source publiée)`. Le code doit alors s'arrêter avec un message clair, ou sauter l'étape en le disant. Ne remplis jamais une valeur « plausible » de ta propre initiative.
- **Tests** : chaque nouvelle fonction a ses tests dans `tests/`. Lance `uv run python -m pytest -q` (pas `uv run pytest`) et `uv run ruff check .` avant chaque commit. Les 71 cas actuels passent : ils doivent continuer à passer.
- **Annonce avant de modifier** : dis quel fichier tu vas changer et pourquoi. Ne modifie jamais à la main les sorties de `reports/` (CSV, PNG, xlsx) : elles sont régénérées par les scripts.
- **Points d'arrêt** : demande mon accord avant tout téléchargement de plusieurs Go, toute suppression de fichier, tout changement de méthode sur une partie déjà validée, et tout calcul de plus de 30 minutes.

## Phase 0 : installer et reconstituer les données

1. **Emplacement** : le projet est dans `~/Desktop/PCE-Engie`. Vérifie si le Bureau est synchronisé avec iCloud : fichiers « dataless » (`ls -lO`), erreurs `Errno 60`. Si c'est le cas, propose-moi de le déplacer hors du Bureau, de Documents et d'iCloud Drive. Les « pièges Mac » de `CLAUDE.md` concernaient le Mac de l'auteur : vérifie-les sur le mien au lieu de les appliquer d'office. Mets l'environnement virtuel hors du projet (`UV_PROJECT_ENVIRONMENT`), comme décrit dans `CLAUDE.md`.
2. `uv sync --all-groups`, puis lance les tests.
3. **Jeton ESIOS** : demande-le-moi et écris-le seulement dans `.env` (`ESIOS_TOKEN=...`), jamais ailleurs.
4. **Prévision ENGIE** : copie `~/Downloads/PCE - Engie/Documents/Data/forecast_base_case.xlsx` vers `data/forecast_base_case.xlsx` (c'est le chemin de `prevision.archivo` dans la config).
5. **Téléchargements**, dans cet ordre. Annonce d'abord la taille estimée : environ 20 Mo par jour de courbes au quart d'heure, avant réduction en parquet.
   - `01_descarga_omie.py` ;
   - `02_descarga_curvas.py --desde 2025-10-01 --hasta 2026-11-12 --cada 1` ;
   - `07_descarga_fundamentales.py` ;
   - `09_descarga_combustibles.py`.
6. **Validation** : `03_valida_curvas.py` sur quelques jours, au moins un avant et un après le 01/10/2025, et un jour où l'Espagne et le Portugal ont des prix séparés.
7. **Reconstruction de la chaîne** :
   - `08_simula_rejilla.py` (période 2026 de la config), puis `08_simula_rejilla.py --desde 2025-10-01 --hasta 2025-12-31` ;
   - puis `10`, `11`, `13`, `12`, `14`.
8. **Test de reproductibilité** : compare les nouveaux `reports/rejilla/resumen_gw_20260101_20261112.csv` et `reports/respuesta/validation_end_to_end.csv` aux versions du dernier commit (`git diff` ou `git show HEAD:...`). Valeurs de référence : 232,2 €/MW/jour à 1 GW et 97,8 à 17 GW sur 2026 ; à 17 GW sur les mois test, 144,3 pour le simulateur et 133,9 pour LP + réponse. Explique tout écart de plus de 1 %.
9. **Contrôles de la prévision ENGIE**, à me signaler sans rien corriger en silence :
   - une valeur texte dans `EXPORT_ES` (`-4011,2vsc`) ;
   - `HIDRO_ES` identique à `P_BOMBEO_ES` dans environ 41 % des heures ;
   - le bilan production − (demande + exports) laisse en moyenne +11 GW (2027) à +30 GW (2040) à 13-14 h. Résume ces anomalies dans un court CSV ou Markdown sous `data/processed/`.

**Point d'arrêt** : fais-moi un bilan de la phase 0 avant de continuer.

## Phase 1 : une chaîne de référence et de vrais scénarios

- **Chaîne de référence = route B** (script 14 : LP en équilibre avec la réponse du prix). Le script 12 reste une contre-vérification. Écris ce choix et sa justification dans le README.
- **Trajectoires de GW par année**. Nouvelle section de config, par exemple `prevision.trayectorias: {nombre: {2027: null, ..., 2040: null}}`, avec interpolation linéaire entre les années renseignées. Le script 14 fait déjà un LP par mois : X doit dépendre du mois. Garde aussi les scénarios à GW constant. Valeurs à `null` tant que je ne les ai pas fournies, mais ajoute un scénario `prueba` explicitement marqué « illustratif, pour tester le code ».
- **Grille de GW fine** pour le calcul marginal (phase 2) : `prevision.gw: [1, 2, 3, 5, 7.5, 10, 12.5, 15, 17]`. Corrige `gws = [int(g) for g in pre["gw"]]` dans `scripts/14_lp_forecast.py`, qui transforme 7,5 en 7, et vérifie les noms de colonnes `lp_{g}GW` avec des GW décimaux.
- **Sensibilité à la durée de batterie (2 h contre 4 h)**. La réponse du prix dépend des MW, pas des MWh : on peut donc changer `bateria.duracion_horas` et relancer le 14 sans resimuler les courbes. Ajoute une option (config ou `--duracion`) qui écrit les sorties dans des fichiers distincts, sans écraser le cas de base. Garde en tête que le modèle de réponse a été appris avec des flottes de 2 h : dis-le dans les sorties.
- **Gaz et mix** : n'invente pas de scénario de mix. Changer le gaz dans z ne change pas p^E, qui contient déjà sa propre hypothèse de gaz. Documente cette limite. Prépare le code pour accepter plusieurs fichiers de prévision ENGIE (une liste de cas dans la config), au cas où ENGIE nous en enverrait d'autres.
- **Unités** : toutes les sorties de synthèse en **k€/MW/an**, en plus du €/MW/jour, via une fonction unique dans `src/pce68/`.

## Phase 2 : la rentabilité (le livrable « recommandations »)

Nouveau script `scripts/15_rentabilidad.py` et module `src/pce68/economia.py` :

- Paramètres de config `economia:` à `null` : coût d'investissement (€/kW), coût fixe annuel, durée de vie, taux d'actualisation, dégradation éventuelle. Tous `# A FOURNIR`. Le calcul accepte une **fourchette** (bas / central / haut).
- **Revenu marginal** : ce que rapporte le MW ajouté, égal à la différence de revenu total du parc entre deux tailles consécutives de la grille, divisée par l'écart en MW. Par année.
- **Seuil de rentabilité** : les GW installés à partir desquels le revenu marginal passe sous le coût annualisé. Par année et par fourchette de coût.
- **Valeur actuelle nette d'1 MW** installé en 2027, 2028, 2030… selon chaque trajectoire, pour répondre à « faut-il installer maintenant ou attendre ? ».
- **Sorties** dans `data/processed/rentabilidad/` (elles dérivent de la prévision ENGIE, donc confidentielles) : un CSV et deux figures (courbe revenu marginal contre coût, VAN selon l'année d'installation).
- Tant que les coûts sont `null`, le script calcule et trace seulement le revenu marginal, et le dit clairement.

## Phase 3 : des fourchettes plutôt que des chiffres secs

- **Facteur d'amortissement α** de la réponse du prix (`respuesta.amortiguacion: [1.0, 0.75, 0.5]`), appliqué comme une enveloppe autour de `RespuestaPrecio.evaluador` (g × α). Il représente la flexibilité existante qui réagirait : hydraulique, pompage, écrêtement. Documente-le en tête de module comme une sensibilité, pas comme une estimation.
- **Résultats par saison ou par mois** dans les synthèses des scripts 08 et 14, pas seulement en moyenne. L'effet varie fortement : à 17 GW, −58 % par MW sur 2026 contre −87 % au T4 2025.
- **Sensibilité à la période d'apprentissage** : entraîne le modèle de réponse (script 13) sur deux périodes différentes et compare les résultats du 14, sur le modèle de ce que fait déjà le script 11 pour les émulateurs.
- *Optionnel, si le reste est fini* : un LP jour par jour (horizon J-1, état de charge reporté d'un jour à l'autre) derrière une option, pour obtenir un revenu « réaliste » à côté du « plafond » en prévision parfaite.

## Phase 4 : propreté et appropriation par l'équipe

- Propose la suppression de `src/data`, `src/dispatch` et `src/features` (anciennes copies non utilisées) et attends mon accord.
- **README** à jour en français puis en anglais : objectif, hypothèses, chaîne de référence, ordre de lancement 01 → 15 avec les durées mesurées, où trouver chaque sortie.
- **Makefile** : une cible par étape (`data`, `simulation`, `modeles`, `prevision`, `rentabilite`, `test`), avec `uv run python -m pytest`.
- **Régénère toutes les figures** de `reports/`. Certaines datent d'avant les dernières corrections : `reports/simulacion/curvas_20250515.png` indique encore « complex bids excluded ».
- **Une fiche par script** dans `fiches/` (versionné, en français, une demi-page) : à quoi il sert, entrées, sorties, hypothèses, commande, durée. C'est l'action 1 de notre plan d'équipe : les membres qui codent peu doivent pouvoir lire la fiche avant d'ouvrir le code.
- **Mets à jour `CLAUDE.md`** : section « L'utilisateur » (l'équipe, avec moi comme interlocuteur), état d'avancement, nouvelles commandes, pièges vérifiés sur mon Mac.

## Hors périmètre pour l'instant

- Pas d'application interactive (Streamlit ou autre). On en reparlera une fois les phases 1 et 2 terminées.
- Pas de nouveaux marchés (intraday, services système).
- Pas de traduction du code existant.

## À la fin de chaque phase, envoie-moi un bilan en français

1. Ce qui a changé (fichiers, fonctions), en 5 à 10 lignes.
2. Les commandes pour reproduire.
3. L'état des tests et du lint.
4. Le tableau de résultats clé de la phase, avec ses unités.
5. Ce qui reste **supposé**, et les questions à poser à ENGIE.

## Questions déjà en attente côté ENGIE (ne bloque pas dessus, prévois des `null`)

1. La prévision base case contient-elle des batteries ? Combien de GW, et avec quelle trajectoire ?
2. Quelle trajectoire de GW utiliser (PNIEC ou interne) ?
3. Quel coût d'une batterie de 2 h et de 4 h (investissement et coût fixe annuel) ?
4. Peut-on modéliser δ = p^X − p^0 plutôt que le rapport y (prix proches de 0) ?
5. Existe-t-il d'autres cas de prévision (gaz cher, plus de solaire…) ?
6. Que signifient les anomalies de la prévision (HIDRO = P_BOMBEO, bilan de midi qui ne boucle pas) ?
