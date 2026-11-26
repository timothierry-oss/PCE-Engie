from datetime import date

import pandas as pd
import pytest

from pce68.data import esios

DAY = date(2026, 9, 1)  # local midnight = 2026-08-31 22:00 UTC (CEST)


class Response:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class Session:
    """Stands in for requests.Session: always returns the same values, without network."""

    def __init__(self, data):
        self.data = data

    def get(self, url, params=None, timeout=None):
        return Response(self.data)


def _values(start_utc: str, n: int, step: pd.Timedelta, geo: str, value=lambda i: float(i)):
    t0 = pd.Timestamp(start_utc)
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return [{"value": value(i), "datetime_utc": (t0 + i * step).strftime(fmt), "geo_name": geo}
            for i in range(n)]


def test_hourly_is_repeated_over_quarters_and_the_peninsula_is_kept():
    h = pd.Timedelta(hours=1)
    vals = _values("2026-08-31T00:00:00Z", 72, h, "Peninsular") + \
        _values("2026-08-31T00:00:00Z", 72, h, "Baleares", value=lambda i: -1.0)
    s = Session({"indicator": {"name": "Demanda real", "values": vals}})
    name, series = esios.indicator(s, 1293, DAY, DAY)
    assert name == "Demanda real"
    assert len(series) == 96 and series.notna().all()
    assert series.index[0] == pd.Timestamp("2026-08-31T22:00:00Z")
    assert list(series.iloc[:5]) == [22.0, 22.0, 22.0, 22.0, 23.0]  # hour 22 UTC over its 4 quarters
    assert (series >= 0).all()  # nothing from the Balearic Islands


def test_five_minute_values_are_averaged_per_quarter():
    vals = _values("2026-08-31T22:00:00Z", 288, pd.Timedelta(minutes=5), "Peninsular")
    _, series = esios.indicator(Session({"indicator": {"name": "Eolica", "values": vals}}), 551, DAY, DAY)
    assert len(series) == 96
    assert series.iloc[0] == pytest.approx(1.0) and series.iloc[1] == pytest.approx(4.0)


def test_spain_zone_if_no_peninsular_one_and_error_if_none():
    v = pd.DataFrame({"geo_name": ["España", "Portugal", "Francia"], "value": [1.0, 2.0, 3.0]})
    assert list(esios._zone(v)["value"]) == [1.0]
    with pytest.raises(ValueError):
        esios._zone(pd.DataFrame({"geo_name": ["Portugal", "Francia"], "value": [2.0, 3.0]}))


def test_search_ignores_accents_and_case():
    cat = {"indicators": [{"id": 1293, "name": "Demanda real"},
                          {"id": 551, "name": "Generación T.Real eólica"}]}
    assert esios.search(Session(cat), "EOLICA") == [(551, "Generación T.Real eólica")]


def test_without_token_stops_with_a_message(monkeypatch, tmp_path):
    monkeypatch.delenv("ESIOS_TOKEN", raising=False)
    monkeypatch.setattr(esios, "ENV", tmp_path / ".env")
    with pytest.raises(SystemExit):
        esios.token()


def test_token_from_env_file_and_the_environment_variable_wins(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('OTHER=1\nESIOS_TOKEN="abc123"\n', encoding="utf-8")
    monkeypatch.setattr(esios, "ENV", env)
    monkeypatch.delenv("ESIOS_TOKEN", raising=False)
    assert esios.token() == "abc123"
    monkeypatch.setenv("ESIOS_TOKEN", "from_the_environment")
    assert esios.token() == "from_the_environment"
