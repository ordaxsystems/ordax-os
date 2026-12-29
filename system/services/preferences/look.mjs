// How the owner's Central looks. "classic" is the earlier one, kept whole.
export const LOOK_PREFERENCE_ID = 'surface.look';
export const LOOKS = Object.freeze([
  Object.freeze({ value: 'ring', label: 'Novo, fundo de luz' }),
  Object.freeze({ value: 'ring-photo', label: 'Novo, foto da baía' }),
  Object.freeze({ value: 'classic', label: 'Visual anterior' }),
]);

export const lookPreference = Object.freeze({
  id: LOOK_PREFERENCE_ID, sectionId: 'workspace', label: 'Central',
  title: 'Visual da tela inicial', description: 'Escolha a tela inicial; os aplicativos não mudam.',
  defaultValue: 'ring',
  validate(value) {
    if (!LOOKS.some((look) => look.value === value)) throw new TypeError('Unsupported look: ' + String(value));
    return value;
  },
});
