// Stellt sicher, dass css-what (nur ESM) in Jest ladbar ist (transformIgnorePatterns).
describe('css-what in Jest', () => {
  it('lädt css-select', () => {
    expect(typeof require('css-select').compile).toBe('function');
  });
  it('lädt react-native-svg/css', () => {
    expect(require('react-native-svg/css')).toBeDefined();
  });
});
