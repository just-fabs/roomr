# Roomr

Roomr hilft beim Einrichten von Räumen: Aus Fotos eines Raums schätzt eine Cloud-KI Maße und Objekte, die man in der App am Grundriss anpassen kann. Das Backend (FastAPI, SQLite) hält Räume, Objekte und Layouts und ruft die KI serverseitig auf.

## Aufbau

- Backend im Repo-Root: `app/` (FastAPI), `tests/` (pytest), `pyproject.toml`.
- App in `mobile/` (Expo / React Native, TypeScript).
- `systemd/` enthält Vorlagen mit alten Pfaden. Das Backend ist aktuell nicht deployed.

## Backend einrichten

```bash
uv venv .venv && uv pip install -e '.[dev]'
```

## Tests

```bash
.venv/bin/pytest tests/ -q
```

Die Tests laufen ohne Umgebungsvariablen und ohne `.env`: Sie nutzen einen Temp-Ordner und Wegwerf-Werte, die KI ist ein Fake.

## Lokal starten

```bash
cp .env.example .env   # Werte eintragen, .env wird nicht committet
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port <port>
```

Zum Anmelden braucht das Backend mindestens `ROOMR_JWT_SECRET`, `ROOMR_ADMIN_USER`, `ROOMR_ADMIN_PASSWORD_SALT` und `ROOMR_ADMIN_PASSWORD_HASH`. Ohne KI-Einstellungen laufen alle Endpunkte, die keine KI brauchen (Anmeldung, Räume und Objekte verwalten). Welche KI-Funktion welche Einstellungen braucht, steht unter „Umgebungsvariablen“. Ein leerer Wert in `.env` (z. B. `ROOMR_PORT=`) gilt als nicht gesetzt, es greift der Default. Host und Port werden über die uvicorn-Optionen gesetzt, nicht über die Umgebung.

## Umgebungsvariablen

Einstellungen kommen aus der Umgebung oder aus einer `.env` im Arbeitsordner (Präfix `ROOMR_`). Vorlage: `.env.example`.

| Variable | Zweck | Pflicht? |
|---|---|---|
| `ROOMR_HOST` | In `app/settings.py` deklariert (Default `127.0.0.1`), vom Code derzeit nicht gelesen. Adresse über `uvicorn --host` setzen. | optional |
| `ROOMR_PORT` | Wie `ROOMR_HOST` (Default `8790`), vom Code derzeit nicht gelesen. Port über `uvicorn --port` setzen. | optional |
| `ROOMR_JWT_SECRET` | Geheimnis zum Signieren der Anmelde-Tokens. | Pflicht für Anmeldung |
| `ROOMR_ADMIN_USER` | Benutzername des Admin-Logins. | Pflicht für Anmeldung |
| `ROOMR_ADMIN_PASSWORD_SALT` | Salt des Admin-Passwort-Hashes. | Pflicht für Anmeldung |
| `ROOMR_ADMIN_PASSWORD_HASH` | Hash des Admin-Passworts. | Pflicht für Anmeldung |
| `ROOMR_DEVICE_TOKEN` | Statisches Geräte-Token für die App. Muss derselbe Wert sein wie `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` beim App-Bau. | optional |
| `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` | Nur beim App-Bau (nicht im Backend): Geräte-Token, das Expo fest in die App einsetzt. Lokal in `mobile/.env.local`, bei EAS als Umgebungsvariable des Builds. Vorlage: `mobile/.env.example`. | Pflicht für die App |
| `ROOMR_DATA_DIR` | Datenordner mit `roomr.db` und `uploads/`. Default: `data/` im Repo. | optional |
| `ROOMR_UPLOAD_DIR` | Ordner für Foto-Uploads. Default: `<ROOMR_DATA_DIR>/uploads`. | optional |
| `ROOMR_AI_API_KEY` | API-Key des KI-Dienstes. | nötig für Analyse, Vorschlag und Bewertung |
| `ROOMR_AI_BASE_URL` | Basis-URL eines OpenAI-kompatiblen Endpunkts (ohne `/chat/completions`, ein abschließender `/` ist egal). | nötig für Analyse, Vorschlag und Bewertung |
| `ROOMR_AI_VISION_MODEL` | Modellname für die Foto-Analyse (mit Bild-Eingabe). | nur für die Analyse |
| `ROOMR_AI_TEXT_MODEL` | Modellname für Layout-Vorschläge und Bewertung. | nur für Vorschlag und Bewertung |
| `ROOMR_MOEBEL_API_KEY` | Reserviert für die spätere Möbel-/Kauf-API, vom Code derzeit nicht gelesen. | optional |

### Woher kommt der KI-Key?

Aus der Umgebung oder der `.env` (`ROOMR_AI_API_KEY`, dazu `ROOMR_AI_BASE_URL`, `ROOMR_AI_VISION_MODEL` und `ROOMR_AI_TEXT_MODEL`). Jeder OpenAI-kompatible Anbieter mit Bild-Eingabe und JSON-Ausgabe passt.

Was welche Funktion braucht: Die Raum-Analyse (Fotos) braucht Key, Basis-URL und Vision-Modell, aber kein Text-Modell. Layout-Vorschlag und Bewertung brauchen Key, Basis-URL und Text-Modell, aber kein Vision-Modell.

Fehlt für die aufgerufene Funktion eine Einstellung, antwortet sie mit `502 ERR_VISION_CONFIG` und nennt alle fehlenden Variablen (nie den Key). Das gilt auch für eine ungültige `ROOMR_AI_BASE_URL`. Der Key gehört nie ins Repo und nie in die App.

## App

```bash
cd mobile
npm ci
npx tsc --noEmit
npm test
```

### App bauen

Das Geräte-Token steht nicht im Quelltext. Es kommt beim Bau aus der Umgebung:

- Lokal (z. B. `npx expo start`): `mobile/.env.example` nach `mobile/.env.local` kopieren und `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` füllen. `.env` und `.env.local` sind ignoriert und werden nicht eingecheckt.
- EAS-Build: `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` als Umgebungsvariable des Builds setzen (in EAS, nicht in `eas.json`).
- Der Wert muss derselbe sein wie `ROOMR_DEVICE_TOKEN` im Backend.
- Ein neuer Wert braucht einen neuen App-Bau, denn Expo setzt ihn beim Bau fest ein.
- Ohne Wert zeigt die App „Diese App wurde ohne Geräte-Token gebaut.“ und sendet keinen Anmeldeversuch.
- Das Token steckt weiterhin im fertigen APK (ohne Anmeldemaske nicht vermeidbar), nur nicht mehr im Repo.
