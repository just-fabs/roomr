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
  rot_deg?: number; // Rotation in Grad (Backend-ObjectUpdate rotiert via PATCH)
  is_neu_vorschlag?: boolean;
}

interface Props {
  breite_cm: number;
  tiefe_cm: number;
  objekte: GrundrissObject[];
  /** KI-Vorschlags-Layout (layout[] aus suggestLayout). Stellt 'Vorschlag'-Segmentschalter bereit. */
  vorschlag?: GrundrissObject[];
  /** Rückgabe (optional): die vom Backend geclampte Position in cm — als Wahrheit fürs Rendering. */
  onMove?: (id: number | string, x_cm: number, y_cm: number) => void | Promise<{ x: number; y: number } | void>;
  /** Rotation persistiert (per patchObject/rot_deg). Nur echte Backend-IDs. */
  /** Optional geht die Zielposition (cm) mit (Undo). Rückgabe: vom Server geclampte x, y, rot_deg. */
  onRotate?: (id: number | string, rot_deg: number, pos?: { x: number; y: number }) => void | Promise<{ x: number; y: number; rot_deg: number } | void>;
  editable?: boolean;
  /** Ergebnis-Ansicht (Schritt 4/5, UX1): Grundriss leinwandfüllender statt Bearbeitungsgröße. */
  large?: boolean;
}

// Letzte Nutzer-Aktion für Undo: vor/nach-Zustand einer Verschiebung ODER Rotation.
// Je nach kind sind nur die passenden Felder gefüllt.
interface LastAction {
  kind: 'move' | 'rotate';
  id: number | string;
  key: string;
  beforeCm?: { x: number; y: number };
  beforePx?: { x: number; y: number };
  afterPx?: { x: number; y: number };
  beforeRot?: number;
  afterRot?: number;
}

// Horizontal wegfallende Breite: Screen-padding + Container-padding + Wandrand (beidseitig)
const H_PAD = 64;
// Vertikal wegfallende Höhe: Header/Buttons ober- und unterhalb des Grundrisses im Screen
const V_PAD = 260;
const MAX_PX_PER_CM = 3; // oberer Maßstab (kleine Räume nicht übermäßig aufblasen)

function computePxPerCm(breite_cm: number, tiefe_cm: number, large = false): number {
  // Fallback, falls Dimensions('window') nicht verfügbar (0/null).
  const window = Dimensions.get('window');
  const viewportB = window?.width || 390;
  const viewportH = window?.height || 700;
  // Ergebnis-Ansicht (large): weniger Rand abziehen + höherer Maßstabs-Deckel -> größerer
  // Grundriss, aber weiterhin durch den Viewport begrenzt (kein horizontales Überlaufen).
  const hPad = large ? 32 : H_PAD;
  const vPad = large ? 160 : V_PAD;
  const cap = large ? MAX_PX_PER_CM * 1.4 : MAX_PX_PER_CM;
  const dynamicW = (viewportB - hPad) / breite_cm;
  const dynamicH = (viewportH - vPad) / tiefe_cm;
  return Math.min(cap, Math.max(0.5, Math.min(dynamicW, dynamicH)));
}

const ROT_STEP = 15; // Rotation-Schrittweite der Panel-Buttons

/**
 * E8: hält ein um seinen Mittelpunkt gedrehtes Objekt im Raum (identisch zum Server,
 * `_clamp_to_room`). px/py = linke obere Ecke des UNGEDREHTEN Rechtecks (darf negativ
 * werden), ow/oh = Breite/Tiefe, rot = Grad. Alle Werte in px (Rand `margin` bleibt).
 * Passt das Hüllrechteck nicht in den Raum, gilt die untere Grenze.
 */
export function clampRotatedPx(
  px: number, py: number, ow: number, oh: number, rot: number,
  roomW: number, roomH: number, margin = 3,
) {
  const t = ((rot || 0) * Math.PI) / 180;
  const c = Math.abs(Math.cos(t));
  const s = Math.abs(Math.sin(t));
  const offX = (ow * c + oh * s - ow) / 2;
  const offY = (ow * s + oh * c - oh) / 2;
  const minX = margin + offX;
  const minY = margin + offY;
  const maxX = Math.max(minX, roomW - ow - margin - offX);
  const maxY = Math.max(minY, roomH - oh - margin - offY);
  return {
    x: Math.min(maxX, Math.max(minX, px)),
    y: Math.min(maxY, Math.max(minY, py)),
  };
}

export default function GrundrissEditor({ breite_cm, tiefe_cm, objekte, vorschlag, onMove, onRotate, editable = true, large = false }: Props) {
  const [selected, setSelected] = useState<string | number | null>(null);
  const [posOverride, setPosOverride] = useState<Record<string, { x: number; y: number }>>({});
  const [rotOverride, setRotOverride] = useState<Record<string, number>>({});
  const [mode, setMode] = useState<'jetzt' | 'vorschlag'>('jetzt');
  const [lastAction, setLastAction] = useState<LastAction | null>(null);
  // Merkt sich pro Objekt die Startposition zum Zeitpunkt des Drag-Grants (fix Drag-Jump-Bug:
  // ohne das würde ein 2. Drag wieder von der ggf. veralteten Server-Prop `o.x` aus rechnen).
  const originRef = useRef<Record<string, { x: number; y: number }>>({});
  // Position direkt vor dem Drag (für Undo der letzten Verschiebung).
  const beforeRef = useRef<Record<string, { x: number; y: number }>>({});

  // Modus-Wechsel: override aus dem ANDEREN Modus verwerfen. Nur die synthetischen
  // Vorschlag-Keys löschen (nicht die echten Objekt-Drags), damit eine gezogene Position
  // den Wechsel nach "Vorschlag" überlebt.
  useEffect(() => {
    setPosOverride((p) => {
      const next: Record<string, { x: number; y: number }> = {};
      for (const k of Object.keys(p)) if (!k.startsWith('vorschlag-')) next[k] = p[k];
      return next;
    });
    setRotOverride((r) => {
      const next: Record<string, number> = {};
      for (const k of Object.keys(r)) if (!k.startsWith('vorschlag-')) next[k] = r[k];
      return next;
    });
    setSelected(null);
  }, [mode]);

  // lastAction-Objekt (referenzierte ID) gelöscht? -> Undo-Aktion verwerfen, sonst
  // bliebe ein Zombie-Undo im Toolbar, der auf eine tote ID PATCHt (404 -> roter Toast).
  useEffect(() => {
    if (!lastAction) return;
    const ids = new Set(aktuell.map((o) => String(o.id)));
    if (!ids.has(String(lastAction.id))) setLastAction(null);
  }, [objekte, mode, lastAction]);

  // Neuer KI-Vorschlag: alte Vorschlag-Overrides verwerfen (schweben sonst über neuen
  // Raummaßen) + automatisch in die Vorschlag-Ansicht wechseln.
  useEffect(() => {
    setPosOverride((p) => {
      const next: Record<string, { x: number; y: number }> = {};
      for (const k of Object.keys(p)) if (!k.startsWith('vorschlag-')) next[k] = p[k];
      return next;
    });
    setRotOverride((r) => {
      const next: Record<string, number> = {};
      for (const k of Object.keys(r)) if (!k.startsWith('vorschlag-')) next[k] = r[k];
      return next;
    });
    if (vorschlag && vorschlag.length > 0) setMode('vorschlag');
    else if (mode !== 'jetzt') setMode('jetzt'); // Vorschlag verschwunden -> zurück auf "Jetzt" (keine Sackgasse)
  }, [vorschlag]);

  const pxPerCm = computePxPerCm(breite_cm, tiefe_cm, large);
  const w = Math.max(180, breite_cm * pxPerCm);
  const h = Math.max(160, tiefe_cm * pxPerCm);

  const showToggle = !!vorschlag && vorschlag.length > 0;
  const aktuell = mode === 'vorschlag' && vorschlag ? vorschlag : objekte;
  const dragEnabled = editable && mode === 'jetzt';
  // Selected-Panel nur im echten Bearbeitungsmodus (Jetzt + editable) auf echte Objekte.
  const selectedObj = dragEnabled ? (objekte.find((o) => o.id === selected) ?? null) : null;

  // Objekt innerhalb der Raum-Wände halten, inkl. Drehwinkel (E8, wie der Server).
  function clampPx(px: number, py: number, ow: number, oh: number, rot = 0) {
    return clampRotatedPx(px, py, ow, oh, rot, w, h);
  }

  // Rotation eines Objekts um ±15° (nur echter Bearbeitungsmodus). Der Server clampt auch
  // bei reiner Drehung und liefert x, y, rot_deg zurück -> das ist die Wahrheit (E9).
  // Fehler -> Winkel UND Position zurückrollen.
  async function rotateSelected(delta: number) {
    if (!selectedObj) return;
    const key = String(selectedObj.id);
    const before = rotOverride[key] ?? selectedObj.rot_deg ?? 0;
    const beforePx = posOverride[key] ?? { x: selectedObj.x * pxPerCm, y: selectedObj.y * pxPerCm };
    const after = ((before + delta) % 360 + 360) % 360;
    const guess = clampPx(beforePx.x, beforePx.y, Math.max(12, selectedObj.breite_cm * pxPerCm), Math.max(8, selectedObj.tiefe_cm * pxPerCm), after);
    setRotOverride((p) => ({ ...p, [key]: after }));
    setPosOverride((p) => ({ ...p, [key]: guess })); // optimistisch, der Server entscheidet
    try {
      const saved = await onRotate?.(selectedObj.id, after);
      let afterPx = guess;
      if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
        afterPx = { x: saved.x * pxPerCm, y: saved.y * pxPerCm };
        setPosOverride((p) => ({ ...p, [key]: afterPx }));
      }
      if (saved && typeof saved.rot_deg === 'number') {
        setRotOverride((p) => ({ ...p, [key]: saved.rot_deg }));
      }
      setLastAction({
        kind: 'rotate', id: selectedObj.id, key,
        beforeRot: before, afterRot: after,
        beforePx, beforeCm: { x: beforePx.x / pxPerCm, y: beforePx.y / pxPerCm }, afterPx,
      });
    } catch {
      // Speichern fehlgeschlagen -> Winkel UND Position zurückrollen
      setRotOverride((p) => ({ ...p, [key]: before }));
      setPosOverride((p) => ({ ...p, [key]: beforePx }));
    }
  }

  // Undo der letzten Aktion (Verschiebung ODER Rotation) per PATCH zurücksetzen.
  async function undo() {
    if (!lastAction) return;
    const a = lastAction;
    try {
      if (a.kind === 'move' && a.beforePx && a.beforeCm) {
        setPosOverride((p) => ({ ...p, [a.key]: a.beforePx! }));
        await onMove?.(a.id, a.beforeCm.x, a.beforeCm.y);
      } else if (a.kind === 'rotate' && a.beforeRot !== undefined) {
        // Winkel UND Position zurück (die Drehung kann das Objekt per Clamping verschoben haben)
        setRotOverride((p) => ({ ...p, [a.key]: a.beforeRot! }));
        if (a.beforePx) setPosOverride((p) => ({ ...p, [a.key]: a.beforePx! }));
        const saved = await onRotate?.(a.id, a.beforeRot!, a.beforeCm);
        if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
          setPosOverride((p) => ({ ...p, [a.key]: { x: saved.x * pxPerCm, y: saved.y * pxPerCm } }));
        }
        if (saved && typeof saved.rot_deg === 'number') {
          setRotOverride((p) => ({ ...p, [a.key]: saved.rot_deg }));
        }
      }
      setLastAction(null);
    } catch {
      // Persistenz des Undo fehlgeschlagen -> zurück zum Zustand VOR dem Undo
      if (a.afterPx) setPosOverride((p) => ({ ...p, [a.key]: a.afterPx! }));
      if (a.kind === 'rotate' && a.afterRot !== undefined) setRotOverride((p) => ({ ...p, [a.key]: a.afterRot! }));
    }
  }

  function renderObject(o: GrundrissObject) {
    const key = String(o.id);
    const start = { x: o.x * pxPerCm, y: o.y * pxPerCm };
    const base = posOverride[key] ?? start;
    const ow = Math.max(12, o.breite_cm * pxPerCm);
    const oh = Math.max(8, o.tiefe_cm * pxPerCm);
    const isSel = selected === o.id;
    const rot = rotOverride[key] ?? o.rot_deg ?? 0;

    const pan = PanResponder.create({
      onStartShouldSetPanResponder: () => dragEnabled,
      onMoveShouldSetPanResponder: () => dragEnabled,
      onPanResponderGrant: () => {
        setSelected(o.id);
        originRef.current[key] = base; // Drag-Referenzpunkt einmalig einfrieren
        beforeRef.current[key] = base; // Undo-Snapshot vor dieser Verschiebung
      },
      onPanResponderMove: (_evt, g) => {
        const origin = originRef.current[key] ?? base;
        const c = clampPx(origin.x + g.dx, origin.y + g.dy, ow, oh, rot);
        setPosOverride((p) => ({ ...p, [key]: c }));
      },
      onPanResponderRelease: async (_evt, g) => {
        const origin = originRef.current[key] ?? base;
        const c = clampPx(origin.x + g.dx, origin.y + g.dy, ow, oh, rot);
        setPosOverride((p) => ({ ...p, [key]: c }));
        const beforePx = beforeRef.current[key] ?? origin;
        try {
          const saved = await onMove?.(o.id, c.x / pxPerCm, c.y / pxPerCm);
          // Backend-Wahrheit übernehmen (geclampt): die Serverantwort ist master fürs
          // Rendering, sonst maskiert die lokale Position dauerhaft den Serverstand und
          // eine geclampte Rand-Position weicht von der Anzeige ab.
          let renderPx = c;
          if (saved && typeof saved.x === 'number' && typeof saved.y === 'number') {
            renderPx = { x: saved.x * pxPerCm, y: saved.y * pxPerCm };
          }
          setPosOverride((p) => ({ ...p, [key]: renderPx }));
          // Nur eine tatsächliche Verschiebung als undo-bar merken (kein No-Op-Drag).
          if (beforePx.x !== c.x || beforePx.y !== c.y) {
            setLastAction({
              kind: 'move', id: o.id, key,
              beforePx, beforeCm: { x: beforePx.x / pxPerCm, y: beforePx.y / pxPerCm },
              afterPx: renderPx,
            });
          }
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
          transform: [{ rotate: `${rot}deg` }],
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
        <View style={[styles.segmentRow, large && styles.segmentRowLarge]}>
          <TouchableOpacity
            style={[styles.segment, mode === 'jetzt' && styles.segmentActive]}
            onPress={() => setMode('jetzt')}
          >
            <Text style={[styles.segmentText, large && styles.segmentTextLarge, mode === 'jetzt' && styles.segmentTextActive]}>Jetzt</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[styles.segment, mode === 'vorschlag' && styles.segmentActive]}
            onPress={() => setMode('vorschlag')}
          >
            <Text style={[styles.segmentText, large && styles.segmentTextLarge, mode === 'vorschlag' && styles.segmentTextActive]}>✨ Vorschlag</Text>
          </TouchableOpacity>
        </View>
      )}
      {/* Undo der letzten Position-/Rotations-Änderung (nur Bearbeitungsmodus) */}
      {dragEnabled && lastAction && (
        <TouchableOpacity style={styles.undoBtn} onPress={undo}>
          <Text style={styles.undoText}>↩️ Letzte Änderung rückgängig</Text>
        </TouchableOpacity>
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
      {/* Ausgewähltes Objekt: Rotations-Panel (nur echter Bearbeitungsmodus) */}
      {selectedObj && (
        <View style={styles.panelRow}>
          <Text style={styles.panelName} numberOfLines={1}>{selectedObj.name}</Text>
          <TouchableOpacity style={styles.panelBtn} onPress={() => rotateSelected(-ROT_STEP)}>
            <Text style={styles.panelBtnText}>↺ −{ROT_STEP}°</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.panelBtn} onPress={() => rotateSelected(ROT_STEP)}>
            <Text style={styles.panelBtnText}>↻ +{ROT_STEP}°</Text>
          </TouchableOpacity>
          <TouchableOpacity style={styles.panelClose} onPress={() => setSelected(null)}>
            <Text style={styles.panelCloseText}>✕</Text>
          </TouchableOpacity>
        </View>
      )}
      <Text style={styles.scaleLabel}>
        Maßstab 1 cm ≈ {pxPerCm.toFixed(2)} px{dragEnabled ? ' · Objekte ziehen zum Verschieben · Antippen zum Rotieren' : ''}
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
  segmentRowLarge: { marginBottom: 10, borderRadius: 12, padding: 4 },
  segment: { flex: 1, paddingVertical: 6, paddingHorizontal: 10, alignItems: 'center', borderRadius: 6 },
  segmentActive: { backgroundColor: colors.accentPrimary },
  segmentText: { color: colors.textSecondary, fontSize: 12, fontWeight: '600' },
  segmentTextLarge: { fontSize: 15 },
  segmentTextActive: { color: '#fff', fontWeight: '700' },
  undoBtn: { backgroundColor: colors.bgElevated, borderRadius: 8, paddingVertical: 6, paddingHorizontal: 12, marginBottom: 6 },
  undoText: { color: colors.textSecondary, fontSize: 12, fontWeight: '600' },
  object: {
    position: 'absolute', borderRadius: 2, borderWidth: 1,
    justifyContent: 'center', alignItems: 'center', paddingHorizontal: 3,
  },
  objectLabel: { color: '#fff', fontSize: 11, textAlign: 'center' },
  panelRow: {
    flexDirection: 'row', alignItems: 'center', marginTop: 6, paddingVertical: 6,
    paddingHorizontal: 10, borderRadius: 8, backgroundColor: colors.bgElevated,
  },
  panelName: { color: colors.textSecondary, fontSize: 12, flex: 1 },
  panelBtn: { paddingHorizontal: 10, paddingVertical: 5, borderRadius: 6, backgroundColor: colors.accentPrimary, marginLeft: 6 },
  panelBtnText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  panelClose: { paddingHorizontal: 8, paddingVertical: 5, borderRadius: 6, backgroundColor: colors.statusError, marginLeft: 4 },
  panelCloseText: { color: '#fff', fontSize: 12, fontWeight: '700' },
  dim: { position: 'absolute', color: colors.textMuted, fontSize: 10 },
  dimW: { top: 4, left: 4 },
  dimH: { bottom: 4, right: 4 },
  scaleLabel: { color: colors.textMuted, fontSize: 11, marginTop: 4 },
});