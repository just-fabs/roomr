/* eslint-disable */
import React from 'react';
import { render, fireEvent, waitFor, act } from '@testing-library/react-native';
import RoomDetailScreen, { validCm } from '../src/screens/RoomDetailScreen';

const mockGetRoom = jest.fn();
const mockUpdateRoom = jest.fn();
jest.mock('../src/api/client', () => ({
  getRoom: (...a: unknown[]) => mockGetRoom(...a),
  updateRoom: (...a: unknown[]) => mockUpdateRoom(...a),
  getAuthToken: () => Promise.resolve('test-token'),
  backendBase: () => 'http://test',
}));
jest.mock('expo-image-picker', () => ({}));

const room = {
  id: 1, name: 'Wohnzimmer', ziel: '', eich_referenz_cm: null, eich_referenz_beschreibung: '',
  raum_breite_cm: null, raum_tiefe_cm: null, photos: [], objekte: [], layouts: [],
};

describe('validCm (RV-K-02)', () => {
  test.each([
    [0, false], [-1, false], [0.4, true], [1, true], [10000, true],
    [10000.5, false], [NaN, false], [Infinity, false], [-Infinity, false],
  ])('validCm(%p) = %p', (n, expected) => {
    expect(validCm(n as number)).toBe(expected);
  });
});

describe('RoomDetailScreen – saveMaße rundet vor der Prüfung (B-17)', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetRoom.mockResolvedValue(room);
    mockUpdateRoom.mockResolvedValue({});
  });

  async function eingabe(b: string, t: string) {
    const view = await render(<RoomDetailScreen route={{ params: { roomId: 1 } } as any} navigation={{} as any} />);
    await view.findByText('Wohnzimmer');
    await act(async () => { fireEvent.press(view.getByText('Eich/Maße')); });
    await view.findByText('💾 Raum-Maße speichern');
    await act(async () => { fireEvent.changeText(view.getByPlaceholderText('Breite cm'), b); });
    await act(async () => { fireEvent.changeText(view.getByPlaceholderText('Tiefe cm'), t); });
    await act(async () => { fireEvent.press(view.getByText('💾 Raum-Maße speichern')); });
    return view;
  }

  test('„0,4" -> kein updateRoom, vorhandene Meldung', async () => {
    const view = await eingabe('0,4', '300');
    await view.findByText('Gültige Breite und Tiefe in cm angeben');
    expect(mockUpdateRoom).not.toHaveBeenCalled();
  });

  test('„0,6" -> gesendet wird 1', async () => {
    await eingabe('0,6', '300');
    await waitFor(() => expect(mockUpdateRoom).toHaveBeenCalledWith(1, { raum_breite_cm: 1, raum_tiefe_cm: 300 }));
  });

  test('„250" -> gesendet wird 250', async () => {
    await eingabe('250', '250');
    await waitFor(() => expect(mockUpdateRoom).toHaveBeenCalledWith(1, { raum_breite_cm: 250, raum_tiefe_cm: 250 }));
  });
});
