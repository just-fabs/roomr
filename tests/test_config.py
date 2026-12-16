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
    monkeypatch.setattr(settings, "ai_api_key", "dummy-key-aus-einstellung")
    assert vision._load_key() == "dummy-key-aus-einstellung"


@pytest.mark.parametrize("feld,variable,pruefer", [
    ("ai_api_key", "ROOMR_AI_API_KEY", lambda: vision._load_key()),
    ("ai_base_url", "ROOMR_AI_BASE_URL", lambda: vision._chat_url()),
    ("ai_vision_model", "ROOMR_AI_VISION_MODEL", lambda: vision._vision_model()),
    ("ai_text_model", "ROOMR_AI_TEXT_MODEL", lambda: vision._text_model()),
])
@pytest.mark.parametrize("leer", ["", "   "])
def test_fehlende_variable_wird_benannt(monkeypatch, feld, variable, pruefer, leer):
    monkeypatch.setattr(settings, feld, leer)
    with pytest.raises(RuntimeError) as e:
        pruefer()
    assert variable in str(e.value)


@pytest.mark.parametrize("basis", [
    "https://ki.example.invalid/v1",
    "https://ki.example.invalid/v1/",
    "https://ki.example.invalid/v1//",
])
def test_url_zusammenbau_mit_und_ohne_schraegstrich(monkeypatch, basis):
    monkeypatch.setattr(settings, "ai_base_url", basis)
    assert vision._chat_url() == "https://ki.example.invalid/v1/chat/completions"


def _fake_post(monkeypatch):
    import httpx
    gesehen = {}

    def post(url, json=None, headers=None, timeout=None):
        gesehen.update(url=url, payload=json, headers=headers)
        antwort = {"choices": [{"message": {"content": "{}"}}]}
        return httpx.Response(200, json=antwort, request=httpx.Request("POST", url))

    monkeypatch.setattr(vision.httpx, "post", post)
    return gesehen


def test_modelle_url_und_key_landen_im_aufruf(monkeypatch):
    monkeypatch.setattr(settings, "ai_base_url", "https://ki.example.invalid/v1/")
    monkeypatch.setattr(settings, "ai_api_key", "dummy-key")
    monkeypatch.setattr(settings, "ai_vision_model", "vision-x")
    monkeypatch.setattr(settings, "ai_text_model", "text-y")
    gesehen = _fake_post(monkeypatch)
    msgs = [{"role": "user", "content": "x"}]

    vision._call(msgs, vision._vision_model())
    assert gesehen["payload"]["model"] == "vision-x"
    assert gesehen["url"] == "https://ki.example.invalid/v1/chat/completions"
    assert gesehen["headers"]["Authorization"] == "Bearer dummy-key"

    vision._call(msgs, vision._text_model())
    assert gesehen["payload"]["model"] == "text-y"


def test_fachfunktionen_waehlen_das_richtige_modell(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ai_vision_model", "vision-x")
    monkeypatch.setattr(settings, "ai_text_model", "text-y")
    gesehen = _fake_post(monkeypatch)
    bild = tmp_path / "f.jpg"
    bild.write_bytes(b"\xff\xd8nicht-echt")

    vision.analyze_room([str(bild)], 100.0, "Tür")
    assert gesehen["payload"]["model"] == "vision-x"
    vision.suggest_layout(300, 400, [], "Arbeiten")
    assert gesehen["payload"]["model"] == "text-y"
    gesehen.clear()
    vision.evaluate_layout(300, 400, [], "Arbeiten")
    assert gesehen["payload"]["model"] == "text-y"


async def test_ohne_key_liefert_502_err_vision_config(monkeypatch):
    import httpx
    monkeypatch.setattr(settings, "ai_api_key", "")
    from app.main import app
    from app.core.vision import _call

    @app.get("/_test_vision_cfg")
    def _probe():
        _call([], "m")  # scheitert vor jedem Netzwerkzugriff in _load_key

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/_test_vision_cfg")
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "ERR_VISION_CONFIG"
    assert "ROOMR_AI_API_KEY" in r.json()["error"]["message"]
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


def test_testlauf_isoliert_ki_konfiguration():
    """conftest setzt die KI-Variablen auf Wegwerf-Werte (echte Werte der Shell werden überschrieben)."""
    assert settings.ai_api_key == "test-ki-key-nicht-echt"
    assert settings.ai_base_url.endswith(".invalid/v1")
    assert vision._load_key() == "test-ki-key-nicht-echt"
