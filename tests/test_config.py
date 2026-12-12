"""B-03 (Datenpfade) und B-13 (KI-Key-Quellen). Kein KI-Aufruf."""
import os

import pytest

from app.core import vision
from app.settings import Settings, settings


def test_data_dir_default_ist_repo_data(monkeypatch):
    monkeypatch.delenv("ROOMR_DATA_DIR", raising=False)
    monkeypatch.delenv("ROOMR_UPLOAD_DIR", raising=False)
    s = Settings(_env_file=None)
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    assert s.data_dir == os.path.join(repo, "data")


def test_upload_dir_folgt_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ROOMR_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ROOMR_UPLOAD_DIR", raising=False)
    s = Settings(_env_file=None)
    assert s.upload_dir == str(tmp_path / "uploads")


def test_upload_dir_allein_gesetzt(tmp_path, monkeypatch):
    monkeypatch.setenv("ROOMR_UPLOAD_DIR", str(tmp_path / "u"))
    s = Settings(_env_file=None)
    assert s.upload_dir == str(tmp_path / "u")


def test_testlauf_nutzt_temp_ordner():
    import app.db
    app.db.engine.connect().close()  # SQLite legt die Datei erst beim Verbinden an
    assert settings.data_dir == os.environ["ROOMR_DATA_DIR"]
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    assert not settings.data_dir.startswith(repo)
    assert os.path.exists(os.path.join(settings.data_dir, "roomr.db"))


def test_key_aus_einstellung(monkeypatch):
    monkeypatch.setattr(settings, "deepseek_api_key", "dummy-key-aus-einstellung")
    assert vision._load_key() == "dummy-key-aus-einstellung"


def test_einstellung_hat_vorrang_vor_hermes_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=dummy-aus-datei\n")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "deepseek_api_key", "dummy-aus-einstellung")
    assert vision._load_key() == "dummy-aus-einstellung"


def test_rueckfall_auf_hermes_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text('DEEPSEEK_API_KEY="dummy-aus-datei"\n')
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    assert vision._load_key() == "dummy-aus-datei"


def test_ohne_key_runtimeerror_nennt_beide_wege(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))  # leer, keine .env
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    with pytest.raises(RuntimeError) as e:
        vision._load_key()
    assert "ROOMR_DEEPSEEK_API_KEY" in str(e.value) and ".env" in str(e.value)


async def test_ohne_key_liefert_502_err_vision_config(tmp_path, monkeypatch):
    import httpx
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(settings, "deepseek_api_key", "")
    from app.main import app
    from app.core.vision import _call

    @app.get("/_test_vision_cfg")
    def _probe():
        _call([], "m")  # scheitert vor jedem Netzwerkzugriff in _load_key

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/_test_vision_cfg")
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "ERR_VISION_CONFIG"


# --- RV-M-01 / B-14: leere Werte = Default; RV-S-03: Key-Isolation der Tests ---
_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _roomr_env_leeren(monkeypatch):
    for k in list(os.environ):
        if k.startswith("ROOMR_"):
            monkeypatch.delenv(k)


def _assert_defaults(s):
    assert s.port == 8790
    assert s.host == "127.0.0.1"
    assert s.data_dir == os.path.join(_REPO, "data")
    assert s.upload_dir == os.path.join(_REPO, "data", "uploads")


def test_env_example_unveraendert_ergibt_defaults(monkeypatch):
    _roomr_env_leeren(monkeypatch)
    _assert_defaults(Settings(_env_file=os.path.join(_REPO, ".env.example")))


def test_leere_umgebungswerte_ergeben_defaults(monkeypatch):
    _roomr_env_leeren(monkeypatch)
    monkeypatch.setenv("ROOMR_PORT", "")
    monkeypatch.setenv("ROOMR_DATA_DIR", "")
    monkeypatch.setenv("ROOMR_UPLOAD_DIR", "")
    _assert_defaults(Settings(_env_file=None))


def test_nicht_leerer_wert_gilt_weiter(monkeypatch):
    _roomr_env_leeren(monkeypatch)
    monkeypatch.setenv("ROOMR_PORT", "9001")
    assert Settings(_env_file=None).port == 9001


def test_testlauf_isoliert_ki_key():
    """RV-S-03: conftest setzt HERMES_HOME auf Temp-Ordner und entfernt DEEPSEEK_API_KEY."""
    tmp = os.path.dirname(os.environ["ROOMR_DATA_DIR"])  # Temp-Ordner des conftest
    assert os.environ["HERMES_HOME"] == os.path.join(tmp, "hermes")
    assert os.path.realpath(os.environ["HERMES_HOME"]) != os.path.realpath(os.path.expanduser("~/.hermes"))
    assert "DEEPSEEK_API_KEY" not in os.environ
    assert settings.deepseek_api_key == "test-deepseek-key-nicht-echt"
    assert vision._load_key() == "test-deepseek-key-nicht-echt"
