"""DeepSeek-Anbindung für Roomr (Vision + Layout + Bewertung) — Direkt-API.

Verantwortlich:
- Objekt- + Raumerkennung aus Fotos (Ist-Zustand)  → deepseek-v4-flash-vision-exp
- Eich-Skalierung (1 bekannte Länge -> cm-Maße)
- Top-Down-Grundriss-Daten
- Layout-Vorschläge (Text)                          → deepseek-v4-flash
- Bewertung (Text)                                  → deepseek-v4-flash

Alle Calls gehen direkt an die DeepSeek-API (OpenAI-kompatibel). Kein GPT/kein
OpenRouter mehr im Code. Der API-Key wird serverseitig aus der Hermes-.env
gelesen (ROOMR_DEEPSEEK_API_KEY, sonst ~/.hermes/.env → DEEPSEEK_API_KEY) und NIE in die App oder ins Repo
geschrieben.
"""
import json
import math
import os

import httpx

from app.settings import settings

_DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
_VISION_MODEL = "deepseek-v4-flash-vision-exp"
_TEXT_MODEL = "deepseek-v4-flash"

def _hermes_env_path() -> str:
    return os.path.join(os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes"), ".env")


def _load_key() -> str:
    """DeepSeek-Key: zuerst ROOMR_DEEPSEEK_API_KEY, sonst DEEPSEEK_API_KEY aus $HERMES_HOME/.env."""
    key = (settings.deepseek_api_key or "").strip()
    if key:
        return key
    path = _hermes_env_path()
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line.startswith("DEEPSEEK_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val and not val.startswith("#"):
                        return val
    except OSError:
        pass
    raise RuntimeError(
        "DeepSeek-Key fehlt: ROOMR_DEEPSEEK_API_KEY setzen oder DEEPSEEK_API_KEY in "
        "$HERMES_HOME/.env (Standard ~/.hermes/.env) eintragen"
    )


def _encode_image(path: str) -> str:
    with open(path, "rb") as f:
        import base64
        return base64.b64encode(f.read()).decode()


def _call(messages: list, model: str, temperature: float = 0.2) -> dict:
    """Führt einen Chat-Call direkt gegen die DeepSeek-API aus (OpenAI-kompatibel)."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {_load_key()}"}
    r = httpx.post(_DEEPSEEK_URL, json=payload, headers=headers, timeout=180)
    r.raise_for_status()
    # Defensiv: 200-Fehlerbody, leere `choices`, fehlendes `message` oder `content: null`
    # (bei reinen Reasoning-Antworten real) dürfen kein TypeError/AttributeError -> 500 werden,
    # sondern ein klares 502 (ERR_VISION_RESPONSE). Auch Nicht-dict-Antworten (`[]`, `"text"`)
    # hier einmalig abfangen, damit die 502-Normalisierung in den Aufrufern greift.
    message = None
    try:
        choices = r.json().get("choices") or []
        message = choices[0].get("message") if choices else None
    except (IndexError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        message = None
    if not isinstance(message, dict):
        raise json.JSONDecodeError("KI-Antwort ohne gültiges choices/message", "", 0)
    content = (message.get("content") or message.get("reasoning_content") or "").strip()
    if not content:
        raise json.JSONDecodeError("KI-Antwort ohne Inhalt (content/reasoning_content leer)", "", 0)
    def _ablehnen(konstante: str):
        # NaN/Infinity sind kein JSON; Python nimmt sie sonst stillschweigend an (RV-S-01)
        raise json.JSONDecodeError(f"KI-Antwort enthält {konstante}", content, 0)

    def _endlich(text: str) -> float:
        # `1e400` ist gültiges JSON, ergibt in Python aber inf (parse_constant sieht es nicht)
        wert = float(text)
        if not math.isfinite(wert):
            raise json.JSONDecodeError(f"KI-Antwort enthält nicht endliche Zahl {text[:20]}", content, 0)
        return wert

    def _ganzzahl(text: str) -> int:
        # sehr lange Ziffernfolgen (>4300 Stellen) lösen sonst ValueError aus; Größe wird später geprüft
        try:
            return int(text)
        except ValueError:
            raise json.JSONDecodeError("KI-Antwort enthält unzulässig große Ganzzahl", content, 0)

    data = json.loads(content, parse_constant=_ablehnen, parse_float=_endlich, parse_int=_ganzzahl)
    if not isinstance(data, dict):
        # z.B. JSON-Array als Top-Level -> in _ai_object_list/.get wäre das ein AttributeError(500)
        raise json.JSONDecodeError("KI-Antwort ist kein JSON-Objekt", "", 0)
    try:
        # einzelne Surrogate (\\ud800) sind nicht als UTF-8 ausgebbar -> sonst 500 bei der Antwort
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (UnicodeEncodeError, ValueError):
        raise json.JSONDecodeError("KI-Antwort nicht als UTF-8/JSON ausgebbar", "", 0)
    return data


def analyze_room(image_paths: list[str], eich_referenz_cm: float, eich_beschreibung: str) -> dict:
    """Digitalisiert einen Raum aus mehreren Fotos (deepseek-v4-flash-vision-exp).

    Liefert: {raum: {breite_cm, tiefe_cm}, objekte: [...], grundriss: {...}}
    """
    text = (
        "Du bist Raumplanungs-KI. Analysiere die Fotos eines Raums und erstelle eine "
        "Top-Down-Grundriss-Architektur (Ist-Zustand). "
        f"Eich-Referenz: eine bekannte Länge von {eich_referenz_cm} cm, die sich auf '{eich_beschreibung}' bezieht. "
        "Nutze das, um ALLE Maße in cm zu skalieren (Raum + Objekte). "
        "Antworte als JSON mit exakt dieser Struktur:\n"
        '{"raum": {"breite_cm": <float>, "tiefe_cm": <float>}, '
        '"objekte": [{"name": "", "kategorie": "", "x": <cm>, "y": <cm>, '
        '"breite_cm": <float>, "tiefe_cm": <float>, "hoehe_cm": <float>}], '
        '"grundriss": {"waende": [{"x1":0,"y1":0,"x2":0,"y2":0}], '
        '"tueren": [{"x":0,"y":0}], "fenster": [{"x":0,"y":0}]}}'
        "Koordinaten relativ zur Grundriss-Ecke oben-links. Sei konservativ mit Maßen."
    )
    content_parts: list[dict] = [{"type": "text", "text": text}]
    for p in image_paths:
        content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_encode_image(p)}"}})
    messages = [{"role": "user", "content": content_parts}]
    return _call(messages, _VISION_MODEL)


def suggest_layout(raum_breite_cm: float, raum_tiefe_cm: float, objekte: list[dict], ziel: str) -> dict:
    """Erstellt ein optimiertes Layout basierend auf Raum-Ziel (deepseek-v4-flash)."""
    prompt = (
        "Du bist Innenarchitekt. Erstelle ein optimales Top-Down-Layout für einen Raum "
        f"{raum_breite_cm} x {raum_tiefe_cm} cm. Ziel des Nutzers: '{ziel}'. "
        f"Gegebene Objekte (name, x, y, breite_cm, tiefe_cm): {json.dumps(objekte, ensure_ascii=False)}. "
        "Verschiebe die Objekte für maximalen Nutzen gemäß Ziel. "
        'Antworte als JSON: {"layout": [{"name":"", "x":<cm>, "y":<cm>, "breite_cm":<f>, "tiefe_cm":<f>, "rot_deg":<f>}], '
        '"begruendung": "", "neue_moebel": [{"name":"", "breite_cm":<f>, "tiefe_cm":<f>, "kauf_hinweis":""}]}'
    )
    messages = [{"role": "user", "content": prompt}]
    return _call(messages, _TEXT_MODEL, temperature=0.4)


def evaluate_layout(raum_breite_cm: float, raum_tiefe_cm: float, layout: list[dict], ziel: str) -> dict:
    """Bewertet ein Layout (0-100) nach Funktionalität + Ästhetik (deepseek-v4-flash)."""
    prompt = (
        "Bewerte folgendes Raum-Layout (Top-Down, cm) für einen Raum "
        f"{raum_breite_cm}x{raum_tiefe_cm} cm, Ziel: '{ziel}'. Layout: {json.dumps(layout, ensure_ascii=False)}. "
        "Prüfe: Überlappungen, freie Wege, Erreichbarkeit, Zoneneinteilung, Ästhetik-Balance. "
        'Antworte als JSON: {"funktionalitaet": <0-100>, "aesthetik": <0-100>, "gesamt": <0-100>, '
        '"kommentar": "", "tipps": ["..."]}'
    )
    messages = [{"role": "user", "content": prompt}]
    return _call(messages, _TEXT_MODEL, temperature=0.3)