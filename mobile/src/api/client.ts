// API-Client für Roomr-Backend
/* eslint-disable */
import AsyncStorage from '@react-native-async-storage/async-storage';

// Backend-Adresse: steht nicht im Quelltext, Expo setzt EXPO_PUBLIC_ROOMR_BACKEND_URL beim Bau
// fest ein (lokal mobile/.env.local, bei EAS als Umgebungsvariable des Builds). Siehe README,
// Abschnitt „Backend-Adresse“. Zugriff zur Laufzeit der Funktion und mit fester Schreibweise:
// Expo ersetzt nur genau `process.env.EXPO_PUBLIC_…` beim Bau.
export const NO_BACKEND_MESSAGE = 'Diese App wurde ohne Backend-Adresse gebaut.';
const backendUrl = () => process.env.EXPO_PUBLIC_ROOMR_BACKEND_URL ?? '';

// Gibt die Adresse ohne abschließenden Schrägstrich zurück; wirft NO_BACKEND_MESSAGE bei
// leerem Wert oder einem Wert ohne http(s)://-Adresse. Vor jedem Netzwerkaufruf prüfen.
export function backendBase(): string {
  const value = backendUrl().trim().replace(/\/+$/, '');
  if (!/^https?:\/\/[^\s/]/i.test(value)) throw new Error(NO_BACKEND_MESSAGE);
  return value;
}

// Einzelnutzer-Login: Roomr läuft nur für ein Gerät im Tailnet. Statt des Admin-Passworts
// (S2 — stand vorher im Klartext im Repo/App-Bundle) verwendet die App ein separates,
// serverseitig rotierbares Geräte-Token; das Admin-Passwort existiert nur noch in der
// Backend-.env. Das Token steht trotzdem im fertigen APK (unvermeidbar ohne eigene Login-UI),
// kompromittiert bei einem Leak aber nur das Gerät, nicht den Admin-Zugang. Im Repo steht es
// nicht: Expo setzt EXPO_PUBLIC_ROOMR_DEVICE_TOKEN beim Bau fest ein (lokal mobile/.env.local,
// bei EAS als Umgebungsvariable des Builds). Siehe README, Abschnitt „App bauen“.
export const NO_TOKEN_MESSAGE = 'Diese App wurde ohne Geräte-Token gebaut.';
// Zugriff zur Laufzeit der Funktion und mit fester Schreibweise: Expo ersetzt nur genau
// `process.env.EXPO_PUBLIC_…` beim Bau.
const deviceToken = () => process.env.EXPO_PUBLIC_ROOMR_DEVICE_TOKEN ?? '';
const TOKEN_KEY = 'roomr_token';

// Liefert die eigene Meldung des Clients, wenn der Fehler von fehlender Backend-Adresse oder
// fehlendem Geräte-Token kommt (beides passiert vor jedem Netzwerkaufruf). Sonst null: dann
// war es ein echter Netz- oder Serverfehler. Textvergleich statt instanceof, weil Error-
// Unterklassen unter Babel/Hermes nicht verlässlich erkannt werden.
export function configErrorMessage(e: unknown): string | null {
  const m = e instanceof Error ? e.message : '';
  return m === NO_BACKEND_MESSAGE || m === NO_TOKEN_MESSAGE ? m : null;
}

let tokenPromise: Promise<string> | null = null;

async function login(): Promise<string> {
  const base = backendBase();
  const deviceTokenValue = deviceToken().trim();
  // Kein Anmeldeversuch mit leerem Token. Wirft vor dem Netzwerkaufruf; in getToken setzt der
  // catch tokenPromise zurück, es entsteht also kein vergiftetes Promise.
  if (!deviceTokenValue) throw new Error(NO_TOKEN_MESSAGE);
  const res = await fetch(`${base}/api/auth/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ device_token: deviceTokenValue }),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(body?.error?.message ?? 'Login fehlgeschlagen');
  const token = body.access_token as string;
  await AsyncStorage.setItem(TOKEN_KEY, token);
  return token;
}

async function getToken(): Promise<string> {
  if (!tokenPromise) {
    tokenPromise = AsyncStorage.getItem(TOKEN_KEY)
      .then((t) => t ?? login())
      // Vergiftetes Promise verhindern: schlägt login() fehl (Backend startet gerade,
      // Tailnet kurz weg), darf dieser Fehler nicht dauerhaft im Modul-Scope bleiben,
      // sonst scheitert JEDE spätere Aktion bis zum App-Neustart. -> auf null zurücksetzen.
      .catch((e) => { tokenPromise = null; throw e; });
  }
  return tokenPromise;
}

// Für <Image uri>: RN kann keinen Authorization-Header mitschicken -> Token als Query-Param
// (Backend akzeptiert /uploads/... auch so, siehe app/main.py _bearer_token). Refresh im
// Aufrufer nötig, falls das 1h-Token in der Zwischenzeit abläuft (Bilder neu laden).
export const getAuthToken = getToken;

export async function api<T = unknown>(path: string, options: RequestInit = {}): Promise<T> {
  const base = backendBase();
  const headers = { ...((options.headers as Record<string, string>) || {}) };
  headers.Authorization = `Bearer ${await getToken()}`;
  let res = await fetch(`${base}${path}`, { ...options, headers });
  if (res.status === 401) {
    // Token abgelaufen (1h Gültigkeit) -> neu einloggen, einmal wiederholen
    const fresh = await login();
    tokenPromise = Promise.resolve(fresh);
    headers.Authorization = `Bearer ${fresh}`;
    res = await fetch(`${base}${path}`, { ...options, headers });
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    throw new Error(body?.error?.message ?? `Fehler ${res.status}`);
  }
  return body as T;
}

export interface ObjectDTO {
  id: number; name: string; kategorie: string; x: number; y: number;
  breite_cm: number; tiefe_cm: number; hoehe_cm: number | null;
  rot_deg?: number; is_neu_vorschlag?: boolean; kauf_link?: string | null;
}

export interface RoomDTO {
  id: number; name: string; ziel: string;
  eich_referenz_cm: number | null; eich_referenz_beschreibung: string;
  raum_breite_cm: number | null; raum_tiefe_cm: number | null;
  photos: { id: number; url: string; richtung: string }[];
  objekte: ObjectDTO[];
  layouts: { id: number; name: string; ist_kI: boolean; score_gesamt: number | null }[];
}

// Rooms
export const listRooms = () => api<{ id: number; name: string }[]>('/api/rooms');
export const createRoom = (name: string, ziel = '') =>
  api('/api/rooms', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, ziel }) });
export const getRoom = (id: number) => api<RoomDTO>(`/api/rooms/${id}`);
export const updateRoom = (id: number, patch: Record<string, unknown>) =>
  api(`/api/rooms/${id}/update`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) });
export const deleteRoom = (id: number) =>
  api(`/api/rooms/${id}`, { method: 'DELETE' });
export const deleteAllRooms = () =>
  api<{ ok: boolean; deleted: number }>('/api/rooms', { method: 'DELETE' });

// Manuelle Objekte (Nutzer gibt Name + Maße an)
export const addObject = (roomId: number, obj: { name: string; kategorie?: string; breite_cm: number; tiefe_cm: number; hoehe_cm?: number }) =>
  api(`/api/rooms/${roomId}/objects`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(obj) });
export const deleteObject = (roomId: number, objectId: number) =>
  api(`/api/rooms/${roomId}/objects/${objectId}`, { method: 'DELETE' });
// Objekt-Feld einzeln/PATCH-en (Position x/y und/oder Rotation rot_deg). Backend-Schema: ObjectUpdate{x,y,rot_deg}.
export const patchObject = (roomId: number, objectId: number, patch: { x?: number; y?: number; rot_deg?: number }) =>
  api(`/api/rooms/${roomId}/objects/${objectId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) });
// Position eines Objekts verschieben (Drag im Grundriss-Editor) — Komfort-Helper um patchObject.
export const moveObject = (roomId: number, objectId: number, x: number, y: number) =>
  patchObject(roomId, objectId, { x, y });

// Photos
// Robust: wandelt die Asset-URI in einen Blob um, bevor er in das FormData geht.
// Grund: expo-image-picker liefert bei Android Galerie-Mehrfachauswahl oft `content://`-URIs,
// die `fetch`/FormData nicht direkt hochladen kann („0/6 hochgeladen, 6 fehlgeschlagen" —
// der Request erreicht den Server nie). fetch(uri) -> Blob umgeht das.
export const uploadPhoto = async (roomId: number, uri: string, richtung = '') => {
  const blob = await (await fetch(uri)).blob();
  const form = new FormData();
  form.append('file', blob as unknown as Blob, `photo_${Date.now()}.jpg`);
  return api(`/api/rooms/${roomId}/photos?richtung=${encodeURIComponent(richtung)}`, { method: 'POST', body: form });
};

// Analyse + Layout
export const analyzeRoom = (roomId: number) => api(`/api/rooms/${roomId}/analyze`, { method: 'POST' });
export const suggestLayout = (roomId: number, ziel: string) =>
  api<{ layout_id: number; layout: { name: string; x: number; y: number; breite_cm: number; tiefe_cm: number; rot_deg: number }[]; neue_moebel: { name: string; breite_cm: number; tiefe_cm: number; kauf_hinweis: string }[]; begruendung: string }>(
    `/api/rooms/${roomId}/layout/suggest`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ziel }) });
export const evaluateLayout = (layoutId: number, ziel: string) =>
  api<{ layout_id: number; bewertung: { funktionalitaet: number; aesthetik: number; gesamt: number; kommentar: string; tipps: string[] } }>(
    `/api/layouts/${layoutId}/evaluate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ziel }) });
