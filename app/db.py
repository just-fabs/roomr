"""SQLAlchemy-Datenmodell für Roomr (Räume, Fotos, Objekte, Layouts, Szenarien)."""
import datetime as dt

from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, create_engine,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

from app.settings import settings

Base = declarative_base()

_db_path = f"{settings.upload_dir.rstrip('/')}/../roomr.db" if settings.upload_dir else "roomr.db"
# Normiere zu absolutem Pfad unter Repo/data
import os
_abs = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "roomr.db"))
os.makedirs(os.path.dirname(_abs), exist_ok=True)

engine = create_engine(f"sqlite:///{_abs}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# SQLite-Robustheit: FK-Enforcement + WAL + busy_timeout beim Verbinden.
# Ohne foreign_keys=ON werden FK-Verletzungen still geschluckt (Orphan-Rows);
# ohne WAL/busy_timeout kollidieren parallele Schreibe mit "database is locked"
# (FastAPI-Sync-Endpoints laufen im Threadpool gleichzeitig auf dieselbe Datei).
from sqlalchemy import event


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


class Room(Base):
    __tablename__ = "rooms"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    ziel = Column(String, default="")          # z.B. "max Stauraum", "Home-Office"
    eich_referenz_cm = Column(Float, nullable=True)
    eich_referenz_beschreibung = Column(String, default="")
    raum_breite_cm = Column(Float, nullable=True)
    raum_tiefe_cm = Column(Float, nullable=True)
    raum_maße_manuell = Column(Boolean, default=False)  # True sobald Nutzer die Maße selbst gesetzt hat -> analyze überschreibt nicht mehr
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    photos = relationship("Photo", back_populates="room", cascade="all, delete-orphan")
    objects = relationship("Object", back_populates="room", cascade="all, delete-orphan")
    layouts = relationship("Layout", back_populates="room", cascade="all, delete-orphan")


class Photo(Base):
    __tablename__ = "photos"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id"))
    url = Column(String, nullable=False)
    richtung = Column(String, default="")       # z.B. "Wand 1", "Nord"
    uploaded_at = Column(DateTime, default=dt.datetime.utcnow)
    room = relationship("Room", back_populates="photos")


class Object(Base):
    __tablename__ = "objects"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id"))
    name = Column(String, nullable=False)
    kategorie = Column(String, default="")
    x = Column(Float, default=0.0)              # Top-Down-Koordinaten (cm)
    y = Column(Float, default=0.0)
    breite_cm = Column(Float, default=0.0)
    tiefe_cm = Column(Float, default=0.0)
    hoehe_cm = Column(Float, nullable=True)
    rot_deg = Column(Float, default=0.0)
    is_neu_vorschlag = Column(Boolean, default=False)
    kauf_link = Column(String, nullable=True)
    source = Column(String, default="manual")  # 'manual' | 'ai' — steuert, ob Re-Analyse das Objekt ersetzt
    room = relationship("Room", back_populates="objects")


class Layout(Base):
    __tablename__ = "layouts"
    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id"))
    name = Column(String, default="Layout")
    ist_kI = Column(Boolean, default=False)
    objects_json = Column(JSON, default=list)   # Positionen der Objekte
    score_funktionalitaet = Column(Float, nullable=True)
    score_aesthetik = Column(Float, nullable=True)
    score_gesamt = Column(Float, nullable=True)
    kommentar = Column(String, default="")
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    room = relationship("Room", back_populates="layouts")


def init_db():
    Base.metadata.create_all(engine)
    _migrate_object_source()
    _migrate_raum_maße_manuell()


def _migrate_object_source() -> None:
    """Kleine Migration: fügt objects.source hinzu, falls die DB vor diesem Feld angelegt wurde.

    ponytail: Altbestand wird beim Migrieren pauschal auf 'manual' gesetzt — vor der
    Migration bereits vorhandene KI-Objekte werden dadurch beim nächsten Re-Analyse-Lauf
    fälschlich als manuell behandelt (bleiben erhalten statt ersetzt zu werden). Wirkt
    sich nur auf Bestandsdaten vor dieser Änderung aus; neue Objekte sind korrekt markiert.
    """
    with engine.connect() as conn:
        cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(objects)")]
        if "source" not in cols:
            conn.exec_driver_sql("ALTER TABLE objects ADD COLUMN source VARCHAR DEFAULT 'manual'")
            conn.commit()


def _migrate_raum_maße_manuell() -> None:
    """Kleine Migration: fügt rooms.raum_maße_manuell hinzu, falls die DB älter ist.

    ponytail: Altbestand wird auf False gesetzt — vor der Migration bereits manuell
    gesetzte Maße werden dadurch beim nächsten analyze()-Lauf einmalig wieder von der
    KI überschrieben, danach ist der Schutz aktiv. Wirkt sich nur auf Bestandsdaten aus.
    """
    with engine.connect() as conn:
        cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(rooms)")]
        if "raum_maße_manuell" not in cols:
            conn.exec_driver_sql("ALTER TABLE rooms ADD COLUMN raum_maße_manuell BOOLEAN DEFAULT 0")
            conn.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
