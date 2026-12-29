// One owner for the canonical Settings sections. The Settings view renders
// them and the navigation search indexes them, so a section can never exist
// in Settings without being findable by name, or be indexed without opening
// a real section. Labels resolve through the message catalog per locale.
export const SETTINGS_SECTIONS = Object.freeze([
  Object.freeze({ id: "appearance", messageId: "settings.section.appearance" }),
  Object.freeze({ id: "display", messageId: "settings.section.display" }),
  Object.freeze({ id: "audio", messageId: "settings.section.audio" }),
  Object.freeze({ id: "network", messageId: "settings.section.network" }),
  Object.freeze({ id: "devices", messageId: "settings.section.devices" }),
  Object.freeze({ id: "notifications", messageId: "settings.section.notifications" }),
  Object.freeze({ id: "security", messageId: "settings.section.security" }),
  Object.freeze({ id: "backup", messageId: "settings.section.backup" }),
  Object.freeze({ id: "regional", messageId: "settings.section.regional" }),
  Object.freeze({ id: "accessibility", messageId: "settings.section.accessibility" }),
  Object.freeze({ id: "intelligence", messageId: "settings.section.intelligence" }),
]);

export function isSettingsSection(value) {
  return SETTINGS_SECTIONS.some((section) => section.id === value);
}
