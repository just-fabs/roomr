// Raumliste: alle Räume + neuer Raum
/* eslint-disable */
import React, { useCallback, useState } from 'react';
import { View, Text, FlatList, TouchableOpacity, StyleSheet, TextInput, ActivityIndicator, Alert } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useFocusEffect, useNavigation } from '@react-navigation/native';
import { listRooms, createRoom, deleteRoom, deleteAllRooms, configErrorMessage } from '../api/client';
import { colors, spacing, type } from '../theme';
import type { RoomsNavProps } from '../types';

export default function RoomsScreen() {
  const nav = useNavigation<RoomsNavProps['navigation']>();
  const insets = useSafeAreaInsets();
  const [rooms, setRooms] = useState<{ id: number; name: string; layout_count: number }[]>([]);
  const [newName, setNewName] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const r = await listRooms();
      setRooms(r as never as any[]);
    } catch (e) {
      setError(configErrorMessage(e) ?? 'Backend nicht erreichbar. Prüfe Tailscale + Backend.');
    } finally { setLoading(false); }
  }, []);

  useFocusEffect(useCallback(() => { load(); }, [load]));

  async function addRoom() {
    if (!newName.trim()) return;
    setError(null);
    try {
      const r = await createRoom(newName.trim());
      setNewName('');
      await load();
      nav.navigate('RoomDetail', { roomId: (r as { id: number }).id });
    } catch (e) {
      setError(configErrorMessage(e) ?? 'Konnte Raum nicht anlegen. Backend/Tailscale prüfen.');
    }
  }

  function confirmDeleteAll() {
    if (rooms.length === 0) return;
    Alert.alert('Alle Räume löschen?', `${rooms.length} Raum/Räume werden zur Löschung vorgemerkt.`, [
      { text: 'Abbrechen', style: 'cancel' },
      { text: 'Weiter', style: 'destructive', onPress: confirmDeleteAllFinal },
    ]);
  }

  function confirmDeleteAllFinal() {
    Alert.alert(
      'Wirklich ALLE löschen?',
      'Sämtliche Räume inkl. Fotos, Objekte und Layouts werden unwiderruflich entfernt.',
      [
        { text: 'Abbrechen', style: 'cancel' },
        {
          text: 'Alle löschen', style: 'destructive',
          onPress: async () => {
            try {
              const r = await deleteAllRooms();
              setRooms([]);
              setError(`Alle ${r.deleted} Räume gelöscht`);
            } catch (e) {
              setError('Löschen fehlgeschlagen.');
            }
          },
        },
      ],
    );
  }

  function confirmDelete(roomId: number, name: string) {
    Alert.alert(
      'Raum löschen?',
      `"${name}" wird dauerhaft entfernt (inkl. Fotos, Objekte, Layouts).`,
      [
        { text: 'Abbrechen', style: 'cancel' },
        {
          text: 'Löschen', style: 'destructive',
          onPress: async () => {
            try {
              await deleteRoom(roomId);
              setRooms((prev) => prev.filter((r) => r.id !== roomId));
            } catch (e) {
              setError('Löschen fehlgeschlagen.');
            }
          },
        },
      ],
    );
  }

  return (
    <View style={[styles.screen, { paddingBottom: insets.bottom + spacing.lg }]}>
      <FlatList
        data={rooms}
        keyExtractor={(r) => String(r.id)}
        contentContainerStyle={styles.listContent}
        renderItem={({ item }) => (
          <View style={styles.cardRow}>
            <TouchableOpacity style={styles.card} onPress={() => nav.navigate('RoomDetail', { roomId: item.id })}>
              <Text style={styles.cardTitle}>{item.name}</Text>
              <Text style={styles.cardSub}>{item.layout_count} Layout(s)</Text>
            </TouchableOpacity>
            <TouchableOpacity style={styles.delBtn} onPress={() => confirmDelete(item.id, item.name)} testID={`del-${item.id}`}>
              <Text style={styles.delBtnText}>🗑</Text>
            </TouchableOpacity>
          </View>
        )}
        ListEmptyComponent={
          loading ? <ActivityIndicator color={colors.accentPrimary} style={styles.loader} />
          : <Text style={styles.empty}>{error ?? 'Noch keine Räume — erstelle einen.'}</Text>
        }
      />
      <View style={styles.addRow}>
        <TextInput
          style={styles.input} placeholder="Neuer Raum (z.B. Wohnzimmer)"
          placeholderTextColor={colors.textMuted} value={newName} onChangeText={setNewName} maxLength={100}
          onSubmitEditing={addRoom} returnKeyType="done"
        />
        <TouchableOpacity style={styles.addBtn} onPress={addRoom} testID="addRoomBtn">
          <Text style={styles.addBtnText}>+</Text>
        </TouchableOpacity>
      </View>
      {rooms.length > 0 && (
        <TouchableOpacity style={styles.deleteAllBtn} onPress={confirmDeleteAll} testID="deleteAllRoomsBtn">
          <Text style={styles.deleteAllBtnText}>🗑 Alle Räume löschen</Text>
        </TouchableOpacity>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bgBase, paddingHorizontal: spacing.lg, paddingTop: spacing.lg },
  listContent: { paddingBottom: spacing.lg },
  cardRow: { flexDirection: 'row', alignItems: 'center', marginBottom: spacing.md },
  card: { flex: 1, backgroundColor: colors.bgSurface, borderRadius: 12, padding: spacing.lg, borderWidth: 1, borderColor: colors.border },
  cardTitle: { color: colors.textPrimary, fontSize: type.title },
  cardSub: { color: colors.textMuted, fontSize: type.caption, marginTop: 4 },
  delBtn: { marginLeft: spacing.sm, width: 44, height: 44, borderRadius: 8, backgroundColor: `${colors.statusError}22`, alignItems: 'center', justifyContent: 'center' },
  delBtnText: { fontSize: 18 },
  empty: { color: colors.textMuted, textAlign: 'center', marginTop: spacing.xxl },
  loader: { marginTop: spacing.xxl },
  addRow: { flexDirection: 'row', marginTop: spacing.md },
  input: { flex: 1, backgroundColor: colors.bgSurface, borderWidth: 1, borderColor: colors.border, borderRadius: 10, padding: spacing.md, color: colors.textPrimary, marginRight: spacing.md },
  addBtn: { backgroundColor: colors.accentPrimary, width: 48, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  addBtnText: { color: '#fff', fontSize: 26, fontWeight: '700' },
  deleteAllBtn: { marginTop: spacing.md, borderRadius: 10, padding: spacing.md, alignItems: 'center', backgroundColor: `${colors.statusError}22`, borderWidth: 1, borderColor: colors.statusError },
  deleteAllBtnText: { color: colors.statusError, fontWeight: '600', fontSize: type.body },
});
