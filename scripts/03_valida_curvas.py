"""Comprueba la lectura de las curvas: su cruce debe dar el precio que publico OMIE.

    uv run python scripts/03_valida_curvas.py --dia 2025-05-15

Para cada periodo del dia compara el precio donde se cruzan la oferta y la demanda con
el precio de data/raw/omie/marginalpdbc_AAAAMMDD.1. Se hace con las tres formas de tratar
las ofertas complejas de pce68.data.curvas.precios: su volumen casado (por defecto), todo
lo ofertado, o sin ellas. En los periodos en que España y Portugal casaron a precios distintos
se usa la curva ES (ver pce68.data.curvas); el resumen se da para todo el dia y para los
periodos sin separacion.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd

from pce68.data import omie
from pce68.data.curvas import fichero_local, parsear_curvas, precios

ROOT = Path(__file__).resolve().parents[1]


def cargar_curvas(dia: date) -> pd.DataFrame:
    crudo = fichero_local(ROOT / "data" / "raw" / "curva_pbc", dia)
    procesado = ROOT / "data" / "processed" / "curvas" / f"curvas_{dia:%Y%m%d}.parquet"
    if crudo is not None:
        return parsear_curvas(crudo.read_bytes().decode("latin-1"))
    if procesado.exists():
        return pd.read_parquet(procesado)
    raise SystemExit(f"No hay curvas de {dia}: descargalas con scripts/02_descarga_curvas.py")


def compara(dia: date) -> pd.DataFrame:
    """Precio publicado y cruce de las curvas en cada periodo de `dia`, con los tres modos."""
    ruta_omie = omie.fichero_local(ROOT / "data" / "raw" / "omie", dia)
    if ruta_omie is None:
        raise SystemExit(f"No esta el marginalpdbc de {dia}: ejecuta antes scripts/01_descarga_omie.py")
    publicado = omie.parsear(ruta_omie.read_text(encoding="latin-1"))
    publicado = publicado[["timestamp_utc", "precio_es", "precio_pt"]]

    curvas = cargar_curvas(dia)
    t = publicado
    modos = (("casadas", "cruce"), ("ofertadas", "cruce_ofertadas"), ("no", "cruce_sin_complejas"))
    for modo, col in modos:
        cruce = precios(curvas, complejas=modo).rename(columns={"precio_eur_mwh": col})
        t = t.merge(cruce, on="timestamp_utc")
        t[col.replace("cruce", "dif")] = t[col] - t["precio_es"]
    t["iberico"] = t["precio_es"] == t["precio_pt"]
    t.insert(0, "hora", t["timestamp_utc"].dt.tz_convert(omie.TZ).dt.strftime("%H:%M"))
    return t


def resumen(dia: date, t: pd.DataFrame) -> dict:
    """Una fila por dia: resolucion, periodos y, por modo, |dif| maxima, mediana y periodos a < 0,01."""
    fila = {"dia": dia, "resolucion_min": int(t["resolucion_min"].iloc[0]) if "resolucion_min" in t
            else 24 * 60 // len(t), "periodos": len(t), "con_separacion": int((~t["iberico"]).sum())}
    for nombre, modo in (("dif", "casadas"), ("dif_ofertadas", "ofertadas"), ("dif_sin_complejas", "no")):
        d = t[nombre].abs()
        fila[f"max_{modo}"] = d.max()
        fila[f"mediana_{modo}"] = d.median()
        fila[f"exactos_{modo}"] = int((d < 0.01).sum())
        fila[f"p95_{modo}"] = d.quantile(0.95)
    return fila


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dia", type=date.fromisoformat, nargs="+", default=[date(2025, 5, 15)],
                   help="uno o varios dias; con varios solo se imprime el resumen por dia")
    p.add_argument("--csv", type=Path, help="guarda el resumen por dia en este CSV")
    args = p.parse_args()

    if len(args.dia) > 1 or args.csv:
        filas = []
        for dia in args.dia:
            try:
                filas.append(resumen(dia, compara(dia)))
            except SystemExit as e:
                print(f"{dia}: {e}")
        r = pd.DataFrame(filas)
        pd.set_option("display.width", 250)
        cols = ["dia", "periodos", "con_separacion"] + [f"{m}_{modo}" for modo in ("casadas", "no")
                                                       for m in ("max", "p95", "mediana", "exactos")]
        print(r[cols].round(2).to_string(index=False))
        if args.csv:
            r.to_csv(args.csv, index=False, float_format="%.3f")
            print(f"\nGuardado en {args.csv}")
        return

    dia = args.dia[0]
    t = compara(dia)
    pd.set_option("display.width", 200)
    print(t.drop(columns="timestamp_utc").round(2).to_string(index=False))

    print(f"\n{dia}: {len(t)} periodos, {t['iberico'].sum()} sin separacion Espana-Portugal")
    grupos = (("todos", t), ("sin separacion", t[t["iberico"]]), ("con separacion", t[~t["iberico"]]))
    for grupo, sub in grupos:
        for nombre in ("dif", "dif_ofertadas", "dif_sin_complejas"):
            d = sub[nombre].abs()
            if len(d):
                print(f"  {grupo:15s} {nombre:18s} mediana |dif| = {d.median():.3f} €/MWh, "
                      f"max = {d.max():.2f}, dentro de 0,01: {(d < 0.01).sum()}/{len(d)}")


if __name__ == "__main__":
    main()
