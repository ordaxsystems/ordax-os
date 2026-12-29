// What lies behind the ring on the owner's Central.
export const LOOK_PREFERENCE_ID = 'surface.look';
export const LOOKS = Object.freeze(['ring', 'ring-photo']);
// Saved by an earlier delivery, when the previous Central was still a choice.
const RETIRED_LOOK = 'classic';

export const lookPreference = Object.freeze({
  id: LOOK_PREFERENCE_ID, sectionId: 'workspace', label: 'Central',
  title: 'Fundo da tela inicial', description: 'Luz ou a foto da baía.',
  defaultValue: 'ring',
  validate(value) {
    if (value === RETIRED_LOOK) return 'ring';
    if (!LOOKS.includes(value)) throw new TypeError('Unsupported look: ' + String(value));
    return value;
  },
});
