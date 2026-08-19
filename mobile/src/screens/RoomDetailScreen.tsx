// RaumDetail: Fotos -> Eich-Referenz -> Objekte -> Analyse -> Grundriss -> Layout/Bewertung
/* eslint-disable */
import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, StyleSheet, TextInput, Image, ActivityIndicator, Modal, Alert } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { getRoom, uploadPhoto, updateRoom, analyzeRoom, suggestLayout, evaluateLayout, addObject, deleteObject, RoomDTO, BRIDGE_BASE } from '../api/client';
import GrundrissEditor from '../components/GrundrissEditor';
import { colors, spacing, type } from '../theme';
import type { RoomDetailNavProps } from '../types';

export default function RoomDetailScreen({ route }: RoomDetailNavProps) {
  const { roomId } = route.params;
  const [room, setRoom] = useState<RoomDTO | null>(null);
  const [eich, setEich] = useState('');
  const [eichBesch, setEichBesch] = useState('');
  const [ziel, setZiel] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [layoutId, setLayoutId] = useState<number | null>(null);
  const [bewertung, setBewertung] = useState<any>(null);
  const [fullPhoto, setFullPhoto] = useState<string | null>(null);

  // Objekt-Eingabe
  const [objName, setObjName] = useState('');
  const [objB, setObjB] = useState('');
  const [objT, setObjT] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await getRoom(roomId);
      setRoom(r);
      setEich(r.eich_referenz_cm ? String(r.eich_referenz_cm) : '');
      setEichBesch(r.eich_referenz_beschreibung || '');
      setZiel(r.ziel || '');
    } catch (e) { setMsg((e as Error).message); }
  }, [roomId]);

  useEffect(() => { load(); }, [load]);

  async function pickPhoto() {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return setMsg('Kamera-Zugriff verweigert');
    const res = await ImagePicker.launchCameraAsync({ quality: 0.7 });
    if (!res.canceled && res.assets[0]) {
      try {
        await uploadPhoto(roomId, res.assets[0].uri);
        await load();
        setMsg('Foto hochgeladen ✓');
      } catch (e) { setMsg((e as Error).message); }
    }
  }

  async function pickFromGallery() {
    const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) return setMsg('Galerie-Zugriff verweigert');
    const res = await ImagePicker.launchImageLibraryAsync({ quality: 0.7, allowsMultipleSelection: true, mediaTypes: ['images'] });
    if (res.canceled || res.assets.length === 0) return;
    let ok = 0;
    for (const asset of res.assets) {
      try {
        await uploadPhoto(roomId, asset.uri);
        ok++;
      } catch (e) { setMsg(`Fehler bei Foto ${ok + 1}/${res.assets.length}: ${(e as Error).message}`); }
    }
    await load();
    if (ok === res.assets.length) setMsg(`${ok} Foto(s) hochgeladen ✓`);
  }

  async function saveEich() {
    try {
      await updateRoom(roomId, { eich_referenz_cm: parseFloat(eich) || null, eich_referenz_beschreibung: eichBesch });
      await updateRoom(roomId, { ziel });
      setMsg('Eich-Referenz + Ziel gespeichert');
    } catch (e) { setMsg((e as Error).message); }
  }

  async function saveObject() {
    const b = parseFloat(objB), t = parseFloat(objT);
    if (!objName.trim() || !b || !t) return setMsg('Objekt-Name, Breite und Tiefe angeben');
    try {
      await addObject(roomId, { name: objName.trim(), breite_cm: b, tiefe_cm: t });
      setObjName(''); setObjB(''); setObjT('');
      await load();
      setMsg('Objekt hinzugefügt ✓');
    } catch (e) { setMsg((e as Error).message); }
  }

  function confirmDelObject(id: number, name: string) {
    Alert.alert('Objekt löschen?', `"${name}" wird entfernt.`, [
      { text: 'Abbrechen', style: 'cancel' },
      { text: 'Löschen', style: 'destructive', onPress: async () => { await deleteObject(roomId, id); await load(); } },
    ]);
  }

  async function doAnalyze() {
    setBusy(true); setMsg('KI digitalisiert…');
    try {
      await analyzeRoom(roomId);
      await load();
      setMsg('Digitalisierung fertig — Top-Down-Grundriss erstellt ✓');
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  }

  async function doSuggest() {
    setBusy(true); setMsg('KI erstellt optimales Layout…');
    try {
      const r = await suggestLayout(roomId, ziel);
      setLayoutId(r.layout_id);
      setMsg('Layout erstellt! Bewerte jetzt');
    } catch (e) { setMsg(`Vorschlag fehlgeschlagen: ${(e as Error).message}`); } finally { setBusy(false); }
  }

  async function doEvaluate() {
    if (!layoutId) return setMsg('Erst KI-Layout erstellen');
    setBusy(true);
    try {
      const r = await evaluateLayout(layoutId, ziel);
      setBewertung(r.bewertung);
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
  }

  if (!room) return <View style={styles.screen}><ActivityIndicator color={colors.accentPrimary} /></View>;

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.header}>{room.name}</Text>
      {msg ? <Text style={styles.msg}>{msg}</Text> : null}

      {/* Fotos: Aufnahme + Previews */}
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
          <TouchableOpacity key={p.id} onPress={() => setFullPhoto(`${BRIDGE_BASE}${p.url}`)}>
            <Image source={{ uri: `${BRIDGE_BASE}${p.url}` }} style={styles.thumb} />
          </TouchableOpacity>
        ))}
      </View>

      {/* Eich-Referenz */}
      <View style={styles.card}>
        <Text style={styles.cardTitle2}>Eich-Referenz</Text>
        <Text style={styles.caption}>Eine bekannte Länge gibt der KI den Maßstab.</Text>
        <TextInput style={styles.input} value={eich} onChangeText={setEich} placeholder="Länge in cm (z.B. 90)" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
        <TextInput style={styles.input} value={eichBesch} onChangeText={setEichBesch} placeholder="worauf? z.B. Türbreite" placeholderTextColor={colors.textMuted} />
        <Text style={[styles.cardTitle2, { marginTop: spacing.md }]}>Raum-Ziel</Text>
        <TextInput style={styles.input} value={ziel} onChangeText={setZiel} placeholder="z.B. max Stauraum / Home-Office" placeholderTextColor={colors.textMuted} />
        <TouchableOpacity style={[styles.btn, styles.btnSecondary]} onPress={saveEich}>
          <Text style={styles.btnText}>💾 Speichern</Text>
        </TouchableOpacity>
      </View>

      {/* Objekte manuell hinzufügen */}
      <View style={styles.card}>
        <Text style={styles.cardTitle2}>Objekte (mit Maßen)</Text>
        <Text style={styles.caption}>Hilf der KI mit exakten Objekt-Maßen (cm).</Text>
        <TextInput style={styles.input} value={objName} onChangeText={setObjName} placeholder="Objekt-Name (z.B. Sofa)" placeholderTextColor={colors.textMuted} />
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

      {/* Analyse */}
      <TouchableOpacity style={styles.btn} onPress={doAnalyze} disabled={busy}>
        <Text style={styles.btnText}>{busy ? '⏳ …' : '🔍 Raum digitalisieren'}</Text>
      </TouchableOpacity>

      {/* Top-Down-Grundriss */}
      {room.raum_breite_cm && room.raum_tiefe_cm && (
        <GrundrissEditor
          breite_cm={room.raum_breite_cm}
          tiefe_cm={room.raum_tiefe_cm}
          objekte={room.objekte}
          onMove={(_id) => {}}
        />
      )}

      {/* KI-Layout */}
      <TouchableOpacity style={[styles.btn, styles.btnPrimary]} onPress={doSuggest} disabled={busy}>
        <Text style={styles.btnText}>{busy ? '⏳ …' : '✨ KI-Optimierung vorschlagen'}</Text>
      </TouchableOpacity>
      {layoutId && (
        <TouchableOpacity style={styles.btn} onPress={doEvaluate} disabled={busy}>
          <Text style={styles.btnText}>⭐ Layout bewerten</Text>
        </TouchableOpacity>
      )}

      {/* Bewertung */}
      {bewertung && (
        <View style={styles.card}>
          <Text style={styles.cardTitle2}>Bewertung</Text>
          <Text style={styles.scoreRow}>🎯 Funktionalität: {bewertung.funktionalitaet}/100</Text>
          <Text style={styles.scoreRow}>🎨 Ästhetik: {bewertung.aesthetik}/100</Text>
          <Text style={[styles.scoreRow, { fontWeight: '700' }]}>Gesamt: {bewertung.gesamt}/100</Text>
          <Text style={styles.caption}>{bewertung.kommentar}</Text>
        </View>
      )}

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
  hint: { color: colors.textMuted, fontSize: type.caption, marginVertical: spacing.sm },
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
  modal: { flex: 1, backgroundColor: 'rgba(0,0,0,0.92)', justifyContent: 'center', alignItems: 'center' },
  fullImg: { width: '100%', height: '80%' },
  modalClose: { color: colors.textPrimary, marginTop: spacing.lg, fontSize: type.body },
});
