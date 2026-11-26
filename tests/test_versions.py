from datetime import date

import pytest

from pce68.data import omie, versions


class FakeResponse:
    def __init__(self, status: int, text: str = ""):
        self.status_code, self.text = status, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Serves the URLs in `files` (url -> text), 404 for any other URL; records the URLs requested."""

    def __init__(self, files: dict[str, str], status: int = 404):
        self.files, self.status, self.requested = files, status, []

    def get(self, url, timeout):
        self.requested.append(url)
        return FakeResponse(200, self.files[url]) if url in self.files else FakeResponse(self.status)


def url(v: int) -> str:
    return f"file.{v}"


def test_download_takes_version_1_with_a_single_request():
    s = FakeSession({"file.1": "a", "file.2": "b"})
    r, v = versions.download(s, url, timeout=1)
    assert (r.text, v) == ("a", 1)
    assert s.requested == ["file.1"]


def test_download_falls_back_to_the_corrected_version():
    s = FakeSession({"file.3": "c"})
    r, v = versions.download(s, url, timeout=1)
    assert (r.text, v) == ("c", 3)
    assert s.requested == ["file.1", "file.2", "file.3"]


def test_download_stops_after_max_version():
    s = FakeSession({})
    with pytest.raises(FileNotFoundError):
        versions.download(s, url, timeout=1)
    assert len(s.requested) == versions.MAX_VERSION


def test_download_does_not_try_other_versions_on_a_server_error():
    s = FakeSession({"file.2": "b"}, status=500)
    with pytest.raises(RuntimeError):
        versions.download(s, url, timeout=1)
    assert s.requested == ["file.1"]


def test_latest_ignores_empty_and_non_numeric_files(tmp_path):
    files = [("x_20250101.1", "a"), ("x_20250101.3", "c"), ("x_20250101.4", ""), ("x_20250101.tmp", "t")]
    for name, text in files:
        (tmp_path / name).write_text(text)
    assert versions.latest(tmp_path, "x_20250101").name == "x_20250101.3"
    assert versions.latest(tmp_path, "x_20250102") is None
    assert versions.latest(tmp_path / "missing", "x_20250101") is None


def marginalpdbc(price: float) -> str:
    return "MARGINALPDBC;\n" + "".join(f"2025;03;10;{p};{price};{price};\n" for p in range(1, 25)) + "*\n"


def test_omie_consolidar_uses_the_highest_version(tmp_path):
    (tmp_path / omie.nombre_fichero(date(2025, 3, 10), 1)).write_text(marginalpdbc(10.0), encoding="latin-1")
    (tmp_path / omie.nombre_fichero(date(2025, 3, 10), 2)).write_text(marginalpdbc(20.0), encoding="latin-1")
    serie = omie.consolidar(tmp_path)
    assert len(serie) == 24
    assert (serie["precio_es"] == 20.0).all()
    assert omie.fichero_local(tmp_path, date(2025, 3, 10)).name == "marginalpdbc_20250310.2"
