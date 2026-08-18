// RaumDetail: Fotos -> Eich-Referenz -> Analyse -> Grundriss -> Layout/Bewertung
/* eslint-disable */
import React, { useCallback, useEffect, useState } from 'react';
import { View, Text, ScrollView, TouchableOpacity, StyleSheet, TextInput, Image, ActivityIndicator } from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import { getRoom, uploadPhoto, updateRoom, analyzeRoom, suggestLayout, evaluateLayout, RoomDTO, BRIDGE_BASE } from '../api/client';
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

  const load = useCallback(async () => {
    const r = await getRoom(roomId);
    setRoom(r);
    setEich(r.eich_referenz_cm ? String(r.eich_referenz_cm) : '');
    setEichBesch(r.eich_referenz_beschreibung || '');
    setZiel(r.ziel || '');
  }, [roomId]);

  useEffect(() => { load(); }, [load]);

  async function pickPhoto() {
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) return setMsg('Kamera-Zugriff verweigert');
    const res = await ImagePicker.launchCameraAsync({ quality: 0.7 });
    if (!res.canceled && res.assets[0]) {
      await uploadPhoto(roomId, res.assets[0].uri);
      await load();
      setMsg('Foto hochgeladen ✓ (ideal: je 1 pro Raumseite)');
    }
  }

  async function saveEich() {
    await updateRoom(roomId, { eich_referenz_cm: parseFloat(eich) || null, eich_referenz_beschreibung: eichBesch });
    await updateRoom(roomId, { ziel });
    setMsg('Eich-Referenz + Ziel gespeichert');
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
    } catch (e) { setMsg((e as Error).message); } finally { setBusy(false); }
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

      {/* Fotos */}
      <TouchableOpacity style={styles.btn} onPress={pickPhoto}>
        <Text style={styles.btnText}>📷 Foto aufnehmen</Text>
      </TouchableOpacity>
      {room.photos.length > 0 && (
        <View style={styles.photoRow}>
          {room.photos.map((p) => <Image key={p.id} source={{ uri: `${BRIDGE_BASE}${p.url}` }} style={styles.thumb} />)}
        </View>
      )}

      {/* Eich-Referenz */}
      <View style={styles.card}>
        <Text style={styles.label}>Eich-Referenz (bekannte Länge in cm)</Text>
        <TextInput style={styles.input} value={eich} onChangeText={setEich} placeholder="z.B. 90" keyboardType="numeric" placeholderTextColor={colors.textMuted} />
        <TextInput style={styles.input} value={eichBesch} onChangeText={setEichBesch} placeholder="worauf? z.B. Türbreite" placeholderTextColor={colors.textMuted} />
        <TextField label="Raum-Ziel (z.B. max Stauraum)" value={ziel} onChange={setZiel} />
        <TouchableOpacity style={[styles.btn, styles.btnSecondary]} onPress={saveEich}>
          <Text style={styles.btnText}>Speichern</Text>
        </TouchableOpacity>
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
          onMove={(_id) => {/* position update optional */}}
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
          <Text style={styles.label}>Bewertung</Text>
          <Text style={styles.scoreRow}>🎯 Funktionalität: {bewertung.funktionalitaet}/100</Text>
          <Text style={styles.scoreRow}>🎨 Ästhetik: {bewertung.aesthetik}/100</Text>
          <Text style={[styles.scoreRow, { fontWeight: '700' }]}>Gesamt: {bewertung.gesamt}/100</Text>
          <Text style={styles.muted}>{bewertung.kommentar}</Text>
        </View>
      )}
    </ScrollView>
  );
}

function TextField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <View>
      <Text style={styles.label}>{label}</Text>
      <TextInput style={styles.input} value={value} onChangeText={onChange} placeholderTextColor={colors.textMuted} />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgBase },
  content: { padding: spacing.lg, paddingBottom: 60 },
  header: { color: colors.textPrimary, fontSize: type.heading, fontWeight: '700', marginBottom: spacing.md },
  msg: { color: colors.textSecondary, marginBottom: spacing.md, fontSize: type.caption },
  card: { backgroundColor: colors.bgSurface, borderRadius: 12, padding: spacing.lg, marginVertical: spacing.sm, borderWidth: 1, borderColor: colors.border },
  label: { color: colors.textSecondary, fontSize: type.caption, marginTop: spacing.sm, marginBottom: 4 },
  input: { backgroundColor: colors.bgElevated, borderWidth: 1, borderColor: colors.border, borderRadius: 8, padding: spacing.md, color: colors.textPrimary, marginBottom: spacing.sm },
  btn: { backgroundColor: colors.bgElevated, borderRadius: 10, padding: spacing.md, alignItems: 'center', marginVertical: spacing.xs, borderWidth: 1, borderColor: colors.border },
  btnPrimary: { backgroundColor: colors.accentPrimary, borderColor: colors.accentPrimary },
  btnSecondary: { backgroundColor: colors.bgElevated },
  btnText: { color: colors.textPrimary, fontWeight: '600', fontSize: type.body },
  photoRow: { flexDirection: 'row', flexWrap: 'wrap', marginVertical: spacing.sm },
  thumb: { width: 80, height: 60, margin: 4, borderRadius: 6 },
  scoreRow: { color: colors.textPrimary, fontSize: type.body, marginVertical: 2 },
  muted: { color: colors.textMuted, fontSize: type.caption, marginTop: spacing.sm },
});
