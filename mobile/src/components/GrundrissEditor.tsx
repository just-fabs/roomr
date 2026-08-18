// Grundriss-Editor: Top-Down-Anzeige + Drag&Drop der Objekte (View/absolute-Positionierung)
/* eslint-disable */
import React, { useState } from 'react';
import { View, Text, StyleSheet, PanResponder } from 'react-native';
import { colors } from '../theme';

interface GrundrissObject {
  id: number | string;
  name: string;
  x: number;    // cm
  y: number;
  breite_cm: number;
  tiefe_cm: number;
  is_neu_vorschlag?: boolean;
}

interface Props {
  breite_cm: number;
  tiefe_cm: number;
  objekte: GrundrissObject[];
  onMove?: (id: number | string, x_cm: number, y_cm: number) => void;
  editable?: boolean;
}

const PX_PER_CM = 3; // Maßstab

export default function GrundrissEditor({ breite_cm, tiefe_cm, objekte, onMove, editable = true }: Props) {
  const [selected, setSelected] = useState<string | number | null>(null);
  const [posOverride, setPosOverride] = useState<Record<string, { x: number; y: number }>>({});

  const w = Math.max(180, breite_cm * PX_PER_CM);
  const h = Math.max(160, tiefe_cm * PX_PER_CM);

  function renderObject(o: GrundrissObject) {
    const key = String(o.id);
    const base = posOverride[key] ?? { x: o.x * PX_PER_CM, y: o.y * PX_PER_CM };
    const ow = Math.max(12, o.breite_cm * PX_PER_CM);
    const oh = Math.max(8, o.tiefe_cm * PX_PER_CM);
    const isSel = selected === o.id;

    const pan = PanResponder.create({
      onStartShouldSetPanResponder: () => editable,
      onMoveShouldSetPanResponder: () => editable,
      onPanResponderGrant: () => setSelected(o.id),
      onPanResponderMove: (_evt, g) => {
        setPosOverride((p) => ({ ...p, [key]: { x: base.x + g.dx, y: base.y + g.dy } }));
      },
      onPanResponderRelease: (_evt, g) => {
        const nx = base.x + g.dx, ny = base.y + g.dy;
        setPosOverride((p) => ({ ...p, [key]: { x: nx, y: ny } }));
        onMove?.(o.id, nx / PX_PER_CM, ny / PX_PER_CM);
      },
    });

    return (
      <View
        key={key}
        {...pan.panHandlers}
        style={[styles.object, {
          left: base.x, top: base.y, width: ow, height: oh,
          backgroundColor: isSel ? colors.objectSel : (o.is_neu_vorschlag ? colors.accentPrimary : colors.object),
          borderColor: isSel ? '#fff' : colors.wallLight,
        }]}
      >
        <Text style={styles.objectLabel} numberOfLines={1}>
          {o.name} {Math.round(o.breite_cm)}×{Math.round(o.tiefe_cm)}
        </Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <View style={[styles.floor, { width: w, height: h }]}>
        {/* Wandrahmen */}
        <View style={styles.wallTop} />
        <View style={styles.wallBottom} />
        <View style={styles.wallLeft} />
        <View style={styles.wallRight} />
        {/* Raum-Maße */}
        <Text style={[styles.dim, styles.dimW]}>{Math.round(breite_cm)} cm</Text>
        <Text style={[styles.dim, styles.dimH]}>{Math.round(tiefe_cm)} cm</Text>
        {/* Objekte */}
        {objekte.map(renderObject)}
      </View>
      <Text style={styles.scaleLabel}>Maßstab 1 cm = {PX_PER_CM} px · Objekte ziehen zum Verschieben</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { alignItems: 'center', padding: 8 },
  floor: { position: 'relative', backgroundColor: colors.floor, marginVertical: 8, borderRadius: 4 },
  wallTop: { position: 'absolute', top: 0, left: 0, right: 0, height: 3, backgroundColor: colors.wall },
  wallBottom: { position: 'absolute', bottom: 0, left: 0, right: 0, height: 3, backgroundColor: colors.wall },
  wallLeft: { position: 'absolute', top: 0, bottom: 0, left: 0, width: 3, backgroundColor: colors.wall },
  wallRight: { position: 'absolute', top: 0, bottom: 0, right: 0, width: 3, backgroundColor: colors.wall },
  object: {
    position: 'absolute', borderRadius: 2, borderWidth: 1,
    justifyContent: 'center', alignItems: 'center', paddingHorizontal: 2,
  },
  objectLabel: { color: '#fff', fontSize: 8, textAlign: 'center' },
  dim: { position: 'absolute', color: colors.textMuted, fontSize: 10 },
  dimW: { top: 4, left: 4 },
  dimH: { bottom: 4, right: 4 },
  scaleLabel: { color: colors.textMuted, fontSize: 11, marginTop: 4 },
});
