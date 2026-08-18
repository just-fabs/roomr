/**
 * Frontend-Tests für RoomsScreen: Räume anzeigen + neuen Raum anlegen.
 * Mockt den API-Client, damit kein echtes Backend nötig ist.
 */
/* eslint-disable */
import React from 'react';
import { render, fireEvent, waitFor, act } from '@testing-library/react-native';
import RoomsScreen from '../src/screens/RoomsScreen';

const mockListRooms = jest.fn();
const mockCreateRoom = jest.fn();
jest.mock('../src/api/client', () => ({
  listRooms: (...a: unknown[]) => mockListRooms(...a),
  createRoom: (...a: unknown[]) => mockCreateRoom(...a),
}));

const mockNavigate = jest.fn();
jest.mock('@react-navigation/native', () => ({
  useNavigation: () => ({ navigate: mockNavigate }),
  useFocusEffect: (cb: () => void) => { require('react').useEffect(cb, []); },
}));

jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const rooms = [
  { id: 1, name: 'Wohnzimmer', layout_count: 2 },
  { id: 2, name: 'Büro', layout_count: 0 },
];

describe('RoomsScreen', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockListRooms.mockResolvedValue(rooms);
  });

  test('zeigt vorhandene Räume an', async () => {
    const view = await render(<RoomsScreen />);
    expect(await view.findByText('Wohnzimmer')).toBeTruthy();
    expect(await view.findByText('Büro')).toBeTruthy();
  });

  test('zeigt Empty-State bei keine Räume', async () => {
    mockListRooms.mockResolvedValueOnce([]);
    const view = await render(<RoomsScreen />);
    expect(await view.findByText(/Noch keine Räume/)).toBeTruthy();
  });

  test('kein doppelter App-Name im Screen (nur Navigator-Header)', async () => {
    // Der Screen soll KEINEN eigenen "Roomr"-Header-Text mehr rendern
    const view = await render(<RoomsScreen />);
    await view.findByText('Wohnzimmer');
    expect(view.queryAllByText('Roomr').length).toBe(0);
  });

  test('legt neuen Raum an und navigiert', async () => {
    mockCreateRoom.mockResolvedValue({ id: 99, name: 'Küche' });
    const view = await render(<RoomsScreen />);
    const input = view.getByPlaceholderText('Neuer Raum (z.B. Wohnzimmer)');
    await act(async () => { fireEvent.changeText(input, 'Küche'); });
    await act(async () => { fireEvent.press(view.getByTestId('addRoomBtn')); });
    await waitFor(() => {
      expect(mockCreateRoom).toHaveBeenCalledWith('Küche');
      expect(mockNavigate).toHaveBeenCalledWith('RoomDetail', { roomId: 99 });
    });
  });

  test('kein createRoom bei leerem Eingabefeld', async () => {
    const view = await render(<RoomsScreen />);
    await view.findByText('Wohnzimmer');
    await act(async () => { fireEvent.press(view.getByTestId('addRoomBtn')); });
    await waitFor(() => {
      expect(mockCreateRoom).not.toHaveBeenCalled();
    });
  });
});
