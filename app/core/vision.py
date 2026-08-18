"""Cloud-KI-Anbindung (Vision) für Roomr via OpenRouter (OpenAI-kompatibel).

Verantwortlich:
- Objekt- + Raumerkennung aus Fotos (Ist-Zustand)
- Eich-Skalierung (1 bekannte Länge -> cm-Maße)
- Top-Down-Grundriss-Daten
- Layout-Vorschläge (kontextabhängig)
- Bewertung (Funktionalität + Ästhetik)

Nutzt OpenRouter (gleiche Chat-Completions-API wie OpenAI). Der Key wird serverseitig
aus der Hermes-.env gelesen (~/.hermes/.env → OPENROUTER_API_KEY) und NIE in die App
oder ins Repo geschrieben. Modelle: gpt-4o (Analyse) / gpt-4o-mini (Layout/Bewertung).
"""
import base64
import json
import os

import httpx

# OpenRouter-Endpoint (OpenAI-kompatibel)
_VISION_URL = "https://openrouter.ai/api/v1/chat/completions"
_ANALYZE_MODEL = "openai/gpt-4o-2024-11-20"
_LIGHT_MODEL = "openai/gpt-4o-mini"

_HERMES_ENV = os.environ.get("HERMES_HOME", "/home/fabs/.hermes") + "/.env"


def _load_key() -> str:
    """Liest OPENROUTER_API_KEY aus der Hermes-.env (serverseitig, nie in App/Repo)."""
    try:
        with open(_HERMES_ENV) as f:
            for line in f:
                line = line.strip()
                if line.startswith("OPENROUTER_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val and not val.startswith("#"):
                        return val
    except OSError as exc:
        raise RuntimeError(f"OpenRouter-Konfig nicht lesbar: {exc}")
    raise RuntimeError("OPENROUTER_API_KEY fehlt in ~/.hermes/.env")


def _encode_image(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _call_vision(messages: list, model: str, temperature: float = 0.2) -> dict:
    """Führt einen Vision-Chat-Call über OpenRouter aus."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {_load_key()}"}
    r = httpx.post(_VISION_URL, json=payload, headers=headers, timeout=180)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def analyze_room(image_paths: list[str], eich_referenz_cm: float, eich_beschreibung: str) -> dict:
    """Digitalisiert einen Raum aus mehreren Fotos.

    Liefert: {raum: {breite_cm, tiefe_cm}, objekte: [...], grundriss: {...}}
    """
    content_parts: list[dict] = [{
        "type": "text",
        "text": (
            "Du bist Raumplanungs-KI. Analysiere die Fotos eines Raums und erstelle eine "
            "Top-Down-Grundriss-Architektur (Ist-Zustand). "
            f"Eich-Referenz: eine bekannte Länge von {eich_referenz_cm} cm, die sich auf '{eich_beschreibung}' bezieht. "
            "Nutze das, um ALLE Maße in cm zu skalieren (Raum + Objekte). "
            "Antworte als JSON mit exakt dieser Struktur:\n"
            "{\"raum\": {\"breite_cm\": <float>, \"tiefe_cm\": <float>}, "
            "\"objekte\": [{\"name\": \"\", \"kategorie\": \"\", \"x\": <cm>, \"y\": <cm>, "
            "\"breite_cm\": <float>, \"tiefe_cm\": <float>, \"hoehe_cm\": <float>}], "
            "\"grundriss\": {\"waende\": [{\"x1\":0,\"y1\":0,\"x2\":0,\"y2\":0}], "
            "\"tueren\": [{\"x\":0,\"y\":0}], \"fenster\": [{\"x\":0,\"y\":0}]}}"
            "\nKoordinaten relativ zur Grundriss-Ecke oben-links. Sei konservativ mit Maßen."
        ),
    }]
    for p in image_paths:
        content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_encode_image(p)}"}})

    messages = [{"role": "user", "content": content_parts}]
    return _call_vision(messages, _ANALYZE_MODEL)


def suggest_layout(raum_breite_cm: float, raum_tiefe_cm: float, objekte: list[dict], ziel: str) -> dict:
    """Erstellt ein optimiertes Layout basierend auf Raum-Ziel (kontextabhängig)."""
    prompt = (
        "Du bist Innenarchitekt. Erstelle ein optimales Top-Down-Layout für einen Raum "
        f"{raum_breite_cm} x {raum_tiefe_cm} cm. Ziel des Nutzers: '{ziel}'. "
        f"Gegebene Objekte (name, x, y, breite_cm, tiefe_cm): {json.dumps(objekte, ensure_ascii=False)}. "
        "Verschiebe die Objekte für maximalen Nutzen gemäß Ziel. "
        "Antworte als JSON: {\"layout\": [{\"name\":\"\", \"x\":<cm>, \"y\":<cm>, \"breite_cm\":<f>, \"tiefe_cm\":<f>, \"rot_deg\":<f>}], "
        "\"begruendung\": \"\", \"neue_moebel\": [{\"name\":\"\", \"breite_cm\":<f>, \"tiefe_cm\":<f>, \"kauf_hinweis\":\"\"}]}"
    )
    messages = [{"role": "user", "content": prompt}]
    return _call_vision(messages, _LIGHT_MODEL, temperature=0.4)


def evaluate_layout(raum_breite_cm: float, raum_tiefe_cm: float, layout: list[dict], ziel: str) -> dict:
    """Bewertet ein Layout (0-100) nach Funktionalität + Ästhetik."""
    prompt = (
        "Bewerte folgendes Raum-Layout (Top-Down, cm) für einen Raum "
        f"{raum_breite_cm}x{raum_tiefe_cm} cm, Ziel: '{ziel}'. Layout: {json.dumps(layout, ensure_ascii=False)}. "
        "Prüfe: Überlappungen, freie Wege, Erreichbarkeit, Zoneneinteilung, Ästhetik-Balance. "
        "Antworte als JSON: {\"funktionalitaet\": <0-100>, \"aesthetik\": <0-100>, \"gesamt\": <0-100>, "
        "\"kommentar\": \"\", \"tipps\": [\"...\"]}"
    )
    messages = [{"role": "user", "content": prompt}]
    return _call_vision(messages, _LIGHT_MODEL, temperature=0.3)
