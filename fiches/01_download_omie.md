# 01 · Télécharger les prix OMIE (`scripts/01_download_omie.py`)

**À quoi il sert.** Il récupère le prix du marché journalier espagnol depuis 2021 : un prix par heure jusqu'au 30/09/2025, puis un par quart d'heure.

**Entrées.**
- Le site d'OMIE (fichiers `marginalpdbc`, un par jour).
- Les dates, prises dans `config/base.yaml`, section `data`.

**Sorties.**
- `data/raw/omie/` : les fichiers bruts.
- `data/processed/omie_prices.parquet` : la série consolidée, avec les colonnes `timestamp_utc`, `price_es`, `price_pt` et `resolution_min`.

**Hypothèses et points d'attention.**
- L'heure UTC est calculée à partir de minuit local, ce qui gère correctement les changements d'heure.
- Quand OMIE corrige un jour, il le republie en version `.2` ou `.3` et retire la `.1`. Le script prend alors la version la plus récente (module `pce68.data.versions`). Trois jours étaient concernés : 28/05/2023, 30/10/2025 et 27/11/2025.
- Pour les années anciennes, OMIE fournit une archive zip annuelle.

**Commande.** `uv run python scripts/01_download_omie.py`

**Durée.** 11 min la première fois. Ensuite, environ 1 min : le script ne télécharge que les jours manquants.
