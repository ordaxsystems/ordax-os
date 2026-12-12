from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "system" / "surface" / "ui" / "settings-overview-controls.mjs"
SETTINGS_SECTIONS_OWNER = ROOT / "system" / "services" / "surface" / "settings-sections.mjs"
SETTINGS_CSS = ROOT / "system" / "surface" / "ui" / "settings.css"
QUICK_NETWORK = ROOT / "system" / "surface" / "ui" / "network-quick-panel.mjs"
NATIVE = ROOT / "system" / "composition" / "native" / "main.mjs"
WEB = ROOT / "system" / "composition" / "web" / "main.tsx"
APP = ROOT / "system" / "services" / "system-ui" / "settings" / "app.mjs"
SETTINGS_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "settings.mjs"
NOTIFICATIONS_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "notifications.mjs"
NETWORK_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "network.mjs"


class SettingsCanonicalNavigationTests(unittest.TestCase):
    def test_settings_owns_only_real_canonical_sections(self):
        controls = SETTINGS.read_text(encoding="utf-8")
        sections_owner = SETTINGS_SECTIONS_OWNER.read_text(encoding="utf-8")
        settings_i18n = SETTINGS_I18N.read_text(encoding="utf-8")
        self.assertIn('id: "appearance"', sections_owner)
        self.assertIn('id: "display"', sections_owner)
        self.assertIn('id: "accessibility"', sections_owner)
        self.assertIn('id: "regional"', sections_owner)
        self.assertIn('id: "network"', sections_owner)
        self.assertIn('id: "notifications"', sections_owner)
        self.assertIn('id: "audio"', sections_owner)
        self.assertIn('activeSection === "audio"', controls)
        self.assertIn("renderAudioCapability(view)", controls)
        self.assertIn("validSettingsSection", controls)
        self.assertIn("SETTINGS_SECTIONS.some((section) => section.id === value)", sections_owner)
        self.assertIn("services/surface/settings-sections.mjs", controls)
        self.assertIn('activeSection === "network"', controls)
        self.assertIn('activeSection === "notifications"', controls)
        self.assertIn("renderNotifications(view)", controls)
        self.assertIn("definition.sectionId !== sectionId", controls)
        self.assertIn('id: "display"', sections_owner)
        self.assertNotIn("detailId", controls)

    def test_app_activation_deep_link_is_bounded_to_settings_sections(self):
        controls = SETTINGS.read_text(encoding="utf-8")
        self.assertIn("assertAppActivationPort", controls)
        self.assertIn('activation.appId === "settings"', controls)
        self.assertIn("validSettingsSection(activation.target)", controls)
        self.assertIn("unsubscribeActivation?.()", controls)
        self.assertIn('lifecycle.getAppTarget("settings")', controls)
        self.assertIn('activationPort.publish({ appId: "settings", target: nextSection })', controls)

    def test_settings_network_polls_are_scoped_and_non_overlapping(self):
        controls = SETTINGS.read_text(encoding="utf-8")
        # Network tray remains the always-on owner; Settings must not duplicate reads
        # while another Settings section is selected.
        self.assertIn('findSlot()?.closest(SETTINGS_WINDOW_SELECTOR)', controls)
        # The same visibility gate can be expressed inline or through the
        # canonical networkWindowIsActive helper; both stop background reads.
        legacy_gate = 'activeSection !== "network" || !windowNode' in controls
        focused_gate = (
            "const networkWindowIsActive = () =>" in controls
            and 'activeSection === "network" && windowNode' in controls
            and '!windowNode.hidden && windowNode.dataset.active === "true"' in controls
            and "if (!networkWindowIsActive()) return;" in controls
            and "Boolean(networkWindowIsActive())" in controls
        )
        self.assertTrue(legacy_gate or focused_gate)
        self.assertIn('windowNode.hidden', controls)
        self.assertIn('windowNode.dataset.active !== "true"', controls)
        self.assertIn("setInterval(refreshActiveNetwork, 5000)", controls)
        self.assertEqual(controls.count("setInterval(refreshActiveNetwork, 5000)"), 1)
        self.assertNotIn("networkManagementPoll", controls)
        # Entering Network must immediately read the canonical ports, either
        # through the previous explicit section change or the scoped poll
        # activation path. Do not require an outdated source spelling.
        old_initial_refresh = "if (sectionChanged) refreshActiveNetwork()" in controls
        active_poll_refresh = (
            "renderView(sectionChanged);\n    syncNetworkPoll();" in controls
            and "if (shouldPoll && networkPoll === null) {" in controls
            and "networkPoll = setInterval(refreshActiveNetwork, 5000)" in controls
            and "refreshActiveNetwork();" in controls
        )
        self.assertTrue(old_initial_refresh or active_poll_refresh)
        self.assertIn("networkReadInFlight", controls)
        self.assertIn("networkManagementReadInFlight", controls)
        self.assertIn("networkReadInFlight = false", controls)
        self.assertIn("networkManagementReadInFlight = false", controls)

    def test_quick_wifi_opens_canonical_network_section(self):
        quick = QUICK_NETWORK.read_text(encoding="utf-8")
        network_i18n = NETWORK_I18N.read_text(encoding="utf-8")
        self.assertIn('settings.dataset.launchApp = "settings"', quick)
        self.assertIn('settings.dataset.appTarget = "network"', quick)
        self.assertIn('t("network.quick.settings")', quick)
        self.assertIn('"network.quick.settings": "Abrir Ajustes de rede"', network_i18n)
        self.assertIn('"network.quick.settings": "Open network settings"', network_i18n)

    def test_notifications_section_reuses_notification_owner(self):
        controls = SETTINGS.read_text(encoding="utf-8")
        css = SETTINGS_CSS.read_text(encoding="utf-8")
        settings_i18n = SETTINGS_I18N.read_text(encoding="utf-8")
        notifications_i18n = NOTIFICATIONS_I18N.read_text(encoding="utf-8")
        self.assertIn("assertNotificationsPort", controls)
        self.assertIn("listNotificationSources", controls)
        self.assertIn("notificationPort.setDoNotDisturb", controls)
        self.assertIn("notificationPort.setSourceEnabled", controls)
        self.assertIn("notificationPort?.subscribe", controls)
        self.assertIn("data-settings-notification-source", controls)
        self.assertIn("notificationSourceLabel(source.id, t)", controls)
        self.assertIn("notificationSourceDescription(source.id, t)", controls)
        self.assertIn('t("settings.notifications.dnd.title")', controls)
        self.assertIn('t("settings.notifications.sources.title")', controls)
        self.assertIn('"settings.notifications.dnd.title": "Do Not Disturb"', settings_i18n)
        self.assertIn('"notifications.source.systemUpdates.description": "Notices for applied updates', notifications_i18n)
        self.assertNotIn('"Não perturbe"', controls)
        self.assertNotIn('"Fontes que realmente notificam"', controls)
        self.assertNotIn('"Preferências de notificações salvas neste dispositivo."', controls)
        self.assertIn(".ordax-settings-notification-row", css)
        self.assertNotIn("localStorage", controls)

    def test_technical_capability_inventory_is_not_duplicated_in_settings(self):
        controls = SETTINGS.read_text(encoding="utf-8")
        css = SETTINGS_CSS.read_text(encoding="utf-8")
        self.assertNotIn("CAPABILITY_LABELS", controls)
        self.assertNotIn("Capacidades disponíveis", controls)
        self.assertNotIn("ordax-settings-capability", controls)
        self.assertNotIn("ordax-settings-capability", css)
        self.assertNotIn("ordax-settings-continuity", controls)
        self.assertNotIn("ordax-settings-continuity", css)

    def test_navigation_is_shared_and_responsive(self):
        css = SETTINGS_CSS.read_text(encoding="utf-8")
        self.assertIn(".ordax-settings-navigation {", css)
        self.assertIn(".ordax-settings-navigation-item", css)
        self.assertIn("overflow-x: auto", css)
        self.assertIn("@container settings-viewport (max-width: 680px)", css)
        self.assertIn("grid-template-columns: repeat(auto-fit", css)

    def test_native_wires_activation_and_notification_channels(self):
        native = NATIVE.read_text(encoding="utf-8")
        web = WEB.read_text(encoding="utf-8")
        # Settings mounts inside the deferred-screens try (lazy screens), so
        # the positional wiring sits one indent deeper; order is unchanged:
        # primary passes networkManagement, the fallback passes null, and
        # both pass the same appActivation + notifications channels.
        self.assertIn(
            "networkStatus,\n        networkManagement,\n        appActivation,\n        notifications,",
            native,
        )
        self.assertIn(
            "networkStatus,\n        null,\n        appActivation,\n        notifications,",
            native,
        )

    def test_visible_product_name_remains_ajustes(self):
        app = APP.read_text(encoding="utf-8")
        controls = SETTINGS.read_text(encoding="utf-8")
        sections_owner = SETTINGS_SECTIONS_OWNER.read_text(encoding="utf-8")
        settings_i18n = SETTINGS_I18N.read_text(encoding="utf-8")
        self.assertIn('title: "Ajustes"', app)
        self.assertIn('label: "Ajustes"', app)
        self.assertIn('monogram: "AJ"', app)
        self.assertIn('t("settings.eyebrow")', controls)
        self.assertIn('"settings.eyebrow": "Ajustes"', settings_i18n)
        self.assertNotIn('title: "Configurações"', app)


if __name__ == "__main__":
    unittest.main()
