// RaumDetail: geführter Assistent (Fotos -> Eich/Maße -> Digitalisieren -> Objekt bearbeiten -> Optimieren -> Bewerten)
/* eslint-disable */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, StyleSheet, TextInput, Image, ActivityIndicator, Modal, Alert } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { getRoom, uploadPhoto, updateRoom, analyzeRoom, suggestLayout, evaluateLayout, addObject, deleteObject, moveObject, patchObject, getAuthToken, RoomDTO, backendBase } from '../api/client';
import GrundrissEditor from '../components/GrundrissEditor';
import { colors, spacing, type } from '../theme';
import type { RoomDetailNavProps } from '../types';
import type { GrundrissObject } from '../components/GrundrissEditor';

// F3 Maßstab-Presets: bekannte Längen füllen Eich-Felder (nur 'Eigene Länge' bleibt Freitext)
const EICH_PRESETS: { label: string; cm: number | null; beschreibung: string }[] = [
  { label: 'Türbreite 80cm', cm: 80, beschreibung: 'Türbreite' },
  { label: 'Steckdose 8,5cm', cm: 8.5, beschreibung: 'Steckdose' },
  { label: 'A4 quer 29,7cm', cm: 29.7, beschreibung: 'A4-Blatt quer' },
  { label: 'Fliese 30cm', cm: 30, beschreibung: 'Fliese' },
  { label: 'Eigene Länge', cm: null, beschreibung: '' },
];

// #1 Wizard-Schritte
const STEP_NAMES = ['Fotos', 'Eich/Maße', 'Digitalisieren', 'Objekt bearbeiten', 'Optimieren', 'Bewerten'];

// Deutsches Numeric-Keypad liefert „," als Dezimaltrenner („8,5"). Ohne Ersatz wird
// parseFloat("8,5") zu 8 — still falsche Maße. Für alle cm-Eingaben zentral behandeln.
function parseCm(s: string): number {
  return parseFloat(String(s).replace(',', '.'));
}

// Server (B-04/B-06/B-07): Maße in cm müssen endlich sein, > 0 und ≤ 10000, sonst 422.
// Zu große/negative Eingaben gar nicht erst senden (bestehende Fehlermeldung zeigen).
export function validCm(n: number): boolean {
  return Number.isFinite(n) && n > 0 && n <= 10000;
}

export default function RoomDetailScreen({ route }: RoomDetailNavProps) {
  const { roomId } = route.params;
  const [room, setRoom] = useState<RoomDTO | null>(null);
  const [eich, setEich] = useState('');
  const [eichBesch, setEichBesch] = useState('');
  const [ziel, setZiel] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [msgError, setMsgError] = useState(false);
  const [layoutId, setLayoutId] = useState<number | null>(null);
  const [vorschlag, setVorschlag] = useState<GrundrissObject[] | null>(null);
  const [begruendung, setBegruendung] = useState('');
  const [neueMoebel, setNeueMoebel] = useState<{ name: string; breite_cm: number; tiefe_cm: number; kauf_hinweis?: string }[]>([]);
  const [bewertung, setBewertung] = useState<any>(null);
  const [fullPhoto, setFullPhoto] = useState<string | null>(null);
  // S1: /uploads verlangt ein JWT — <Image> kann keinen Header setzen, daher Token als Query-Param
  const [imgToken, setImgToken] = useState<string | null>(null);
  const photoUrl = (url: string) => `${backendBase()}${url}${imgToken ? `?token=${imgToken}` : ''}`;

  // #3 Raum-Maße manuell setzen
  const [raumB, setRaumB] = useState('');
  const [raumT, setRaumT] = useState('');
  const [maßeEdit, setMaßeEdit] = useState(false);

  // #1 Wizard-Zustand (aktiver Schritt + manuelle Navigation)
  const [activeStep, setActiveStep] = useState(0);
  const manualNav = useRef(false);

  // Fehler rot (statusError), Erfolg/Info neutral
  function setMessage(text: string | null, isError = false) {
    setMsg(text);
    setMsgError(isError);
  }

  // Objekt-Eingabe
  const [objName, setObjName] = useState('');
  const [objB, setObjB] = useState('');
  const [objT, setObjT] = useState('');

  // #1 Schritt-Ableitung aus Raum-Zustand + Zwischenergebnissen
  const hasPhotos = room ? room.photos.length > 0 : false;
  const hasMaße = room ? !!(room.raum_breite_cm && room.raum_tiefe_cm) : false;
  const analisiert = room ? room.objekte.length > 0 : false;
  const hatVorschlag = layoutId !== null || (vorschlag !== null && vorschlag.length > 0);
  const bewertet = bewertung !== null;

  function deriveStep(): number {
    if (!hasPhotos) return 0;          // Fotos
    if (!hasMaße) return 1;            // Eich/Maße
    if (!analisiert) return 2;         // Digitalisieren
    if (!hatVorschlag) return 3;       // Objekt bearbeiten
    if (!bewertet) return 4;           // Optimieren
    return 5;                          // Bewerten
  }

  // Auto-Sprung anhand des Raum-Zustands, solange der Nutzer nicht manuell navigiert
  useEffect(() => {
    if (!room) return;
    if (!manualNav.current) setActiveStep(deriveStep());
  }, [room, layoutId, vorschlag, bewertung]);

  // manualNav nur bei Raumwechsel/Mount zurücksetzen — ein Refresh (load()) ist
  // kein Grund, den Nutzer aus seinem aktuellen Schritt zu reißen.
  useEffect(() => { manualNav.current = false; }, [roomId]);

  function goTo(i: number) {
    const next = Math.max(0, Math.min(STEP_NAMES.length - 1, i));
    manualNav.current = true;
    setActiveStep(next);
  }

  const load = useCallback(async () => {
    try {
      const r = await getRoom(roomId);
      getAuthToken().then(setImgToken).catch(() => {
        // Token-Holen fehlgeschlagen -> imgToken bleibt null, photoUrl hängt kein ?token=
        // an, alle <Image> bekämen 401 = weiße Kästchen. Klar melden statt stumm scheitern.
        if (r.photos.length > 0) setMessage('Fotos konnten nicht geladen werden — Verbindung prüfen', true);
      }); // Token bei jedem Load frisch holen, sonst 401 nach Ablauf
      setRoom(r);
      setEich(r.eich_referenz_cm ? String(r.eich_referenz_cm) : '');
      setEichBesch(r.eich_referenz_beschreibung || '');
      setZiel(r.ziel || '');
      setRaumB(r.raum_breite_cm ? String(r.raum_breite_cm) : '');
      setRaumT(r.raum_tiefe_cm ? String(r.raum_tiefe_cm) : '');
    } catch (e) { setMessage((e as Error).message, true); }
  }, [roomId]);

  useEffect(() => { load(); }, [load]);

  async function pickPhoto() {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return setMessage('Kamera-Zugriff verweigert', true);
    const res = await ImagePicker.launchCameraAsync({ quality: 0.7 });
    if (!res.canceled && res.assets[0]) {
      try {
        await uploadPhoto(roomId, res.assets[0].uri);
        await load();
        setMessage('Foto hochgeladen ✓');
      } catch (e) { setMessage((e as Error).message, true); }
    }
  }

  async function pickFromGallery() {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return setMessage('Galerie-Zugriff verweigert', true);
    const res = await ImagePicker.launchImageLibraryAsync({ quality: 0.7, allowsMultipleSelection: true, mediaTypes: ['images'] });
    if (res.canceled || res.assets.length === 0) return;
    const total = res.assets.length;
    let uploaded = 0;
    let failed = 0;
    for (let i = 0; i < total; i++) {
      const asset = res.assets[i];
      try {
        await uploadPhoto(roomId, asset.uri);
        uploaded++;
      } catch (e) {
        failed++;
        setMessage(`Fehler bei Foto ${i + 1}/${total}: ${(e as Error).message}`, true);
      }
    }
    await load();
    if (failed > 0) {
      setMessage(`${uploaded}/${total} Foto(s) hochgeladen, ${failed} fehlgeschlagen${uploaded > 0 ? ' ✓' : ''}`, failed === total);
    } else {
      setMessage(`${uploaded} Foto(s) hochgeladen ✓`);
    }
  }

  async function saveEich() {
    const eichCm = parseCm(eich);
    if (eich.trim() && !validCm(eichCm)) return setMessage('Gültige Länge in cm angeben', true);
    try {
      await updateRoom(roomId, { eich_referenz_cm: eich.trim() ? eichCm : null, eich_referenz_beschreibung: eichBesch });
      await updateRoom(roomId, { ziel });
      setMessage('Eich-Referenz + Ziel gespeichert');
    } catch (e) { setMessage((e as Error).message, true); }
  }

  // #3 Raum-Maße manuell speichern (Sackgassen-Ausweg: kein KI-Maßstab nötig)
  async function saveMaße() {
    // B-17: erst runden, dann prüfen — geprüft wird der Wert, der gesendet wird (0,4 -> 0 ist ungültig).
    const b = Math.round(parseCm(raumB));
    const t = Math.round(parseCm(raumT));
    if (!validCm(b) || !validCm(t)) return setMessage('Gültige Breite und Tiefe in cm angeben', true);
    try {
      await updateRoom(roomId, { raum_breite_cm: b, raum_tiefe_cm: t });
      setMaßeEdit(false);
      await load();
      setMessage('Raum-Maße gespeichert ✓');
    } catch (e) { setMessage((e as Error).message, true); }
  }

  async function saveObject() {
    const b = parseCm(objB), t = parseCm(objT);
    if (!objName.trim() || !validCm(b) || !validCm(t)) return setMessage('Objekt-Name, Breite und Tiefe angeben', true);
    try {
      await addObject(roomId, { name: objName.trim(), breite_cm: b, tiefe_cm: t });
      setObjName(''); setObjB(''); setObjT('');
      await load();
      setMessage('Objekt hinzugefügt ✓');
    } catch (e) { setMessage((e as Error).message, true); }
  }

  function confirmDelObject(id: number, name: string) {
    Alert.alert('Objekt löschen?', `"${name}" wird entfernt.`, [
      { text: 'Abbrechen', style: 'cancel' },
      { text: 'Löschen', style: 'destructive', onPress: async () => { await deleteObject(roomId, id); await load(); } },
    ]);
  }

  async function doAnalyze() {
    setBusy(true); setMessage('KI digitalisiert…');
    try {
      await analyzeRoom(roomId);
      // Alter KI-Vorschlag passt nicht mehr zu ggf. neuen Raummaßen -> verwerfen.
      // Auch layoutId + bewertung zurücksetzen, sonst bleibt hatVorschlag/bewertet true:
      // der Wizard überspringt Schritt 3, und „Layout bewerten" würde die ALTE layoutId
      // gegen die neuen Raummaße evaluieren.
      setVorschlag(null); setBegruendung(''); setNeueMoebel([]);
      setLayoutId(null); setBewertung(null);
      await load();
      setMessage('Digitalisierung fertig — Top-Down-Grundriss erstellt ✓');
    } catch (e) { setMessage((e as Error).message, true); } finally { setBusy(false); }
  }

  async function doSuggest() {
    setBusy(true); setMessage('KI erstellt optimales Layout…');
    try {
      const r = await suggestLayout(roomId, ziel);
      setLayoutId(r.layout_id);
      // Neue Bewertung verwerfen: Scores gehörten zum vorherigen Layout.
      setBewertung(null);
      // layout[]-Objekte als Vorschlag für den Vorher/Nachher-Schalter im Editor merken.
      // rot_deg (KI-dreht Objekte) wird mitgegeben, sonst zeigt der Editor eine unrotierte
      // Position trotz bewertetem Layout.
      setVorschlag((r.layout || []).map((o, i) => ({
        id: `vorschlag-${i}`,
        name: o.name,
        x: o.x, y: o.y,
        breite_cm: o.breite_cm, tiefe_cm: o.tiefe_cm,
        rot_deg: o.rot_deg ?? 0,
        is_neu_vorschlag: true,
      })));
      setBegruendung(r.begruendung || '');
      setNeueMoebel(r.neue_moebel || []);
      setMessage('Layout erstellt! Bewerte jetzt');
    } catch (e) { setMessage(`Vorschlag fehlgeschlagen: ${(e as Error).message}`, true); } finally { setBusy(false); }
  }

  async function doEvaluate() {
    if (!layoutId) return setMessage('Erst KI-Layout erstellen', true);
    setBusy(true);
    try {
      const r = await evaluateLayout(layoutId, ziel);
      setBewertung(r.bewertung);
    } catch (e) { setMessage((e as Error).message, true); } finally { setBusy(false); }
  }

  // Drag-Persistenz: nur echte Raum-Objekte (numerische IDs) per PATCH sichern.
  // KI-Vorschläge sind temporär und haben keine Backend-ID -> nicht persistieren.
  // Gibt die vom Backend geclampte Position (cm) zurück — der Editor nutzt sie als
  // Wahrheit fürs Rendering, statt einer Client-Position, die den Serverstand dauerhaft
  // maskiert (geclampte Rand-Position wiche von der Anzeige ab).
  async function onObjectMove(id: number | string, x_cm: number, y_cm: number): Promise<{ x: number; y: number } | void> {
    if (typeof id !== 'number') return;
    try {
      const saved = await moveObject(roomId, id, Math.round(x_cm), Math.round(y_cm)) as { x: number; y: number } | undefined;
      return saved;
    } catch (e) {
      setMessage(`Position konnte nicht gespeichert werden: ${(e as Error).message}`, true);
      throw e; // Editor fängt das ab und schnappt die Position zurück
    }
  }

  // Rotations-Persistenz: gleiche Guard-Logik wie onObjectMove (nur echte Backend-IDs).
  // Gibt die vom Backend geclampte Lage {x, y, rot_deg} zurück (E9), der Editor übernimmt sie.
  // `pos` (cm) nur beim Undo: Winkel und Position gehen gemeinsam zurück.
  async function onObjectRotate(id: number | string, rot_deg: number, pos?: { x: number; y: number }): Promise<{ x: number; y: number; rot_deg: number } | void> {
    if (typeof id !== 'number') return;
    try {
      const patch = pos ? { x: pos.x, y: pos.y, rot_deg } : { rot_deg };
      return await patchObject(roomId, id, patch) as { x: number; y: number; rot_deg: number } | undefined;
    } catch (e) {
      setMessage(`Rotation konnte nicht gespeichert werden: ${(e as Error).message}`, true);
      throw e; // Editor fängt das ab und rollt Rotation und Position zurück
    }
  }

  if (!room) return <View style={styles.screen}><ActivityIndicator color={colors.accentPrimary} /></View>;

  const bewerteButton = (
    <TouchableOpacity style={styles.btn} onPress={doEvaluate} disabled={busy}>
      <Text style={styles.btnText}>⭐ Layout bewerten</Text>
    </TouchableOpacity>
  );

  // #3 Raum-Maße: kompakt gesetzt + Eingabe-Ausweg, wenn KEINE Maße bekannt (oder im Edit-Modus)
  const maßeBlock = (
    <View>
      {hasMaße && (
        <View style={styles.maßeRow}>
          <Text style={styles.maßeText}>📐 Raum-Maße: {Math.round(room.raum_breite_cm!)} × {Math.round(room.raum_tiefe_cm!)} cm</Text>
          <TouchableOpacity onPress={() => setMaßeEdit(!maßeEdit)}>
            <Text style={styles.maßeEdit}>{maßeEdit ? 'Fertig' : '✏️ ändern'}</Text>
          </TouchableOpacity>
        </View>
      )}
      {(!hasMaße || maßeEdit) && (
        <View style={[styles.card, hasMaße && { marginBottom: spacing.xs }]}>
          <Text style={styles.cardTitle2}>Raum-Maße manuell</Text>
          <Text style={styles.caption}>Keine Eich-Referenz? Maße einfach selbst eingeben (cm) — Grundriss + Optimierung funktionieren trotzdem.</Text>
          <View style={styles.row2}>
            <TextInput style={[styles.input, { flex: 1, marginRight: spacing.xs }]} value={raumB} onChangeText={setRaumB} placeholder="Breite cm" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
            <TextInput style={[styles.input, { flex: 1, marginLeft: spacing.xs }]} value={raumT} onChangeText={setRaumT} placeholder="Tiefe cm" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
          </View>
          <TouchableOpacity style={[styles.btn, styles.btnSecondary]} onPress={saveMaße}>
            <Text style={styles.btnText}>💾 Raum-Maße speichern</Text>
          </TouchableOpacity>
        </View>
      )}
    </View>
  );

  // Grundriss + Vorher/Nachher-Toggle: nicht nur beim Bearbeiten (Schritt 3), auch dort
  // sichtbar, wo das Ergebnis entsteht — Optimieren (4) und Bewerten (5). Dort aber nur
  // zum Anzeigen (editable=false, UX2) + größer/prominenter (large, UX1) — das Ergebnis
  // ist der Grundriss, nicht eine Liste.
  function renderGrundriss(editable: boolean, large = false) {
    return hasMaße ? (
      <GrundrissEditor
        breite_cm={room!.raum_breite_cm!}
        tiefe_cm={room!.raum_tiefe_cm!}
        objekte={room!.objekte}
        vorschlag={vorschlag ?? undefined}
        onMove={onObjectMove}
        onRotate={onObjectRotate}
        editable={editable}
        large={large}
      />
    ) : (
      <Text style={styles.hint}>Setze zuerst Raum-Maße (Schritt „Eich/Maße“), damit der Grundriss erscheint.</Text>
    );
  }

  // Schritt-Inhalte
  const schrittInhalt = () => {
    switch (activeStep) {
      case 0: // Fotos
        return (
          <View>
            <Text style={styles.stepTitle}>Fotos</Text>
            <Text style={styles.hint}>Starte mit 1–3 Fotos des Raums aus verschiedenen Blickwinkeln.</Text>
            <TouchableOpacity style={styles.btn} onPress={pickPhoto}>
              <Text style={styles.btnText}>📷 Foto aufnehmen</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.btn} onPress={pickFromGallery}>
              <Text style={styles.btnText}>🖼️ Fotos aus Galerie</Text>
            </TouchableOpacity>
            {room.photos.length > 0 ? (
              <Text style={styles.sectionLabel}>Fotos ({room.photos.length}) — tippen zum Vergrößern</Text>
            ) : (
              <Text style={styles.hint}>Noch keine Fotos. Aufnahme → erscheint hier als Vorschau.</Text>
            )}
            <View style={styles.photoRow}>
              {room.photos.map((p) => (
                <TouchableOpacity key={p.id} onPress={() => setFullPhoto(photoUrl(p.url))}>
                  <Image source={{ uri: photoUrl(p.url) }} style={styles.thumb} />
                </TouchableOpacity>
              ))}
            </View>
          </View>
        );
      case 1: // Eich / Maße
        return (
          <View>
            <Text style={styles.stepTitle}>Eich-Referenz & Raum-Maße</Text>
            <Text style={styles.hint}>Gib der KI den Maßstab — ODER setze die Raum-Maße manuell unten.</Text>
            <View style={styles.card}>
              <Text style={styles.cardTitle2}>Eich-Referenz</Text>
              <Text style={styles.caption}>Eine bekannte Länge gibt der KI den Maßstab.</Text>
              <View style={styles.presetRow}>
                {EICH_PRESETS.map((p) => (
                  <TouchableOpacity
                    key={p.label}
                    style={[styles.presetChip, p.cm !== null && styles.presetChipAccent]}
                    onPress={() => {
                      if (p.cm !== null) { setEich(String(p.cm)); setEichBesch(p.beschreibung); }
                      else { setEich(''); setEichBesch(''); } // "Eigene Länge" -> Freitext erlauben
                    }}
                  >
                    <Text style={[styles.presetText, p.cm !== null && styles.presetTextAccent]}>{p.label}</Text>
                  </TouchableOpacity>
                ))}
              </View>
              <TextInput style={styles.input} value={eich} onChangeText={setEich} placeholder="Länge in cm (z.B. 90)" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
              <TextInput style={styles.input} value={eichBesch} onChangeText={setEichBesch} maxLength={200} placeholder="worauf? z.B. Türbreite" placeholderTextColor={colors.textMuted} />
              <Text style={[styles.cardTitle2, { marginTop: spacing.md }]}>Raum-Ziel</Text>
              <TextInput style={styles.input} value={ziel} onChangeText={setZiel} maxLength={2000} placeholder="z.B. max Stauraum / Home-Office" placeholderTextColor={colors.textMuted} />
              <TouchableOpacity style={[styles.btn, styles.btnSecondary]} onPress={saveEich}>
                <Text style={styles.btnText}>💾 Speichern</Text>
              </TouchableOpacity>
            </View>
            {maßeBlock}
          </View>
        );
      case 2: // Digitalisieren
        return (
          <View>
            <Text style={styles.stepTitle}>Digitalisieren</Text>
            <Text style={styles.hint}>Die KI erkennt aus deinen Fotos einen Top-Down-Grundriss mitsamt Objekten.</Text>
            {!(hasMaße) && (
              <Text style={styles.warnTxt}>⚠️ Noch keine Raum-Maße gesetzt — ohne Maße ist der Grundriss unskaliert. Setze sie in Schritt „Eich/Maße“.</Text>
            )}
            <TouchableOpacity style={styles.btn} onPress={doAnalyze} disabled={busy}>
              <Text style={styles.btnText}>{busy ? '⏳ …' : '🔍 Raum digitalisieren'}</Text>
            </TouchableOpacity>
            {analisiert && <Text style={styles.hint}>✓ Digitalisierung abgeschlossen — {room.objekte.length} Objekt(e) erkannt.</Text>}
          </View>
        );
      case 3: // Objekt bearbeiten
        return (
          <View>
            <Text style={styles.stepTitle}>Objekt bearbeiten</Text>
            <Text style={styles.hint}>Ergänze Objekte manuell, lösche oder verschiebe sie im Grundriss per Drag.</Text>
            <View style={styles.card}>
              <Text style={styles.cardTitle2}>Objekte (mit Maßen)</Text>
              <Text style={styles.caption}>Hilf der KI mit exakten Objekt-Maßen (cm).</Text>
              <TextInput style={styles.input} value={objName} onChangeText={setObjName} maxLength={100} placeholder="Objekt-Name (z.B. Sofa)" placeholderTextColor={colors.textMuted} />
              <View style={styles.row2}>
                <TextInput style={[styles.input, { flex: 1, marginRight: spacing.xs }]} value={objB} onChangeText={setObjB} placeholder="Breite cm" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
                <TextInput style={[styles.input, { flex: 1, marginLeft: spacing.xs }]} value={objT} onChangeText={setObjT} placeholder="Tiefe cm" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
              </View>
              <TouchableOpacity style={[styles.btn, styles.btnPrimary]} onPress={saveObject}>
                <Text style={styles.btnText}>➕ Objekt hinzufügen</Text>
              </TouchableOpacity>
              {room.objekte.length > 0 && (
                <View style={{ marginTop: spacing.md }}>
                  <Text style={styles.caption}>Erfasste Objekte:</Text>
                  {room.objekte.map((o) => (
                    <View key={o.id} style={styles.objRow}>
                      <Text style={styles.objText}>{o.name} — {Math.round(o.breite_cm)}×{Math.round(o.tiefe_cm)} cm</Text>
                      <TouchableOpacity onPress={() => confirmDelObject(o.id, o.name)}>
                        <Text style={styles.objDel}>🗑</Text>
                      </TouchableOpacity>
                    </View>
                  ))}
                </View>
              )}
            </View>
            {renderGrundriss(true)}
          </View>
        );
      case 4: // Optimieren — Ergebnis dramatisieren (UX1): Grundriss groß+prominent zuerst,
        // neue Möbel als Karten statt Text-Bullets, Begründung als eigener Absatz.
        return (
          <View>
            <Text style={styles.stepTitle}>Optimieren</Text>
            <Text style={styles.hint}>Die KI schlägt ein optimales Layout für {room.ziel ? `„${room.ziel}“` : 'dein Ziel'} vor.</Text>
            {!analisiert && !hasMaße && (
              <Text style={styles.warnTxt}>⚠️ Noch keine Maße/Objekte — erst Schritte 1–3 bearbeiten.</Text>
            )}
            <TouchableOpacity style={[styles.btn, styles.btnPrimary]} onPress={doSuggest} disabled={busy}>
              <Text style={styles.btnText}>{busy ? '⏳ …' : '✨ KI-Optimierung vorschlagen'}</Text>
            </TouchableOpacity>
            {renderGrundriss(false, true)}
            {layoutId !== null && (
              <Text style={styles.hint}>✓ Layout erstellt — weiter zu „Bewerten“ für die KI-Einschätzung.</Text>
            )}
            {begruendung ? <Text style={styles.begruendung}>{begruendung}</Text> : null}
            {neueMoebel.length > 0 && (
              <View>
                <Text style={styles.sectionLabel}>🛒 Neue Möbel-Vorschläge</Text>
                <View style={styles.moebelGrid}>
                  {neueMoebel.map((m, i) => (
                    <View key={i} style={styles.moebelCard}>
                      <Text style={styles.moebelName}>{m.name}</Text>
                      <Text style={styles.moebelMaße}>{Math.round(m.breite_cm)}×{Math.round(m.tiefe_cm)} cm</Text>
                      {m.kauf_hinweis ? <Text style={styles.moebelKauf}>🛍 {m.kauf_hinweis}</Text> : null}
                    </View>
                  ))}
                </View>
              </View>
            )}
          </View>
        );
      case 5: // Bewerten — Grundriss auch hier groß+prominent zuerst (UX1), nicht editierbar (UX2)
        return (
          <View>
            <Text style={styles.stepTitle}>Bewerten</Text>
            <Text style={styles.hint}>Lass die KI dein Layout bewerten und Tipps geben.</Text>
            {renderGrundriss(false, true)}
            {layoutId !== null ? (
              <>
                {bewerteButton}
                {bewertung && (
                  <View style={styles.card}>
                    <Text style={styles.cardTitle2}>Bewertung</Text>
                    <Text style={styles.scoreRow}>🎯 Funktionalität: {bewertung.funktionalitaet}/100</Text>
                    <Text style={styles.scoreRow}>🎨 Ästhetik: {bewertung.aesthetik}/100</Text>
                    <Text style={[styles.scoreRow, { fontWeight: '700' }]}>Gesamt: {bewertung.gesamt}/100</Text>
                    <Text style={styles.caption}>{bewertung.kommentar}</Text>
                    {Array.isArray(bewertung.tipps) && bewertung.tipps.length > 0 && (
                      <>
                        <Text style={[styles.caption, { fontWeight: '700', marginTop: spacing.xs }]}>💡 Tipps</Text>
                        {bewertung.tipps.map((t: string, i: number) => (
                          <Text key={i} style={styles.tipp}>• {t}</Text>
                        ))}
                      </>
                    )}
                  </View>
                )}
              </>
            ) : (
              <>
                <TouchableOpacity style={styles.btn} onPress={doEvaluate} disabled={busy}>
                  <Text style={styles.btnText}>{busy ? '⏳ …' : '⭐ Layout bewerten'}</Text>
                </TouchableOpacity>
                <Text style={styles.hint}>Noch kein KI-Layout vorhanden — erst in Schritt „Optimieren“ erzeugen.</Text>
              </>
            )}
          </View>
        );
      default:
        return null;
    }
  };

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.header}>{room.name}</Text>
      {msg ? <Text style={[styles.msg, msgError && styles.msgError]}>{msg}</Text> : null}

      {/* #1 Fortschritt / Chunk-Navigation */}
      <View style={styles.progressRow}>
        {STEP_NAMES.map((s, i) => (
          <TouchableOpacity
            key={s}
            style={[styles.chunk, i === activeStep && styles.chunkActive, i < activeStep && styles.chunkDone]}
            onPress={() => goTo(i)}
          >
            <Text style={[styles.chunkText, i === activeStep && styles.chunkTextActive]}>
              {i < activeStep ? '✓ ' : ''}{s}
            </Text>
          </TouchableOpacity>
        ))}
      </View>

      {/* Nur der aktive Schritt als Hauptinhalt */}
      {schrittInhalt()}

      {/* Zurück / Weiter */}
      <View style={styles.navRow}>
        <TouchableOpacity
          style={[styles.navBtn, activeStep === 0 && styles.navBtnDisabled]}
          onPress={() => goTo(activeStep - 1)}
          disabled={activeStep === 0}
        >
          <Text style={styles.navText}>◀ Zurück</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.navBtn, styles.navBtnPrimary, activeStep === STEP_NAMES.length - 1 && styles.navBtnDisabled]}
          onPress={() => goTo(activeStep + 1)}
          disabled={activeStep === STEP_NAMES.length - 1}
        >
          <Text style={styles.navText}>Weiter ▶</Text>
        </TouchableOpacity>
      </View>

      {/* Fullscreen-Foto-Modal */}
      <Modal visible={fullPhoto !== null} transparent animationType="fade" onRequestClose={() => setFullPhoto(null)}>
        <TouchableOpacity style={styles.modal} onPress={() => setFullPhoto(null)}>
          {fullPhoto ? <Image source={{ uri: fullPhoto }} style={styles.fullImg} resizeMode="contain" /> : null}
          <Text style={styles.modalClose}>✕ schließen</Text>
        </TouchableOpacity>
      </Modal>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgBase },
  content: { padding: spacing.lg, paddingBottom: 60 },
  header: { color: colors.textPrimary, fontSize: type.heading, fontWeight: '700', marginBottom: spacing.md },
  msg: { color: colors.textSecondary, marginBottom: spacing.md, fontSize: type.caption },
  msgError: { color: colors.statusError, fontWeight: '600' },
  hint: { color: colors.textMuted, fontSize: type.caption, marginVertical: spacing.sm },
  warnTxt: { color: colors.statusWarn, fontSize: type.caption, marginVertical: spacing.sm },
  sectionLabel: { color: colors.textSecondary, fontSize: type.caption, marginTop: spacing.md, marginBottom: 4 },
  card: { backgroundColor: colors.bgSurface, borderRadius: 12, padding: spacing.lg, marginVertical: spacing.sm, borderWidth: 1, borderColor: colors.border },
  cardTitle2: { color: colors.textPrimary, fontSize: type.title, fontWeight: '600', marginBottom: 4 },
  caption: { color: colors.textMuted, fontSize: type.caption, marginBottom: spacing.sm },
  input: { backgroundColor: colors.bgElevated, borderWidth: 1, borderColor: colors.border, borderRadius: 8, padding: spacing.md, color: colors.textPrimary, marginBottom: spacing.sm },
  btn: { backgroundColor: colors.bgElevated, borderRadius: 10, padding: spacing.md, alignItems: 'center', marginVertical: spacing.xs, borderWidth: 1, borderColor: colors.border },
  btnPrimary: { backgroundColor: colors.accentPrimary, borderColor: colors.accentPrimary },
  btnSecondary: { backgroundColor: colors.bgElevated },
  btnText: { color: colors.textPrimary, fontWeight: '600', fontSize: type.body },
  photoRow: { flexDirection: 'row', flexWrap: 'wrap', marginVertical: spacing.sm },
  thumb: { width: 84, height: 64, margin: 4, borderRadius: 6 },
  row2: { flexDirection: 'row' },
  objRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 6, borderBottomWidth: 1, borderBottomColor: colors.border },
  objText: { color: colors.textPrimary, fontSize: type.body, flex: 1 },
  objDel: { fontSize: 16, marginLeft: spacing.sm },
  scoreRow: { color: colors.textPrimary, fontSize: type.body, marginVertical: 2 },
  tipp: { color: colors.textSecondary, fontSize: type.caption, marginVertical: 2 },
  begruendung: { color: colors.textSecondary, fontSize: type.body, marginVertical: spacing.sm, lineHeight: 20 },
  moebelGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, marginTop: spacing.xs },
  moebelCard: {
    flexBasis: '47%', flexGrow: 1, backgroundColor: colors.bgSurface, borderRadius: 12,
    padding: spacing.md, borderWidth: 1, borderColor: colors.border,
  },
  moebelName: { color: colors.textPrimary, fontSize: type.body, fontWeight: '700' },
  moebelMaße: { color: colors.textSecondary, fontSize: type.caption, marginTop: 2 },
  moebelKauf: { color: colors.accentPrimary, fontSize: type.caption, marginTop: 4, fontWeight: '600' },
  presetRow: { flexDirection: 'row', flexWrap: 'wrap', marginBottom: spacing.sm, gap: 6 },
  presetChip: {
    backgroundColor: colors.bgElevated, borderWidth: 1, borderColor: colors.border,
    borderRadius: 14, paddingHorizontal: 10, paddingVertical: 5, marginBottom: 4,
  },
  presetChipAccent: { backgroundColor: colors.accentSubtle, borderColor: colors.accentPrimary },
  presetText: { color: colors.textSecondary, fontSize: type.caption },
  presetTextAccent: { color: colors.textPrimary, fontWeight: '600' },
  modal: { flex: 1, backgroundColor: 'rgba(0,0,0,0.92)', justifyContent: 'center', alignItems: 'center' },
  fullImg: { width: '100%', height: '80%' },
  modalClose: { color: colors.textPrimary, marginTop: spacing.lg, fontSize: type.body },
  stepTitle: { color: colors.textPrimary, fontSize: type.heading, fontWeight: '700', marginTop: spacing.sm, marginBottom: 4 },
  progressRow: { flexDirection: 'row', flexWrap: 'wrap', marginVertical: spacing.sm, gap: 6 },
  chunk: { backgroundColor: colors.bgElevated, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 10, paddingVertical: 5 },
  chunkActive: { backgroundColor: colors.accentSubtle, borderColor: colors.accentPrimary },
  chunkDone: { backgroundColor: colors.accentSubtle, borderColor: colors.accentPrimary },
  chunkText: { color: colors.textSecondary, fontSize: type.caption },
  chunkTextActive: { color: colors.textPrimary, fontWeight: '600' },
  navRow: { flexDirection: 'row', marginTop: spacing.lg },
  navBtn: { flex: 1, backgroundColor: colors.bgElevated, borderRadius: 10, padding: spacing.md, alignItems: 'center', marginHorizontal: spacing.xs, borderWidth: 1, borderColor: colors.border },
  navBtnPrimary: { backgroundColor: colors.accentPrimary, borderColor: colors.accentPrimary },
  navBtnDisabled: { opacity: 0.4 },
  navText: { color: colors.textPrimary, fontWeight: '600', fontSize: type.body },
  maßeRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', backgroundColor: colors.bgSurface, borderRadius: 12, padding: spacing.md, marginVertical: spacing.sm, borderWidth: 1, borderColor: colors.border },
  maßeText: { color: colors.textPrimary, fontSize: type.body },
  maßeEdit: { color: colors.accentPrimary, fontSize: type.caption, fontWeight: '600' },
});