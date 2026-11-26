# 07 · Télécharger les fondamentaux du marché depuis ESIOS (`scripts/07_download_fundamentals.py`)

**À quoi il sert.** Il récupère les conditions de marché, au quart d'heure, qui servent de variables explicatives aux modèles : demande, éolien, solaire, hydraulique, nucléaire, cycles combinés, cogénération, échanges et pompage.

**Entrées.**
- L'API ESIOS de Red Eléctrica, avec un jeton personnel placé dans `.env` sous la forme `ESIOS_TOKEN=...` (jamais commité).
- La liste des indicateurs, dans `config/base.yaml`, section `fundamentals`.

**Sorties.** `data/processed/fundamentals.parquet`, avec en plus la colonne `residual_demand` (demande moins éolien moins solaire).

**Hypothèses** (en tête de `pce68.data.esios`).
- On garde la zone péninsulaire.
- Les valeurs horaires sont répétées sur les quatre quarts d'heure.
- Pour chacun des 14 identifiants, le nom officiel renvoyé par ESIOS correspond à la colonne (vérifié le 26/11/2026). La zone géographique de chaque indicateur reste à vérifier.

**Commande.** `uv run python scripts/07_download_fundamentals.py [--search "eolica"]`

**Durée.** 10 min.
