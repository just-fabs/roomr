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
_abs = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "roomr.db"))
os.makedirs(os.path.dirname(_abs), exist_ok=True)

engine = create_engine(f"sqlite:///{_abs}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Room(Base):
    __tablename__ = "rooms"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    ziel = Column(String, default="")          # z.B. "max Stauraum", "Home-Office"
    eich_referenz_cm = Column(Float, nullable=True)
    eich_referenz_beschreibung = Column(String, default="")
    raum_breite_cm = Column(Float, nullable=True)
    raum_tiefe_cm = Column(Float, nullable=True)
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


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
