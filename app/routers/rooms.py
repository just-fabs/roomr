"""Room-Router: Räume anlegen, Fotos hochladen, analysieren, Grundriss, Layout, Bewertung."""
import os
import threading
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session, selectinload

from app import db
from app.core import vision
from app.core.auth import require_auth
from app.core.uploads import MAX_UPLOAD_BYTES, heic_to_jpeg, sniff_image_ext
from app.settings import settings

router = APIRouter(prefix="/api", tags=["room"], dependencies=[Depends(require_auth)])

# Ein Lock pro Raum: serialisiert analyze() gegen update_object() (F2). Ohne das kann
# ein Drag-PATCH (source ai->manual) während einer laufenden Re-Analyse verloren gehen,
# weil analyze() sein Objekt-Snapshot vor dem Flip gelesen hat und es trotzdem löscht.
# ponytail: Dict wird nie geräumt (ein Lock pro je angelegtem Raum) — bei diesem
# Single-User-Datenvolumen vernachlässigbar, TTL/Cleanup nachrüsten falls das mal groß wird.
_room_locks: dict[int, threading.Lock] = {}
_room_locks_mutex = threading.Lock()


def _room_lock(room_id: int) -> threading.Lock:
    with _room_locks_mutex:
        return _room_locks.setdefault(room_id, threading.Lock())


# ── Schemas ────────────────────────────────────────────────────────────
class RoomCreate(BaseModel):
    name: str
    ziel: str = ""


class EichReferenz(BaseModel):
    cm: float
    beschreibung: str


class RoomUpdate(BaseModel):
    name: str | None = None
    ziel: str | None = None
    eich_referenz_cm: float | None = None
    eich_referenz_beschreibung: str | None = None
    raum_breite_cm: float | None = None
    raum_tiefe_cm: float | None = None


class LayoutRequest(BaseModel):
    ziel: str


class ObjectCreate(BaseModel):
    name: str
    kategorie: str = ""
    breite_cm: float = Field(gt=0)
    tiefe_cm: float = Field(gt=0)
    hoehe_cm: float | None = None


class ObjectUpdate(BaseModel):
    x: float | None = None
    y: float | None = None
    rot_deg: float | None = Field(default=None, allow_inf_nan=False)


# ── Validierung der KI-Ausgabe ─────────────────────────────────────────
# Die KI (DeepSeek) darf beliebigen Inhalt liefern. Damit ein kaputtes
# Objekt nicht als roher 500 durchschlägt (KeyError/TypeError in o.get) bzw.
# ein String {"x":"120"} in der Float-Spalte landet, normalisieren wir hier.
class AiObject(BaseModel):
    name: str = "Objekt"
    kategorie: str = ""
    x: float = 0
    y: float = 0
    breite_cm: float = 0
    tiefe_cm: float = 0
    hoehe_cm: float | None = None


class AiLayoutItem(BaseModel):
    name: str = ""
    x: float = 0
    y: float = 0
    breite_cm: float = 0
    tiefe_cm: float = 0
    rot_deg: float = 0


class AiNeuesMoebel(BaseModel):
    name: str = ""
    breite_cm: float = 0
    tiefe_cm: float = 0
    kauf_hinweis: str = ""


class AiEval(BaseModel):
    funktionalitaet: float = 0
    aesthetik: float = 0
    gesamt: float = 0


def _ai_object_list(raw) -> list[dict]:
    """Normalisiert die KI-Objektliste; wirft 502 bei strukturellem Unsinn."""
    try:
        return [AiObject(**o).model_dump() for o in raw]
    except (TypeError, ValueError, ValidationError) as exc:
        raise HTTPException(502, f"KI-Analyse lieferte ungültige Objekte: {exc}")


def _ai_layout_list(raw) -> list[dict]:
    try:
        return [AiLayoutItem(**o).model_dump() for o in raw]
    except (TypeError, ValueError, ValidationError) as exc:
        raise HTTPException(502, f"KI-Vorschlag lieferte ungültiges Layout: {exc}")


def _ai_neue_moebel(raw) -> list[dict]:
    try:
        return [AiNeuesMoebel(**o).model_dump() for o in raw]
    except (TypeError, ValueError, ValidationError) as exc:
        raise HTTPException(502, f"KI verschlug neue Möbel ungültig: {exc}")


def _ai_eval(raw) -> dict:
    try:
        return AiEval(**raw).model_dump()
    except (TypeError, ValueError, ValidationError) as exc:
        raise HTTPException(502, f"KI-Bewertung lieferte ungültige Scores: {exc}")


def _db():
    return Depends(db.get_db)


# ── CRUD Rooms ────────────────────────────────────────────────────────
@router.post("/rooms")
def create_room(body: RoomCreate, dbs: Session = _db()):
    r = db.Room(name=body.name, ziel=body.ziel)
    dbs.add(r)
    dbs.commit()
    dbs.refresh(r)
    return {"id": r.id, "name": r.name, "ziel": r.ziel}


@router.get("/rooms")
def list_rooms(dbs: Session = _db()):
    rooms = dbs.query(db.Room).options(selectinload(db.Room.layouts)).all()
    return [{"id": r.id, "name": r.name, "ziel": r.ziel, "layout_count": len(r.layouts)} for r in rooms]


@router.get("/rooms/{room_id}")
def get_room(room_id: int, dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")
    return {
        "id": r.id, "name": r.name, "ziel": r.ziel,
        "eich_referenz_cm": r.eich_referenz_cm, "eich_referenz_beschreibung": r.eich_referenz_beschreibung,
        "raum_breite_cm": r.raum_breite_cm, "raum_tiefe_cm": r.raum_tiefe_cm,
        "photos": [{"id": p.id, "url": p.url, "richtung": p.richtung} for p in r.photos],
        "objekte": [{
            "id": o.id, "name": o.name, "kategorie": o.kategorie, "x": o.x, "y": o.y,
            "breite_cm": o.breite_cm, "tiefe_cm": o.tiefe_cm, "hoehe_cm": o.hoehe_cm,
            "rot_deg": o.rot_deg, "is_neu_vorschlag": o.is_neu_vorschlag, "kauf_link": o.kauf_link,
        } for o in r.objects],
        "layouts": [{"id": l.id, "name": l.name, "ist_kI": l.ist_kI,
                     "score_gesamt": l.score_gesamt, "score_funktionalitaet": l.score_funktionalitaet,
                     "score_aesthetik": l.score_aesthetik, "kommentar": l.kommentar} for l in r.layouts],
    }


@router.post("/rooms/{room_id}/update")
def update_room(room_id: int, body: RoomUpdate, dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")
    # exclude_unset (statt exclude_none): ein explizit gesen detet null darf ein optionales
    # Feld löschen (z.B. Eich-Referenz leeren per "Eigene Länge"), sonst wird null ignoriert
    # und der Wert kommt beim nächsten load() „zurück".
    fields = body.dict(exclude_unset=True)
    if "raum_breite_cm" in fields or "raum_tiefe_cm" in fields:
        # Nutzer hat Maße explizit gesetzt -> analyze() darf sie nicht mehr überschreiben (F1)
        r.raum_maße_manuell = True
    for k, v in fields.items():
        setattr(r, k, v)
    dbs.commit()
    return {"ok": True}


@router.delete("/rooms/{room_id}")
def delete_room(room_id: int, dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")
    _delete_room_files(r)
    dbs.delete(r)  # cascade entfernt Photos/Objekte/Layouts via DB-Relations
    dbs.commit()
    return {"ok": True, "deleted": room_id}


@router.delete("/rooms")
def delete_all_rooms(dbs: Session = _db()):
    rooms = dbs.query(db.Room).all()
    count = len(rooms)
    for r in rooms:
        _delete_room_files(r)
        dbs.delete(r)
    dbs.commit()
    return {"ok": True, "deleted": count}


def _delete_room_files(r: "db.Room") -> None:
    for p in r.photos:
        try:
            path = os.path.join(settings.upload_dir, os.path.basename(p.url))
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


# ── Manuelle Objekte (damit Nutzer Objekte mit Maßen selbst angeben kann) ─
@router.post("/rooms/{room_id}/objects")
def create_object(room_id: int, body: ObjectCreate, dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")
    x, y = _first_free_position(
        r.objects, body.breite_cm or 100.0, body.tiefe_cm or 100.0,
        r.raum_breite_cm, r.raum_tiefe_cm,
    )
    obj = db.Object(
        room_id=room_id, name=body.name, kategorie=body.kategorie,
        x=x, y=y, breite_cm=body.breite_cm, tiefe_cm=body.tiefe_cm, hoehe_cm=body.hoehe_cm,
    )
    dbs.add(obj)
    dbs.commit()
    dbs.refresh(obj)
    return {"id": obj.id, "name": obj.name, "breite_cm": obj.breite_cm, "tiefe_cm": obj.tiefe_cm,
            "x": obj.x, "y": obj.y}


@router.patch("/rooms/{room_id}/objects/{object_id}")
def update_object(room_id: int, object_id: int, body: ObjectUpdate, dbs: Session = _db()):
    with _room_lock(room_id):  # F2: race mit paralleler analyze() vermeiden
        obj = dbs.query(db.Object).filter(db.Object.id == object_id, db.Object.room_id == room_id).first()
        if not obj:
            raise HTTPException(404, "Objekt nicht gefunden")
        for k, v in body.dict(exclude_none=True).items():
            setattr(obj, k, v)
        if body.x is not None or body.y is not None:
            # Nutzer hat das KI-Objekt per Drag korrigiert -> als manuell überarbeitet
            # markieren, damit die nächste Re-Analyse es nicht mehr löscht. Nur bei
            # Positionsänderung, nicht bei reiner Rotation (kein manueller Aufwand).
            if obj.source == "ai":
                obj.source = "manual"
            room = dbs.query(db.Room).get(room_id)
            obj.x, obj.y = _clamp_to_room(obj.x, obj.y, obj.breite_cm, obj.tiefe_cm, room.raum_breite_cm, room.raum_tiefe_cm, obj.rot_deg)
        dbs.commit()
        dbs.refresh(obj)
        return {"id": obj.id, "x": obj.x, "y": obj.y, "rot_deg": obj.rot_deg}


def _clamp_to_room(x, y, w, h, room_w, room_h, rot_deg: float = 0.0):
    """Hält ein Objekt innerhalb der Raumgrenzen (Defense-in-Depth zum Client-Clamp).

    Ohne bekannte Raummaße nur gegen negative Koordinaten sichern. Bei ~90°/270°
    Rotation ist die Bounding-Box gedreht -> Breite/Tiefe tauschen (sanfter
    Fallback, deckt nur rechtwinklige Drehungen ab).
    """
    if rot_deg and round(rot_deg) % 180 == 90:
        w, h = h, w
    max_x = max(0.0, room_w - w) if room_w else None
    max_y = max(0.0, room_h - h) if room_h else None
    cx = min(max_x, max(0.0, x)) if max_x is not None else max(0.0, x)
    cy = min(max_y, max(0.0, y)) if max_y is not None else max(0.0, y)
    return cx, cy


def _first_free_position(objects, w: float, h: float, room_w, room_h, gap: float = 20.0):
    """Findet die nächste freie Raster-Zelle für ein neues Manual-Objekt.

    Verhindert, dass alle manuellen Objekte links oben (0,0) stapeln.
    Packt achsen-parallel dicht (Schritt = Objektgröße + Lücke), überspringt
    Zellen, die mit bestehenden Objekten überlappen. Fallback: rechts neben
    dem bisherigen Maximal-Ausmaß.
    """
    if not objects:
        return 0.0, 0.0
    # Raumgrenzen: falls nicht durch Analyse bekannt, großzügig herleiten
    if not room_w:
        room_w = max((o.x + o.breite_cm for o in objects), default=400.0) * 1.5 + w
    if not room_h:
        room_h = max((o.y + o.tiefe_cm for o in objects), default=300.0) * 1.5 + h
    step_w = max(w, 1.0) + gap
    step_h = max(h, 1.0) + gap
    grid_y = 0.0
    while grid_y + h <= room_h:
        grid_x = 0.0
        while grid_x + w <= room_w:
            if not _overlaps(objects, grid_x, grid_y, w, h):
                return grid_x, grid_y
            grid_x += step_w
        grid_y += step_h
    # kein Platz im Raster → rechts neben das bisherige Maximum
    max_x = max((o.x + o.breite_cm for o in objects), default=0.0)
    return max_x + gap, 0.0


def _overlaps(objects, nx, ny, w, h, eps: float = 1.0) -> bool:
    for o in objects:
        ob = max(o.breite_cm or 0.0, 1.0)
        ot = max(o.tiefe_cm or 0.0, 1.0)
        if nx < o.x + ob - eps and nx + w - eps > o.x and ny < o.y + ot - eps and ny + h - eps > o.y:
            return True
    return False


@router.delete("/rooms/{room_id}/objects/{object_id}")
def delete_object(room_id: int, object_id: int, dbs: Session = _db()):
    obj = dbs.query(db.Object).filter(db.Object.id == object_id, db.Object.room_id == room_id).first()
    if not obj:
        raise HTTPException(404, "Objekt nicht gefunden")
    dbs.delete(obj)
    dbs.commit()
    return {"ok": True}


# ── Fotos hochladen ───────────────────────────────────────────────────
@router.post("/rooms/{room_id}/photos")
async def upload_photo(room_id: int, richtung: str = "", file: UploadFile = File(...), dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")
    # Größenlimit VOR dem Einlesen erzwingen: starlette legt Content-Length als file.size offen,
    # so wird ein Multi-GB-Body nicht erst komplett in den RAM geladen (DoS-Schutz).
    if file.size is not None and file.size > MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"Datei zu groß (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)")
    # Trotzdem chunked lesen (Decompression-/Body-bombenfreundlich) und weiterhin beim
    # Überschreiten abbrechen — file.size kann fehlen (chunked transfer) oder lügen.
    data = bytearray()
    while len(data) <= MAX_UPLOAD_BYTES:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        data.extend(chunk)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, f"Datei zu groß (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)")
    data = bytes(data)
    # Dateityp an den Bytes erkennen statt der (fälschbaren) Namensendung zu vertrauen (S4)
    ext = sniff_image_ext(data)
    if not ext:
        raise HTTPException(400, "Ungültiges Bildformat — nur JPEG/PNG/WEBP erlaubt")
    if ext in (".heic", ".heif"):
        # Immer als JPEG ablegen: HEIC zeigt das mobile <Image> nicht an und die KI-Analyse liest es nicht.
        try:
            data = heic_to_jpeg(data)
        except ValueError:
            raise HTTPException(400, "HEIC-Bild konnte nicht konvertiert werden — bitte als JPEG/PNG erneut versuchen")
        ext = ".jpg"
    os.makedirs(settings.upload_dir, exist_ok=True)
    fname = f"{room_id}_{uuid.uuid4().hex[:8]}{ext}"
    path = os.path.join(settings.upload_dir, fname)
    with open(path, "wb") as out:
        out.write(data)
    photo = db.Photo(room_id=room_id, url=f"/uploads/{fname}", richtung=richtung)
    dbs.add(photo)
    dbs.commit()
    return {"ok": True, "id": photo.id, "url": photo.url}


# ── Analyse (KI-Pipeline) ─────────────────────────────────────────────
@router.post("/rooms/{room_id}/analyze")
def analyze(room_id: int, dbs: Session = _db()):
    with _room_lock(room_id):  # F2: race mit parallelem Drag-PATCH (source ai->manual) vermeiden
        r = dbs.query(db.Room).get(room_id)
        if not r or not r.photos:
            raise HTTPException(400, "Raum ohne Fotos — erst hochladen")
        hat_manuelle_maße = bool(r.raum_breite_cm and r.raum_tiefe_cm)
        if not r.eich_referenz_cm and not hat_manuelle_maße:
            raise HTTPException(400, "Eich-Referenz fehlt — erst setzen oder Raum-Maße manuell eingeben")
        image_paths = [os.path.join(settings.upload_dir, os.path.basename(p.url)) for p in r.photos]
        result = vision.analyze_room(image_paths, r.eich_referenz_cm or 0, r.eich_referenz_beschreibung)

        # Raummaße nur von der KI übernehmen, wenn der Nutzer sie nicht selbst gesetzt hat (F1) —
        # sonst würde eine Re-Analyse eine bewusste manuelle Korrektur wieder verwerfen.
        if not r.raum_maße_manuell:
            raum = result.get("raum") or {}
            if raum.get("breite_cm"):
                r.raum_breite_cm = raum.get("breite_cm")
            if raum.get("tiefe_cm"):
                r.raum_tiefe_cm = raum.get("tiefe_cm")

        # Objekte speichern — KEINE Duplikate bei wiederholter Analyse.
        # Re-Analyse ersetzt nur die zuvor KI-erkannten Objekte (source='ai'); manuell
        # vom Nutzer angelegte Objekte (source='manual') bleiben erhalten, damit ein
        # Re-Run keine Nutzereingaben mehr verwirft.
        for existing in list(r.objects):
            if existing.source == "ai":
                dbs.delete(existing)

        for o in _ai_object_list(result.get("objekte", [])):
            obj = db.Object(
                room_id=room_id, name=o.get("name", "Objekt"), kategorie=o.get("kategorie", ""),
                x=o.get("x", 0), y=o.get("y", 0), breite_cm=o.get("breite_cm", 0),
                tiefe_cm=o.get("tiefe_cm", 0), hoehe_cm=o.get("hoehe_cm"), source="ai",
            )
            dbs.add(obj)
        dbs.commit()
        # validierte (nicht rohe) KI-Objekte zurückgeben — konsistent mit Persistenz
        return {"ok": True, "raum": {"breite_cm": r.raum_breite_cm, "tiefe_cm": r.raum_tiefe_cm},
                "objekte": _ai_object_list(result.get("objekte", [])), "grundriss": result.get("grundriss", {})}


# ── Layout-Vorschlag + Bewertung ──────────────────────────────────────
@router.post("/rooms/{room_id}/layout/suggest")
def suggest(room_id: int, body: LayoutRequest, dbs: Session = _db()):
    r = dbs.query(db.Room).get(room_id)
    if not r:
        raise HTTPException(404, "Raum nicht gefunden")

    # Raummaße: falls nicht durch Analyse gesetzt, aus Objekten herleiten
    bw = r.raum_breite_cm or _derive_bw(r.objects)
    th = r.raum_tiefe_cm or _derive_th(r.objects)
    if not bw or not th:
        raise HTTPException(400, "Raummaße unbekannt — erst analysieren oder Eich-Referenz+Fotos setzen")

    objekte = [{"name": o.name, "x": o.x, "y": o.y, "breite_cm": o.breite_cm, "tiefe_cm": o.tiefe_cm, "rot_deg": o.rot_deg} for o in r.objects]
    result = vision.suggest_layout(bw, th, objekte, body.ziel or r.ziel)
    layout = _ai_layout_list(result.get("layout", []))
    neue_moebel = _ai_neue_moebel(result.get("neue_moebel", []))
    layout_rec = db.Layout(room_id=room_id, name=f"KI-{len(r.layouts)+1}", ist_kI=True, objects_json=layout,
                           kommentar=result.get("begruendung", ""))
    dbs.add(layout_rec)
    dbs.commit()
    dbs.refresh(layout_rec)
    return {"layout_id": layout_rec.id, "layout": layout, "neue_moebel": neue_moebel,
            "begruendung": result.get("begruendung", "")}


def _derive_bw(objects) -> float | None:
    xs = [o.x + o.breite_cm for o in objects]
    return max(xs, default=0) * 1.3 if xs else None


def _derive_th(objects) -> float | None:
    ys = [o.y + o.tiefe_cm for o in objects]
    return max(ys, default=0) * 1.3 if ys else None


@router.post("/layouts/{layout_id}/evaluate")
def evaluate(layout_id: int, body: LayoutRequest, dbs: Session = _db()):
    l = dbs.query(db.Layout).get(layout_id)
    if not l:
        raise HTTPException(404, "Layout nicht gefunden")
    r = dbs.query(db.Room).get(l.room_id)
    if not r:
        # Orphan-Layout (Raum gelöscht, aber Layout übrig — möglich, da FK-Enforcement früher fehlte)
        raise HTTPException(404, "Raum des Layouts nicht gefunden")
    # Maße wie bei suggest herleiten, wenn nicht durch Analyse gesetzt -> nie "None x None" im Prompt.
    # Falsy-Prüfung (nicht `is None`): _derive_bw/-th können 0.0 liefern (alle Objekte bei 0), dann
    # würde ein "0x0 cm"-Prompt erzeugt und die KI erfindet Scores.
    bw = r.raum_breite_cm or _derive_bw(r.objects)
    th = r.raum_tiefe_cm or _derive_th(r.objects)
    if not bw or not th:
        raise HTTPException(400, "Raummaße unbekannt — erst analysieren oder Objekte mit Maßen anlegen")
    result = vision.evaluate_layout(bw, th, l.objects_json, body.ziel or r.ziel)
    ev = _ai_eval(result)
    l.score_funktionalitaet = ev["funktionalitaet"]
    l.score_aesthetik = ev["aesthetik"]
    l.score_gesamt = ev["gesamt"]
    l.kommentar = result.get("kommentar", l.kommentar)
    dbs.commit()
    return {"layout_id": layout_id, "bewertung": {**ev, "kommentar": l.kommentar, "tipps": result.get("tipps", [])}}
