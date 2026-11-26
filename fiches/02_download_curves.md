# 02 · Télécharger les courbes d'offre et de demande (`scripts/02_download_curves.py`)

**À quoi il sert.** Il récupère les courbes agrégées d'offre et de demande d'OMIE. Leur intersection donne le prix ; c'est sur elles qu'on ajoute les batteries.

**Entrées.**
- Le site d'OMIE : un fichier `curva_pbc` par jour, d'environ 4 Mo en horaire et 20 Mo au quart d'heure.

**Sorties.**
- `data/processed/curves/curves_YYYYMMDD.parquet`, un fichier par jour (environ 250 Ko). Chaque ligne est un escalier de la courbe : `side` (`supply` ou `demand`), `price`, `mw`, `bid_type` et `matched`.

**Hypothèses** (en tête de `pce68.data.curves`).
- Quand l'Espagne et le Portugal ont des prix différents, on garde la courbe espagnole.
- Les offres complexes ne comptent que pour leur volume réellement accepté.
- Les flux d'interconnexion restent fixes.

**Commande.** `uv run python scripts/02_download_curves.py --start 2025-10-01 --end 2026-11-12 --every 1`

**Durée.** 18 min pour 408 jours : 8 Go transférés, 107 Mo gardés. Le fichier brut est supprimé après réduction, sauf avec `--keep-raw`.
