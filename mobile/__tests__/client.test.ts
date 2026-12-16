// Kein @types/node im Projekt (keine neue Abhängigkeit): Node-Module per require, ohne Typen.
declare const __dirname: string;
declare const global: any;
const fs: any = require('fs');
const path: any = require('path');

const mockStore = new Map<string, string>();
jest.mock('@react-native-async-storage/async-storage', () => ({
  __esModule: true,
  default: {
    getItem: async (k: string) => (mockStore.has(k) ? mockStore.get(k)! : null),
    setItem: async (k: string, v: string) => { mockStore.set(k, v); },
    clear: async () => { mockStore.clear(); },
  },
}));

const ENV = 'EXPO_PUBLIC_ROOMR_DEVICE_TOKEN';
const NO_TOKEN = 'Diese App wurde ohne Geräte-Token gebaut.';
const URL_ENV = 'EXPO_PUBLIC_ROOMR_BACKEND_URL';
const NO_BACKEND = 'Diese App wurde ohne Backend-Adresse gebaut.';
const DUMMY_URL = 'http://backend.example:8791';

// Modul pro Test neu laden: tokenPromise liegt im Modul-Scope.
function loadClient(): typeof import('../src/api/client') {
  let mod: any;
  jest.isolateModules(() => { mod = require('../src/api/client'); });
  return mod;
}

const jsonRes = (status: number, body: unknown) => ({ ok: status < 400, status, json: async () => body });

describe('client: Geräte-Token aus der Build-Umgebung', () => {
  const saved = process.env[ENV];
  const savedUrl = process.env[URL_ENV];
  let fetchMock: jest.Mock;

  beforeEach(async () => {
    process.env[URL_ENV] = DUMMY_URL;
    mockStore.clear();
    fetchMock = jest.fn();
    (global as any).fetch = fetchMock;
  });
  afterAll(() => {
    if (saved === undefined) delete process.env[ENV]; else process.env[ENV] = saved;
    if (savedUrl === undefined) delete process.env[URL_ENV]; else process.env[URL_ENV] = savedUrl;
  });

  it('sendet den Wert der Variable als device_token', async () => {
    process.env[ENV] = 'test-device-token';
    fetchMock
      .mockResolvedValueOnce(jsonRes(200, { access_token: 'jwt-1' }))
      .mockResolvedValueOnce(jsonRes(200, { ok: true }));
    await loadClient().api('/api/rooms');
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toMatch(/\/api\/auth\/token$/);
    expect(JSON.parse(init.body)).toEqual({ device_token: 'test-device-token' });
  });

  it.each([['nicht gesetzt', undefined], ['leer', '']])('Variable %s: kein fetch, klare Meldung, zweiter Aufruf versucht es erneut', async (_n, value) => {
    if (value === undefined) delete process.env[ENV]; else process.env[ENV] = value;
    const client = loadClient();
    await expect(client.api('/api/rooms')).rejects.toThrow(NO_TOKEN);
    expect(fetchMock).not.toHaveBeenCalled();

    // Kein vergiftetes Promise: nach dem Fehler wird erneut versucht (jetzt mit Token).
    process.env[ENV] = 'test-device-token';
    fetchMock
      .mockResolvedValueOnce(jsonRes(200, { access_token: 'jwt-2' }))
      .mockResolvedValueOnce(jsonRes(200, { ok: true }));
    await expect(client.api('/api/rooms')).resolves.toEqual({ ok: true });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ device_token: 'test-device-token' });
  });

  it('zweiter Aufruf ohne Variable scheitert erneut statt eines alten Fehlers zu hängen', async () => {
    delete process.env[ENV];
    const client = loadClient();
    await expect(client.api('/x')).rejects.toThrow(NO_TOKEN);
    await expect(client.api('/x')).rejects.toThrow(NO_TOKEN);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('client: Backend-Adresse aus der Build-Umgebung', () => {
  const saved = process.env[ENV];
  const savedUrl = process.env[URL_ENV];
  let fetchMock: jest.Mock;

  beforeEach(() => {
    mockStore.clear();
    process.env[ENV] = 'test-device-token';
    fetchMock = jest.fn();
    (global as any).fetch = fetchMock;
  });
  afterAll(() => {
    if (saved === undefined) delete process.env[ENV]; else process.env[ENV] = saved;
    if (savedUrl === undefined) delete process.env[URL_ENV]; else process.env[URL_ENV] = savedUrl;
  });

  it.each([
    ['ohne Schrägstrich', 'http://backend.example:8791'],
    ['mit Schrägstrich am Ende', 'http://backend.example:8791/'],
    ['mit mehreren Schrägstrichen und Leerzeichen', '  https://backend.example:8791//  '],
  ])('benutzt den Wert der Variable (%s) für Anmeldung und Anfrage', async (_n, value) => {
    process.env[URL_ENV] = value;
    const expected = value.trim().replace(/\/+$/, '');
    fetchMock
      .mockResolvedValueOnce(jsonRes(200, { access_token: 'jwt-1' }))
      .mockResolvedValueOnce(jsonRes(200, { ok: true }));
    const client = loadClient();
    await client.api('/api/rooms');
    expect(fetchMock.mock.calls[0][0]).toBe(`${expected}/api/auth/token`);
    expect(fetchMock.mock.calls[1][0]).toBe(`${expected}/api/rooms`);
    expect(client.backendBase()).toBe(expected);
  });

  it.each([
    ['nicht gesetzt', undefined],
    ['leer', ''],
    ['nur Leerzeichen', '   '],
    ['ohne Schema', 'backend.example:8791'],
    ['ftp-Adresse', 'ftp://backend.example'],
    ['nur Schema', 'http://'],
  ])('Variable %s: kein fetch, klare Meldung', async (_n, value) => {
    if (value === undefined) delete process.env[URL_ENV]; else process.env[URL_ENV] = value;
    const client = loadClient();
    await expect(client.api('/api/rooms')).rejects.toThrow(NO_BACKEND);
    expect(() => client.backendBase()).toThrow(NO_BACKEND);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

// Wächter: kein fest eingetragenes Token im Quelltext.
const ROOT = path.resolve(__dirname, '..');
export const HARDCODED = /\b\w*(TOKEN|SECRET|PASSWORD)\w*["']?\s*[:=]\s*["'`][^"'`\s]{16,}["'`]/i;

function files(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e: any) =>
    e.isDirectory() ? files(path.join(dir, e.name)) : [path.join(dir, e.name)]);
}
const watched = () => [
  ...files(path.join(ROOT, 'src')),
  path.join(ROOT, 'app.json'),
  path.join(ROOT, 'eas.json'),
];

describe('Wächter: keine fest eingetragenen Geheimnisse', () => {
  it('Muster erkennt ein Beispiel-Literal', () => {
    expect(HARDCODED.test("const DEVICE_TOKEN = 'abcdefghijklmnopqrstuvwxyz';")).toBe(true);
    expect(HARDCODED.test('"api_secret": "abcdefghijklmnop"')).toBe(true);
    expect(HARDCODED.test("const TOKEN_KEY = 'roomr_token';")).toBe(false);
  });

  it('src, app.json und eas.json enthalten kein Token-Literal', () => {
    const hits = watched().filter((f: string) => HARDCODED.test(fs.readFileSync(f, 'utf8')))
      .map((f: string) => path.relative(ROOT, f));
    expect(hits).toEqual([]);
  });
});
