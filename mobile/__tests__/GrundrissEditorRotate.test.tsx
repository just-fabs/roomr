/**
 * Drehung im GrundrissEditor (ROOMR-B-09, E9): die vom Server gelieferte Position/Winkel
 * ist die Wahrheit; bei Fehler Rollback von Winkel UND Position; Undo stellt beides her.
 */
/* eslint-disable */
import React from 'react';
import { render, fireEvent, act, waitFor } from '@testing-library/react-native';
import GrundrissEditor from '../src/components/GrundrissEditor';

const objekte = [{ id: 1, name: 'Sofa', x: 100, y: 100, breite_cm: 100, tiefe_cm: 40, rot_deg: 0 }];

const touch = { identifier: 1, pageX: 10, pageY: 10, locationX: 10, locationY: 10, timestamp: 1, target: 1, touches: [], changedTouches: [] };
const grantEvent = {
  nativeEvent: touch,
  touchHistory: {
    indexOfSingleActiveTouch: 0, mostRecentTimeStamp: 1, numberActiveTouches: 1,
    touchBank: [{ touchActive: true, startPageX: 10, startPageY: 10, startTimeStamp: 1, currentPageX: 10, currentPageY: 10, currentTimeStamp: 1, previousPageX: 10, previousPageY: 10, previousTimeStamp: 1 }],
  },
};

async function selectSofa(view: any) {
  const label = view.getByText(/Sofa 100×40/);
  await act(async () => { fireEvent(label, 'responderGrant', grantEvent); });
  expect(view.getByText('↻ +15°')).toBeTruthy();
}

function rotOf(view: any): number {
  const label = view.getByText(/Sofa 100×40/);
  let n = label;
  while (n) {
    const st = n.props?.style;
    const flat = Array.isArray(st) ? Object.assign({}, ...st.flat(5).filter(Boolean)) : st;
    if (flat?.transform) return parseFloat(flat.transform[0].rotate);
    n = n.parent;
  }
  throw new Error('kein transform');
}
function posOf(view: any): { left: number; top: number } {
  let n = view.getByText(/Sofa 100×40/);
  while (n) {
    const st = n.props?.style;
    const flat = Array.isArray(st) ? Object.assign({}, ...st.flat(5).filter(Boolean)) : st;
    if (flat?.transform) return { left: flat.left, top: flat.top };
    n = n.parent;
  }
  throw new Error('kein left/top');
}

describe('GrundrissEditor – Drehung übernimmt Server-Wahrheit', () => {
  test('Server-Position und -Winkel nach Drehung werden gerendert, Aufruf mit neuem Winkel', async () => {
    const onRotate = jest.fn().mockResolvedValue({ x: 150, y: 120, rot_deg: 15 });
    const view = await render(<GrundrissEditor breite_cm={400} tiefe_cm={300} objekte={objekte} onRotate={onRotate} />);
    await selectSofa(view);
    const vorher = posOf(view);
    await act(async () => { fireEvent.press(view.getByText('↻ +15°')); });
    expect(onRotate).toHaveBeenCalledWith(1, 15);
    await waitFor(() => expect(rotOf(view)).toBe(15));
    const nachher = posOf(view);
    expect(nachher.left).not.toBe(vorher.left);
    // Server-Position ist Wahrheit: x/y verhalten sich wie 150/120 (cm) im selben Maßstab
    expect(nachher.left / nachher.top).toBeCloseTo(150 / 120, 5);
  });

  test('Fehler beim Speichern: Winkel UND Position werden zurückgerollt', async () => {
    const onRotate = jest.fn().mockRejectedValue(new Error('500'));
    const view = await render(<GrundrissEditor breite_cm={400} tiefe_cm={300} objekte={objekte} onRotate={onRotate} />);
    await selectSofa(view);
    const vorher = posOf(view);
    await act(async () => { fireEvent.press(view.getByText('↻ +15°')); });
    expect(onRotate).toHaveBeenCalledTimes(1);
    expect(rotOf(view)).toBe(0);
    expect(posOf(view)).toEqual(vorher);
    // kein Undo-Button, weil nichts gespeichert wurde
    expect(view.queryByText(/Letzte Änderung rückgängig/)).toBeNull();
  });

  test('Undo einer Drehung schickt Winkel UND Position zurück', async () => {
    const onRotate = jest
      .fn()
      .mockResolvedValueOnce({ x: 150, y: 120, rot_deg: 15 })
      .mockResolvedValueOnce({ x: 100, y: 100, rot_deg: 0 });
    const view = await render(<GrundrissEditor breite_cm={400} tiefe_cm={300} objekte={objekte} onRotate={onRotate} />);
    await selectSofa(view);
    const vorher = posOf(view);
    await act(async () => { fireEvent.press(view.getByText('↻ +15°')); });
    await act(async () => { fireEvent.press(view.getByText(/Letzte Änderung rückgängig/)); });
    expect(onRotate).toHaveBeenLastCalledWith(1, 0, expect.objectContaining({ x: expect.any(Number), y: expect.any(Number) }));
    const pos = onRotate.mock.calls[1][2];
    expect(pos.x).toBeCloseTo(100, 5);
    expect(pos.y).toBeCloseTo(100, 5);
    expect(rotOf(view)).toBe(0);
    expect(posOf(view).left).toBeCloseTo(vorher.left, 5);
    expect(posOf(view).top).toBeCloseTo(vorher.top, 5);
  });
});
