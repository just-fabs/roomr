/**
 * Frontend-Test für RoomDetailScreen: Mehrfach-Foto-Upload aus der Galerie.
 * Mockt API-Client + expo-image-picker, kein echtes Backend/Gerät nötig.
 */
/* eslint-disable */
import React from 'react';
import { render, fireEvent, waitFor, act } from '@testing-library/react-native';
import RoomDetailScreen from '../src/screens/RoomDetailScreen';

const mockGetRoom = jest.fn();
const mockUploadPhoto = jest.fn();
jest.mock('../src/api/client', () => ({
  getRoom: (...a: unknown[]) => mockGetRoom(...a),
  uploadPhoto: (...a: unknown[]) => mockUploadPhoto(...a),
  BRIDGE_BASE: 'http://test',
}));

const mockRequestMediaLibraryPermissionsAsync = jest.fn();
const mockLaunchImageLibraryAsync = jest.fn();
jest.mock('expo-image-picker', () => ({
  requestCameraPermissionsAsync: jest.fn(),
  launchCameraAsync: jest.fn(),
  requestMediaLibraryPermissionsAsync: (...a: unknown[]) => mockRequestMediaLibraryPermissionsAsync(...a),
  launchImageLibraryAsync: (...a: unknown[]) => mockLaunchImageLibraryAsync(...a),
}));

const room = {
  id: 1, name: 'Wohnzimmer', ziel: '', eich_referenz_cm: null, eich_referenz_beschreibung: '',
  raum_breite_cm: null, raum_tiefe_cm: null, photos: [], objekte: [], layouts: [],
};

describe('RoomDetailScreen – Galerie-Upload', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetRoom.mockResolvedValue(room);
  });

  test('lädt alle ausgewählten Galerie-Fotos hoch', async () => {
    mockRequestMediaLibraryPermissionsAsync.mockResolvedValue({ granted: true });
    mockLaunchImageLibraryAsync.mockResolvedValue({
      canceled: false,
      assets: [{ uri: 'file://a.jpg' }, { uri: 'file://b.jpg' }],
    });
    mockUploadPhoto.mockResolvedValue({});

    const view = await render(<RoomDetailScreen route={{ params: { roomId: 1 } } as any} navigation={{} as any} />);
    await view.findByText('Wohnzimmer');

    await act(async () => { fireEvent.press(view.getByText('🖼️ Fotos aus Galerie')); });

    await waitFor(() => {
      expect(mockUploadPhoto).toHaveBeenCalledTimes(2);
      expect(mockUploadPhoto).toHaveBeenCalledWith(1, 'file://a.jpg');
      expect(mockUploadPhoto).toHaveBeenCalledWith(1, 'file://b.jpg');
    });
    await view.findByText('2 Foto(s) hochgeladen ✓');
  });

  test('Galerie-Zugriff verweigert -> kein Upload', async () => {
    mockRequestMediaLibraryPermissionsAsync.mockResolvedValue({ granted: false });

    const view = await render(<RoomDetailScreen route={{ params: { roomId: 1 } } as any} navigation={{} as any} />);
    await view.findByText('Wohnzimmer');

    await act(async () => { fireEvent.press(view.getByText('🖼️ Fotos aus Galerie')); });

    await view.findByText('Galerie-Zugriff verweigert');
    expect(mockUploadPhoto).not.toHaveBeenCalled();
  });
});

describe('RoomDetailScreen – Maßstab-Presets', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetRoom.mockResolvedValue(room);
  });

  test('"Eigene Länge" leert die Eich-Felder statt No-Op', async () => {
    const view = await render(<RoomDetailScreen route={{ params: { roomId: 1 } } as any} navigation={{} as any} />);
    await view.findByText('Wohnzimmer');

    await act(async () => { fireEvent.press(view.getByText('Türbreite 80cm')); });
    expect(view.getByPlaceholderText('Länge in cm (z.B. 90)').props.value).toBe('80');

    await act(async () => { fireEvent.press(view.getByText('Eigene Länge')); });
    expect(view.getByPlaceholderText('Länge in cm (z.B. 90)').props.value).toBe('');
    expect(view.getByPlaceholderText('worauf? z.B. Türbreite').props.value).toBe('');
  });
});
