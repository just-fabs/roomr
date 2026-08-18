"""Cloud-KI-Anbindung (Vision) für Roomr.

Verantwortlich:
- Objekt- + Raumerkennung aus Fotos (Ist-Zustand)
- Eich-Skalierung (1 bekannte Länge -> cm-Maße)
- Top-Down-Grundriss-Daten (Wände, Türen, Fenster, Objekte)
- Layout-Vorschläge (kontextabhängig)
- Bewertung (Funktionalität + Ästhetik)

Nutzt einen OpenAI-kompatiblen Vision-Endpoint (GPT-4o o.ä.). Key bleibt serverseitig.
"""
import base64
import json

import httpx

from app.settings import settings

_VISION_URL = "https://api.openai.com/v1/chat/completions"


def _encode_image(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _call_vision(messages: list, temperature: float = 0.2) -> dict:
    """Führt einen Vision-Chat-Call aus und liefert die Antwort als dict."""
    payload = {
        "model": settings.vision_model,
        "messages": messages,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    r = httpx.post(_VISION_URL, json=payload, headers=headers, timeout=120)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def analyze_room(image_paths: list[str], eich_referenz_cm: float, eich_beschreibung: str) -> dict:
    """Digitalisiert einen Raum aus mehreren Fotos.

    Liefert: {raum: {breite_cm, tiefe_cm}, objekte: [{name, kategorie, x, y, breite_cm, tiefe_cm, hoehe_cm}], grundriss: {waende, tueren, fenster}}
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
    return _call_vision(messages)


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
    return _call_vision(messages, temperature=0.4)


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
    return _call_vision(messages, temperature=0.3)
