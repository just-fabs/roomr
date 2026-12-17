# Roomr
 
Roomr hilft beim Einrichten von Räumen. Aus Fotos eines Raums schätzt eine Cloud-KI Maße und Objekte. In der App passt man das Ergebnis am Grundriss an und lässt sich Layouts vorschlagen und bewerten.
 
Das Backend (FastAPI, SQLite) speichert Räume, Objekte und Layouts und ruft die KI serverseitig auf. Der KI-Key liegt nur im Backend, nie in der App.
 
## Inhalt
 
- [Aufbau](#aufbau)
- [Voraussetzungen](#voraussetzungen)
- [Backend](#backend)
- [Umgebungsvariablen](#umgebungsvariablen)
- [API](#api)
- [App](#app)
- [Betrieb](#betrieb)
 
## Aufbau
 
| Pfad | Inhalt |
|---|---|
| `app/` | Backend (FastAPI): `routers/` (Endpunkte), `core/` (Anmeldung, Uploads, KI-Aufruf), `settings.py` (Konfiguration) |
| `tests/` | Backend-Tests (pytest) |
| `mobile/` | App (Expo / React Native, TypeScript) |
| `systemd/` | Vorlagen für systemd und Caddy. Enthalten alte Pfade, das Backend ist aktuell nicht deployed. |
| `.env.example` | Vorlage für die Backend-Konfiguration |
| `mobile/.env.example` | Vorlage für das Geräte-Token der App |
 
## Voraussetzungen
 
- Python 3.11 oder neuer
- [uv](https://docs.astral.sh/uv/) zum Anlegen der virtuellen Umgebung
- Node.js mit npm für die App
- Für die App: Handy und Backend im selben Tailnet (siehe [Backend-Adresse](#backend-adresse))
 
## Backend
 
Alle Befehle laufen im Repo-Root.
 
### 1. Installieren
 
```bash
uv venv .venv
uv pip install -e '.[dev]'
```
 
### 2. Konfigurieren
 
```bash
cp .env.example .env
```
 
Dann in `.env` mindestens die vier Anmelde-Werte eintragen. `.env` ist ignoriert und wird nicht committet.
 
**JWT-Secret erzeugen** und als `ROOMR_JWT_SECRET` eintragen:
 
```bash
.venv/bin/python -c "import secrets; print(secrets.token_hex(32))"
```
 
**Admin-Passwort hashen.** Der Befehl fragt das Passwort verdeckt ab und gibt beide Zeilen fertig für die `.env` aus:
 
```bash
.venv/bin/python -c "import getpass; from app.core.auth import hash_password; s, h = hash_password(getpass.getpass('Passwort: ')); print('ROOMR_ADMIN_PASSWORD_SALT=' + s); print('ROOMR_ADMIN_PASSWORD_HASH=' + h)"
```
 
Dazu `ROOMR_ADMIN_USER` mit einem Benutzernamen füllen. Wer die App nutzt, setzt zusätzlich `ROOMR_DEVICE_TOKEN` (siehe [App bauen](#app-bauen)), z. B. mit demselben Befehl wie beim JWT-Secret.
 
Die KI-Werte sind für den Start nicht nötig. Ohne sie laufen Anmeldung sowie Räume und Objekte verwalten. Welche KI-Funktion was braucht, steht unter [KI-Dienst](#ki-dienst).
 
### 3. Starten
 
```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8790
```
 
Host und Port kommen nur aus den uvicorn-Optionen, nicht aus der `.env`. Die `.env` wird aus dem aktuellen Arbeitsordner gelesen, deshalb im Repo-Root starten.
 
Prüfen, ob es läuft:
 
```bash
curl http://127.0.0.1:8790/health
```
 
Erwartet: `{"status":"ok", ...}`
 
### Tests
 
```bash
.venv/bin/pytest tests/ -q
```
 
Die Tests brauchen keine Umgebungsvariablen und keine `.env`. Sie nutzen einen Temp-Ordner und Wegwerf-Werte, die KI ist ein Fake.
 
## Umgebungsvariablen
 
Einstellungen kommen aus der Umgebung oder aus der `.env` im Arbeitsordner, alle mit Präfix `ROOMR_`. Ein leerer Wert (z. B. `ROOMR_DATA_DIR=`) gilt als nicht gesetzt, dann greift der Default.
 
### Anmeldung
 
| Variable | Zweck | Pflicht? |
|---|---|---|
| `ROOMR_JWT_SECRET` | Geheimnis zum Signieren der Anmelde-Tokens | ja |
| `ROOMR_ADMIN_USER` | Benutzername des Admin-Logins | ja |
| `ROOMR_ADMIN_PASSWORD_SALT` | Salt des Admin-Passwort-Hashes | ja |
| `ROOMR_ADMIN_PASSWORD_HASH` | Hash des Admin-Passworts (PBKDF2-SHA256) | ja |
| `ROOMR_DEVICE_TOKEN` | Statisches Geräte-Token, mit dem sich die App anmeldet. Gleicher Wert wie `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` beim App-Bau. | nur für die App |
 
### Speicher
 
| Variable | Zweck | Default |
|---|---|---|
| `ROOMR_DATA_DIR` | Datenordner mit `roomr.db` und `uploads/` | `data/` im Repo |
| `ROOMR_UPLOAD_DIR` | Ordner für Foto-Uploads | `<ROOMR_DATA_DIR>/uploads` |
 
### KI-Dienst
 
| Variable | Zweck | Gebraucht von |
|---|---|---|
| `ROOMR_AI_API_KEY` | API-Key des KI-Dienstes | Analyse, Vorschlag, Bewertung |
| `ROOMR_AI_BASE_URL` | Basis-URL eines OpenAI-kompatiblen Endpunkts, ohne `/chat/completions`. Ein abschließender `/` ist egal. | Analyse, Vorschlag, Bewertung |
| `ROOMR_AI_VISION_MODEL` | Modell mit Bild-Eingabe für die Foto-Analyse | nur Analyse |
| `ROOMR_AI_TEXT_MODEL` | Modell für Layout-Vorschläge und Bewertung | nur Vorschlag und Bewertung |
 
Es gibt keine Defaults. Jeder OpenAI-kompatible Anbieter mit Bild-Eingabe und JSON-Ausgabe passt.
 
Fehlt für die aufgerufene Funktion ein Wert oder ist `ROOMR_AI_BASE_URL` keine gültige http(s)-URL, antwortet der Endpunkt mit `502 ERR_VISION_CONFIG` und nennt alle fehlenden Variablen. Den Key selbst nennt er nie.
 
### Deklariert, aber nicht genutzt
 
| Variable | Stand |
|---|---|
| `ROOMR_HOST` | Default `127.0.0.1`, vom Code nicht gelesen. Adresse über `uvicorn --host` setzen. |
| `ROOMR_PORT` | Default `8790`, vom Code nicht gelesen. Port über `uvicorn --port` setzen. |
| `ROOMR_MOEBEL_API_KEY` | Reserviert für eine spätere Möbel-/Kauf-API |
 
## API
 
Alle Endpunkte unter `/api/` außer `/api/auth/token` verlangen `Authorization: Bearer <token>`.
 
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/health`, `/meta` | Status und Version, ohne Anmeldung |
| POST | `/api/auth/token` | Anmelden mit `{"username", "password"}` oder `{"device_token"}`. Liefert ein Token, gültig 1 Stunde. Höchstens 5 Versuche pro Minute und IP. |
| GET, POST, DELETE | `/api/rooms`, `/api/rooms/{id}` | Räume anlegen, lesen, löschen; Änderungen über `POST /api/rooms/{id}/update` |
| POST, PATCH, DELETE | `/api/rooms/{id}/objects[/{object_id}]` | Objekte im Raum verwalten |
| POST | `/api/rooms/{id}/photos` | Foto hochladen |
| POST | `/api/rooms/{id}/analyze` | Fotos per KI analysieren |
| POST | `/api/rooms/{id}/layout/suggest` | Layout vorschlagen lassen |
| POST | `/api/layouts/{layout_id}/evaluate` | Layout bewerten lassen |
| GET | `/uploads/<datei>` | Hochgeladene Bilder. Token per Header oder als `?token=…`, weil das Bild-Element der App keine Header mitschickt. |
 
Die vollständige Beschreibung liefert FastAPI unter `/docs`, solange das Backend läuft.
 
### Fehlerantworten
 
Fehler kommen als `{"error": {"code", "message", "details"}}`. Ausnahme: Validierungsfehler (`422`) im FastAPI-Standardformat `{"detail": [...]}`.
 
| Code | Status | Bedeutung |
|---|---|---|
| `ERR_REQUEST` | 4xx | Ungültige Anfrage, nicht angemeldet, nicht gefunden |
| `ERR_AUTH_CONFIG` | 500 | Anmelde-Konfiguration fehlt (z. B. `ROOMR_JWT_SECRET`), die Meldung nennt die Variablen |
| `ERR_VISION_CONFIG` | 502 | KI-Konfiguration fehlt oder ist ungültig |
| `ERR_VISION_UPSTREAM` | 502 | KI-Dienst nicht erreichbar oder Fehler vom Anbieter |
| `ERR_VISION_RESPONSE` | 502 | KI-Antwort war kein gültiges JSON-Objekt |
| `ERR_INTERNAL` | 500 | Sonstiger Fehler, ohne Details |
 
## App
 
### Prüfen und testen
 
```bash
cd mobile
npm ci
npx tsc --noEmit
npm test
```
 
### Backend-Adresse
 
Die Adresse des Backends steht nicht im Quelltext. Expo setzt sie beim Bau aus der Umgebungsvariable `EXPO_PUBLIC_ROOMR_BACKEND_URL` ein (Funktion `backendBase` in `mobile/src/api/client.ts`). Der Wert muss mit `http://` oder `https://` beginnen, ein Schrägstrich am Ende wird abgeschnitten, zum Beispiel `http://backend.example:8791`.

- **Lokal** (z. B. `npx expo start`): `mobile/.env.example` nach `mobile/.env.local` kopieren und den Wert eintragen.
- **EAS-Build**: als Umgebungsvariable des Builds in EAS setzen, nicht in `eas.json`.
- Eine neue Adresse braucht einen neuen App-Bau. Bei einem lokalen Start oder Bau übernimmt Expo eine geänderte `EXPO_PUBLIC_…`-Variable nur mit `--clear` (leert den Metro-Zwischenspeicher), z. B. `npx expo start --clear`.
- Ohne Wert oder mit einem Wert ohne `http://`/`https://` zeigt die App „Diese App wurde ohne Backend-Adresse gebaut.“ und sendet keine Anfrage.

Liegt das Backend hinter Tailscale, muss das Handy im Tailnet sein.

Port `8791` ist der Caddy-Proxy aus `systemd/roomr-caddy.conf`. Er lässt nur Tailnet-Adressen durch und leitet an das Backend auf `127.0.0.1:8790` weiter.
 
### App bauen
 
Die App meldet sich mit einem Geräte-Token an, nicht mit dem Admin-Passwort. Das Token steht nicht im Quelltext, Expo setzt es beim Bau aus der Umgebung ein.
 
1. Im Backend `ROOMR_DEVICE_TOKEN` setzen und das Backend neu starten.
2. Denselben Wert als `EXPO_PUBLIC_ROOMR_DEVICE_TOKEN` und die Backend-Adresse als `EXPO_PUBLIC_ROOMR_BACKEND_URL` (siehe „Backend-Adresse“) für den Bau bereitstellen:
   - **Lokal** (z. B. `npx expo start`): `mobile/.env.example` nach `mobile/.env.local` kopieren und den Wert eintragen. `.env` und `.env.local` sind ignoriert.
   - **EAS-Build**: als Umgebungsvariable des Builds in EAS setzen, nicht in `eas.json`. Profile: `preview` baut eine APK zur internen Verteilung, `production` ein App Bundle.
3. App bauen.
 
Zu beachten:
 
- Ein neuer Token-Wert braucht einen neuen App-Bau. Lokal gilt dasselbe wie bei der Adresse: nach einer Änderung mit `--clear` starten oder bauen, sonst bleibt der alte Wert aus dem Metro-Zwischenspeicher im Bündel.
- Ohne Wert zeigt die App „Diese App wurde ohne Geräte-Token gebaut.“ und versucht keine Anmeldung.
- Das Token steckt im fertigen APK. Ohne Anmeldemaske ist das nicht vermeidbar. Bei einem Leak ist nur das Gerät betroffen, nicht der Admin-Zugang: `ROOMR_DEVICE_TOKEN` im Backend ändern und die App neu bauen.
 
## Betrieb
 
Das Backend ist aktuell nicht deployed. `systemd/` enthält Vorlagen aus einem früheren Setup:
 
- `roomr.service`: systemd-User-Unit, startet uvicorn auf `127.0.0.1:8790`
- `roomr-caddy.conf`: Caddy-Site auf Port `8791`, nur aus dem Tailnet (`100.64.0.0/10`) erreichbar
 
Beide enthalten feste Pfade unter `/home/fabs/roomr`. Vor einer Nutzung Pfade anpassen.
 
