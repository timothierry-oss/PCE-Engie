import sys
import pandas as pd
from pce68.modelo.prevision import lee_prevision

df, _ = lee_prevision(sys.argv[1])
a, h = df["FechaLocal"].dt.year.rename("year"), df["FechaLocal"].dt.hour
n = a.value_counts().sort_index()
prod = ["NUCLEAR_ES", "CCGT_ES", "EOLICA_ES", "SOLAR_PV_ES", "SOLAR_TERM_ES", "HIDRO_ES", "FLUY_ES",
        "COGEN_ES", "OTROS_ES", "P_BOMBEO_ES", "IMPORT_ES"]
b = df[prod].sum(axis=1) + df["DEMANDA_ES"] + df["EXPORT_ES"]
mid = h.isin([13, 14])
eg = df["HIDRO_ES"] == df["P_BOMBEO_ES"]
t = pd.DataFrame({
    "balance_13_14h_gw": b[mid].groupby(a[mid]).mean() / 1000,
    "balance_13_14h_excl_imports_gw": (b - df["IMPORT_ES"])[mid].groupby(a[mid]).mean() / 1000,
    "balance_mean_24h_gw": b.groupby(a).mean() / 1000,
    "surplus_gwh_per_day": b.clip(lower=0).groupby(a).sum() / 1000 / n * 24,
    "deficit_gwh_per_day": (-b).clip(lower=0).groupby(a).sum() / 1000 / n * 24,
    "pumped_hydro_output_gwh_per_day": df["P_BOMBEO_ES"].groupby(a).sum() / 1000 / n * 24,
    "mean_price_when_surplus_gt_10gw": df["PRECIO_ES"][b > 10000].groupby(a[b > 10000]).mean(),
    "hidro_eq_bombeo_pct": eg.groupby(a).mean() * 100,
    "hidro_eq_bombeo_both_zero_pct": (eg & (df["HIDRO_ES"] == 0)).groupby(a).mean() * 100,
    "hidro_eq_bombeo_gt_1mw_hours": (eg & (df["HIDRO_ES"] > 1)).groupby(a).sum(),
    "solar_pv_max_mw": df["SOLAR_PV_ES"].groupby(a).max(),
})
t.round(1).to_csv(sys.argv[2], float_format="%.1f")
print(t.round(1).to_string())
