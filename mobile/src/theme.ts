// Design-Tokens für Roomr
/* eslint-disable */
export const colors = {
  bgBase: '#0F1117',
  bgSurface: '#171A22',
  bgElevated: '#1F2430',
  textPrimary: '#E8EAF2',
  textSecondary: '#9AA3B2',
  textMuted: '#6B7484',
  border: '#262C3A',
  accentPrimary: '#4F8CFF',
  accentSubtle: '#4F8CFF26',
  statusOk: '#22C55E',
  statusWarn: '#F59E0B',
  statusError: '#EF4444',
  floor: '#1A1E28',
  wall: '#3A4154',
  wallLight: '#4A5268',
  object: '#2E3A5C',
  objectSel: '#4F8CFF',
  door: '#22C55E',
  window: '#3B82F6',
} as const;

export const type = {
  display: 26,
  heading: 20,
  title: 17,
  body: 14,
  caption: 12,
} as const;

export const spacing = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 40 } as const;
