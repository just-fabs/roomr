// API-Client für Roomr-Backend
/* eslint-disable */
// SICHERER Zugriff über Tailscale-IP (Zero-Trust). Handy muss im Tailnet sein.
export const BRIDGE_BASE = 'http://100.126.26.21:8791';

export async function api<T = unknown>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = { ...((options.headers as Record<string, string>) || {}) };
  const res = await fetch(`${BRIDGE_BASE}${path}`, { ...options, headers });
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
// Position eines Objekts verschieben (Drag im Grundriss-Editor)
export const moveObject = (roomId: number, objectId: number, x: number, y: number) =>
  api(`/api/rooms/${roomId}/objects/${objectId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ x, y }) });

// Photos
export const uploadPhoto = (roomId: number, uri: string, richtung = '') => {
  const form = new FormData();
  form.append('file', { uri, name: `photo_${Date.now()}.jpg`, type: 'image/jpeg' } as unknown as Blob);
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
