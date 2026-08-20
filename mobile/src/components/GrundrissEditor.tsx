// Grundriss-Editor: Top-Down-Anzeige + Drag&Drop der Objekte (View/absolute-Positionierung)
/* eslint-disable */
import React, { useEffect, useRef, useState } from 'react';
import { View, Text, StyleSheet, PanResponder, Dimensions, TouchableOpacity } from 'react-native';
import { colors } from '../theme';

export interface GrundrissObject {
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
  /** KI-Vorschlags-Layout (layout[] aus suggestLayout). Stellt 'Vorschlag'-Segmentschalter bereit. */
  vorschlag?: GrundrissObject[];
  onMove?: (id: number | string, x_cm: number, y_cm: number) => void | Promise<void>;
  editable?: boolean;
}

// Horizontal wegfallende Breite: Screen-padding + Container-padding + Wandrand (beidseitig)
const H_PAD = 64;
// Vertikal wegfallende Höhe: Header/Buttons ober- und unterhalb des Grundrisses im Screen
const V_PAD = 260;
const MAX_PX_PER_CM = 3; // oberer Maßstab (kleine Räume nicht übermäßig aufblasen)

function computePxPerCm(breite_cm: number, tiefe_cm: number): number {
  // Fallback, falls Dimensions('window') nicht verfügbar (0/Frustration).
  const window = Dimensions.get('window');
  const viewportB = window?.width || 390;
  const viewportH = window?.height || 700;
  const dynamicW = (viewportB - H_PAD) / breite_cm;
  const dynamicH = (viewportH - V_PAD) / tiefe_cm;
  return Math.min(MAX_PX_PER_CM, Math.max(0.5, Math.min(dynamicW, dynamicH)));
}

export default function GrundrissEditor({ breite_cm, tiefe_cm, objekte, vorschlag, onMove, editable = true }: Props) {
  const [selected, setSelected] = useState<string | number | null>(null);
  const [posOverride, setPosOverride] = useState<Record<string, { x: number; y: number }>>({});
  const [mode, setMode] = useState<'jetzt' | 'vorschlag'>('jetzt');
  // Merkt sich pro Objekt die Startposition zum Zeitpunkt des Drag-Grants (fix Drag-Jump-Bug:
  // ohne das würde ein 2. Drag wieder von der ggf. veralteten Server-Prop `o.x` aus rechnen).
  const originRef = useRef<Record<string, { x: number; y: number }>>({});

  // Modus-Wechsel: alte Drag-Overrides aus dem ANDEREN Modus verwerfen.
  // Nur die synthetischen Vorschlag-Keys löschen (nicht die echten Objekt-Drags),
  // damit eine gezogene Position den Wechsel nach "Vorschlag" überlebt.
  useEffect(() => {
    setPosOverride((p) => {
      const next: Record<string, { x: number; y: number }> = {};
      for (const k of Object.keys(p)) if (!k.startsWith('vorschlag-')) next[k] = p[k];
      return next;
    });
  }, [mode]);

  // Neuer KI-Vorschlag: alte Vorschlag-Positionen verwerfen (schweben sonst über neuen
  // Raummaßen) + automatisch in die Vorschlag-Ansicht wechseln.
  useEffect(() => {
    setPosOverride((p) => {
      const next: Record<string, { x: number; y: number }> = {};
      for (const k of Object.keys(p)) if (!k.startsWith('vorschlag-')) next[k] = p[k];
      return next;
    });
    if (vorschlag && vorschlag.length > 0) setMode('vorschlag');
    else if (mode !== 'jetzt') setMode('jetzt'); // Vorschlag verschwunden -> zurück auf "Jetzt" (keine Sackgasse)
  }, [vorschlag]);

  const pxPerCm = computePxPerCm(breite_cm, tiefe_cm);
  const w = Math.max(180, breite_cm * pxPerCm);
  const h = Math.max(160, tiefe_cm * pxPerCm);

  const showToggle = !!vorschlag && vorschlag.length > 0;
  const aktuell = mode === 'vorschlag' && vorschlag ? vorschlag : objekte;
  const dragEnabled = editable && mode === 'jetzt';

  // Objekt innerhalb der Raum-Wände (inkl. Breite/Höhe) halten
  function clampPx(px: number, py: number, ow: number, oh: number) {
    const maxX = Math.max(3, w - ow - 3);
    const maxY = Math.max(3, h - oh - 3);
    return {
      x: Math.min(maxX, Math.max(3, px)),
      y: Math.min(maxY, Math.max(3, py)),
    };
  }

  function renderObject(o: GrundrissObject) {
    const key = String(o.id);
    const start = { x: o.x * pxPerCm, y: o.y * pxPerCm };
    const base = posOverride[key] ?? start;
    const ow = Math.max(12, o.breite_cm * pxPerCm);
    const oh = Math.max(8, o.tiefe_cm * pxPerCm);
    const isSel = selected === o.id;

    const pan = PanResponder.create({
      onStartShouldSetPanResponder: () => dragEnabled,
      onMoveShouldSetPanResponder: () => dragEnabled,
      onPanResponderGrant: () => {
        setSelected(o.id);
        originRef.current[key] = base; // Drag-Referenzpunkt einmalig einfrieren
      },
      onPanResponderMove: (_evt, g) => {
        const origin = originRef.current[key] ?? base;
        const c = clampPx(origin.x + g.dx, origin.y + g.dy, ow, oh);
        setPosOverride((p) => ({ ...p, [key]: c }));
      },
      onPanResponderRelease: async (_evt, g) => {
        const origin = originRef.current[key] ?? base;
        const c = clampPx(origin.x + g.dx, origin.y + g.dy, ow, oh);
        setPosOverride((p) => ({ ...p, [key]: c }));
        try {
          await onMove?.(o.id, c.x / pxPerCm, c.y / pxPerCm);
        } catch {
          setPosOverride((p) => ({ ...p, [key]: origin })); // Speichern fehlgeschlagen -> zurückschnappen
        }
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
      {showToggle && (
        <View style={styles.segmentRow}>
          <TouchableOpacity
            style={[styles.segment, mode === 'jetzt' && styles.segmentActive]}
            onPress={() => setMode('jetzt')}
          >
            <Text style={[styles.segmentText, mode === 'jetzt' && styles.segmentTextActive]}>Jetzt</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.segment, mode === 'vorschlag' && styles.segmentActive]}
            onPress={() => setMode('vorschlag')}
          >
            <Text style={[styles.segmentText, mode === 'vorschlag' && styles.segmentTextActive]}>✨ Vorschlag</Text>
          </TouchableOpacity>
        </View>
      )}
      <View style={[styles.floor, { width: w, height: h }]}>
        {/* Wandrahmen */}
        <View style={styles.wallTop} />
        <View style={styles.wallBottom} />
        <View style={styles.wallLeft} />
        <View style={styles.wallRight} />
        {/* Raum-Maße */}
        <Text style={[styles.dim, styles.dimW]}>{Math.round(breite_cm)} cm</Text>
        <Text style={[styles.dim, styles.dimH]}>{Math.round(tiefe_cm)} cm</Text>
        {/* Objekte (Jetzt bzw. Vorschlag) */}
        {aktuell.map(renderObject)}
      </View>
      <Text style={styles.scaleLabel}>
        Maßstab 1 cm ≈ {pxPerCm.toFixed(2)} px{dragEnabled ? ' · Objekte ziehen zum Verschieben' : ''}
      </Text>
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
  segmentRow: { flexDirection: 'row', marginBottom: 6, borderRadius: 8, backgroundColor: colors.bgElevated, padding: 2 },
  segment: { flex: 1, paddingVertical: 6, paddingHorizontal: 10, alignItems: 'center', borderRadius: 6 },
  segmentActive: { backgroundColor: colors.accentPrimary },
  segmentText: { color: colors.textSecondary, fontSize: 12, fontWeight: '600' },
  segmentTextActive: { color: '#fff', fontWeight: '700' },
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