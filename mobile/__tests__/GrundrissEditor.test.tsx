/**
 * Frontend-Test für GrundrissEditor: Vorher/Nachher-Toggle + Drag-Sperre im Vorschlag-Modus.
 * Kein Backend nötig.
 */
/* eslint-disable */
import React from 'react';
import { render, fireEvent, act } from '@testing-library/react-native';
import GrundrissEditor from '../src/components/GrundrissEditor';

const objekte = [{ id: 1, name: 'Sofa', x: 10, y: 10, breite_cm: 100, tiefe_cm: 80 }];
const vorschlag = [{ id: 'vorschlag-0', name: 'Sofa', x: 20, y: 20, breite_cm: 100, tiefe_cm: 80, is_neu_vorschlag: true }];

describe('GrundrissEditor – Vorschlag-Modus', () => {
  test('zeigt Drag-Hinweis nur im Jetzt-Modus, nicht im Vorschlag-Modus', async () => {
    const view = await render(
      <GrundrissEditor breite_cm={300} tiefe_cm={300} objekte={objekte} vorschlag={vorschlag} />
    );
    // Ein frischer Vorschlag schaltet automatisch in den Vorschlag-Modus -> Hinweis erst weg
    expect(view.queryByText(/Objekte ziehen zum Verschieben/)).toBeNull();

    await act(async () => { fireEvent.press(view.getByText('Jetzt')); });
    expect(view.getByText(/Objekte ziehen zum Verschieben/)).toBeTruthy();

    await act(async () => { fireEvent.press(view.getByText('✨ Vorschlag')); });
    expect(view.queryByText(/Objekte ziehen zum Verschieben/)).toBeNull();
  });

  test('ohne Vorschlag kein Umschalter, Drag-Hinweis bleibt sichtbar', async () => {
    const view = await render(<GrundrissEditor breite_cm={300} tiefe_cm={300} objekte={objekte} />);
    expect(view.queryByText('✨ Vorschlag')).toBeNull();
    expect(view.getByText(/Objekte ziehen zum Verschieben/)).toBeTruthy();
  });
});
