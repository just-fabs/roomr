/**
 * Clamping gedrehter Objekte (ROOMR-B-09, E8): identisch zum Server (_clamp_to_room).
 * Reine Rechnung, ohne Rendern. Maßstab 1 px = 1 cm und Rand 0, damit die cm-Beispiele
 * aus E8 direkt gelten.
 */
import { clampRotatedPx } from '../src/components/GrundrissEditor';

const RAUM_B = 400;
const RAUM_T = 300;
const OB = 300;
const OT = 40;
const clamp = (x: number, y: number, rot: number, w = OB, h = OT, rb = RAUM_B, rt = RAUM_T, margin = 0) =>
  clampRotatedPx(x, y, w, h, rot, rb, rt, margin);

describe('clampRotatedPx – Beispiele aus E8 (Raum 400×300, Objekt 300×40)', () => {
  test('0°: Ziel (9999, 9999) -> (100, 260)', () => {
    const r = clamp(9999, 9999, 0);
    expect(r.x).toBeCloseTo(100, 6);
    expect(r.y).toBeCloseTo(260, 6);
  });

  test('45°: Ziel (9999, 9999) -> (129,8; 159,8)', () => {
    const r = clamp(9999, 9999, 45);
    expect(r.x).toBeCloseTo(129.8, 1);
    expect(r.y).toBeCloseTo(159.8, 1);
  });

  test('90°: Ziel (9999, 9999) -> (230, 130)', () => {
    const r = clamp(9999, 9999, 90);
    expect(r.x).toBeCloseTo(230, 6);
    expect(r.y).toBeCloseTo(130, 6);
  });

  test('45°: untere Grenze darf negativ sein (x = -29,8; y = 100,2)', () => {
    const r = clamp(-9999, -9999, 45);
    expect(r.x).toBeCloseTo(-29.8, 1);
    expect(r.y).toBeCloseTo(100.2, 1);
  });

  test('90°: untere Grenze (-130, 130)', () => {
    const r = clamp(-9999, -9999, 90);
    expect(r.x).toBeCloseTo(-130, 6);
    expect(r.y).toBeCloseTo(130, 6);
  });

  test('180° wie 0°, 270° wie 90°', () => {
    const a = clamp(9999, 9999, 180);
    expect(a.x).toBeCloseTo(100, 6);
    expect(a.y).toBeCloseTo(260, 6);
    const b = clamp(9999, 9999, 270);
    expect(b.x).toBeCloseTo(230, 6);
    expect(b.y).toBeCloseTo(130, 6);
  });

  test('Position innerhalb der Grenzen bleibt unverändert', () => {
    const r = clamp(50, 120, 0);
    expect(r).toEqual({ x: 50, y: 120 });
  });
});

describe('clampRotatedPx – beliebige Winkel', () => {
  // Eckpunkte des gedrehten Rechtecks (Drehung um den Mittelpunkt) müssen im Raum liegen
  // und mindestens eine Wand berühren, wenn das Ziel weit außerhalb liegt.
  function corners(x: number, y: number, w: number, h: number, deg: number) {
    const t = (deg * Math.PI) / 180;
    const cx = x + w / 2;
    const cy = y + h / 2;
    return [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]].map(([dx, dy]) => ({
      x: cx + dx * Math.cos(t) - dy * Math.sin(t),
      y: cy + dx * Math.sin(t) + dy * Math.cos(t),
    }));
  }

  test.each([15, 30, 60, 135, 200, 315])('%i°: Hüllrechteck liegt im Raum und liegt an der Wand', (deg) => {
    for (const [tx, ty] of [[9999, 9999], [-9999, -9999]]) {
      const r = clamp(tx, ty, deg);
      const cs = corners(r.x, r.y, OB, OT, deg);
      const minX = Math.min(...cs.map((c) => c.x));
      const maxX = Math.max(...cs.map((c) => c.x));
      const minY = Math.min(...cs.map((c) => c.y));
      const maxY = Math.max(...cs.map((c) => c.y));
      const eps = 1e-6;
      expect(minX).toBeGreaterThanOrEqual(-eps);
      expect(minY).toBeGreaterThanOrEqual(-eps);
      expect(maxX).toBeLessThanOrEqual(RAUM_B + eps);
      expect(maxY).toBeLessThanOrEqual(RAUM_T + eps);
      if (tx > 0) {
        expect(maxX).toBeCloseTo(RAUM_B, 6);
        expect(maxY).toBeCloseTo(RAUM_T, 6);
      } else {
        expect(minX).toBeCloseTo(0, 6);
        expect(minY).toBeCloseTo(0, 6);
      }
    }
  });

  test('15°: konkreter Wert (Versatz aus E8-Formel)', () => {
    const t = (15 * Math.PI) / 180;
    const ox = (OB * Math.cos(t) + OT * Math.sin(t) - OB) / 2;
    const oy = (OB * Math.sin(t) + OT * Math.cos(t) - OT) / 2;
    const r = clamp(9999, 9999, 15);
    expect(r.x).toBeCloseTo(RAUM_B - OB - ox, 6);
    expect(r.y).toBeCloseTo(RAUM_T - OT - oy, 6);
    // 15° ist NICHT wie 0°: alte Logik (nur 90°-Tausch) hätte (100, 260) geliefert
    expect(r.y).toBeLessThan(260 - 20);
  });
});

describe('clampRotatedPx – Sonderfälle', () => {
  test('Objekt größer als der Raum: untere Grenze gilt (0° -> 0/0, 90° -> versetzt)', () => {
    const r0 = clamp(9999, 9999, 0, 500, 400);
    expect(r0).toEqual({ x: 0, y: 0 });
    const r90 = clamp(9999, 9999, 90, 500, 400);
    expect(r90.x).toBeCloseTo(-50, 6); // (400-500)/2
    expect(r90.y).toBeCloseTo(50, 6); // (500-400)/2
  });

  test('Rand von 3 px bleibt: 0° -> obere Grenze Raum - Objekt - 3', () => {
    const r = clamp(9999, 9999, 0, OB, OT, RAUM_B, RAUM_T, 3);
    expect(r.x).toBeCloseTo(97, 6);
    expect(r.y).toBeCloseTo(257, 6);
    const lo = clamp(-9999, -9999, 0, OB, OT, RAUM_B, RAUM_T, 3);
    expect(lo).toEqual({ x: 3, y: 3 });
  });

  test('Rand von 3 px bei 90°: Versatz kommt dazu (untere Grenze 3 + ox)', () => {
    const lo = clamp(-9999, -9999, 90, OB, OT, RAUM_B, RAUM_T, 3);
    expect(lo.x).toBeCloseTo(3 - 130, 6);
    expect(lo.y).toBeCloseTo(3 + 130, 6);
  });

  test('negative und über 360 liegende Winkel verhalten sich periodisch', () => {
    const a = clamp(9999, 9999, -45);
    const b = clamp(9999, 9999, 315);
    expect(a.x).toBeCloseTo(b.x, 6);
    expect(a.y).toBeCloseTo(b.y, 6);
  });
});
