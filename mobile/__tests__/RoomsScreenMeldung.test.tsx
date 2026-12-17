/**
 * RoomsScreen mit ECHTEM API-Client (nur fetch und AsyncStorage sind ersetzt):
 * Der Startbildschirm zeigt bei fehlender/ungültiger Backend-Adresse und fehlendem Geräte-Token
 * die eigene Meldung des Clients, die Tailscale-Meldung nur bei einem echten Netzfehler.
 */
/* eslint-disable */
import React from 'react';
import { render } from '@testing-library/react-native';
import RoomsScreen from '../src/screens/RoomsScreen';

declare const global: any;
const mockStore = new Map<string, string>();
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: {
    getItem: async (k: string) => (mockStore.has(k) ? mockStore.get(k)! : null),
    setItem: async (k: string, v: string) => { mockStore.set(k, v); },
  },
}));
jest.mock('@react-navigation/native', () => ({
  useNavigation: () => ({ navigate: jest.fn() }),
  useFocusEffect: (cb: () => void) => { require('react').useEffect(cb, []); },
}));
jest.mock('react-native-safe-area-context', () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 0, left: 0, right: 0 }),
}));

const URL_ENV = 'EXPO_PUBLIC_ROOMR_BACKEND_URL';
const TOKEN_ENV = 'EXPO_PUBLIC_ROOMR_DEVICE_TOKEN';
const NO_BACKEND = 'Diese App wurde ohne Backend-Adresse gebaut.';
const NO_TOKEN = 'Diese App wurde ohne Geräte-Token gebaut.';
const TAILSCALE = 'Backend nicht erreichbar. Prüfe Tailscale + Backend.';

describe('RoomsScreen: Meldung je Ursache (echter Client)', () => {
  const saved = { url: process.env[URL_ENV], token: process.env[TOKEN_ENV] };
  let fetchMock: jest.Mock;

  // Kein Modul-Neuladen nötig: tokenPromise bleibt nur nach einem Erfolg erhalten, hier
  // scheitert jeder Aufruf (siehe getToken im Client).
  const renderScreen = () => render(<RoomsScreen />);

  beforeEach(() => {
    mockStore.clear();
    process.env[URL_ENV] = 'http://backend.example:8791';
    process.env[TOKEN_ENV] = 'dummy-geraete-token';
    fetchMock = jest.fn();
    global.fetch = fetchMock;
  });
  afterAll(() => {
    if (saved.url === undefined) delete process.env[URL_ENV]; else process.env[URL_ENV] = saved.url;
    if (saved.token === undefined) delete process.env[TOKEN_ENV]; else process.env[TOKEN_ENV] = saved.token;
  });

  test('fehlende Backend-Adresse: Meldung des Clients, kein fetch', async () => {
    delete process.env[URL_ENV];
    const view = await renderScreen();
    expect(await view.findByText(NO_BACKEND)).toBeTruthy();
    expect(view.queryByText(TAILSCALE)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test('ungültige Backend-Adresse (ohne http/https): Meldung des Clients, kein fetch', async () => {
    process.env[URL_ENV] = 'backend.example:8791';
    const view = await renderScreen();
    expect(await view.findByText(NO_BACKEND)).toBeTruthy();
    expect(view.queryByText(TAILSCALE)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test('fehlendes Geräte-Token: Meldung des Clients, kein fetch', async () => {
    delete process.env[TOKEN_ENV];
    const view = await renderScreen();
    expect(await view.findByText(NO_TOKEN)).toBeTruthy();
    expect(view.queryByText(TAILSCALE)).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  test('echter Netzfehler (fetch wirft): Tailscale-Meldung', async () => {
    fetchMock.mockRejectedValue(new TypeError('Network request failed'));
    const view = await renderScreen();
    expect(await view.findByText(TAILSCALE)).toBeTruthy();
    expect(view.queryByText(NO_BACKEND)).toBeNull();
    expect(view.queryByText(NO_TOKEN)).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
  });
});
