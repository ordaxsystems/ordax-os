from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SURFACE = ROOT / "system" / "surface" / "ui"
APPS = ROOT / "system" / "apps"
SYSTEM_UI = ROOT / "system" / "services" / "system-ui"
PREFERENCES = ROOT / "system" / "services" / "preferences"
APP_CATALOG = APPS / "catalog.mjs"
APP_CONTRACT = ROOT / "system" / "contracts" / "first-party-app.mjs"
APP_OWNERS = {
    "settings": SYSTEM_UI / "settings" / "app.mjs",
    "account": SYSTEM_UI / "account" / "app.mjs",
    "system": SYSTEM_UI / "system" / "app.mjs",
}
APPEARANCE = PREFERENCES / "appearance.mjs"
ACCESSIBILITY = PREFERENCES / "accessibility.mjs"
PREFERENCE_CATALOG = PREFERENCES / "catalog.mjs"
PREFERENCE_STORE_CONTRACT = ROOT / "system" / "contracts" / "preference-store.mjs"
SYNC_RUNTIME_CONTRACT = ROOT / "system" / "contracts" / "sync-runtime.mjs"
SYNC_STATE_STORE_CONTRACT = ROOT / "system" / "contracts" / "sync-state-store.mjs"
WORKSPACE_METADATA_CONTRACT = ROOT / "system" / "contracts" / "workspace-metadata-source.mjs"
WORKSPACE_METADATA_SERVICE = ROOT / "system" / "services" / "sync" / "workspace-metadata.mjs"
WEB_SYNC_STATE_ADAPTER = ROOT / "system" / "adapters" / "web" / "sync-state.mjs"
NATIVE_SYNC_STATE_ADAPTER = ROOT / "system" / "adapters" / "native" / "sync-state.mjs"
PREFERENCE_SYNC_SERVICE = ROOT / "system" / "services" / "sync" / "preference-runtime.mjs"
IDENTITY_SESSION_CONTRACT = ROOT / "system" / "contracts" / "identity-session.mjs"
IDENTITY_ACTIONS_CONTRACT = ROOT / "system" / "contracts" / "identity-actions.mjs"
ACCOUNT_LOCALIZATION_CATALOG = ROOT / "system" / "services" / "i18n" / "catalog" / "account.mjs"
POWER_ACTIONS_CONTRACT = ROOT / "system" / "contracts" / "power-actions.mjs"
APP_ACTIVATION_CONTRACT = ROOT / "system" / "contracts" / "app-activation.mjs"
APP_ACTIVATION_SERVICE = ROOT / "system" / "services" / "apps" / "activation.mjs"
COMPONENT_MANIFEST_CONTRACT = ROOT / "system" / "contracts" / "component-manifest.mjs"
COMPONENT_STATE_CONTRACT = ROOT / "system" / "contracts" / "component-state-store.mjs"
COMPONENT_MANAGER_CONTRACT = ROOT / "system" / "contracts" / "component-manager.mjs"
COMPONENT_CATALOG = ROOT / "system" / "apps" / "component-catalog.mjs"
COMPONENT_MANAGER = ROOT / "system" / "services" / "components" / "manager.mjs"
NATIVE_COMPONENT_STATE = ROOT / "system" / "adapters" / "native" / "component-state.mjs"
COMPOSITION = ROOT / "system" / "composition" / "web"
NATIVE_COMPOSITION = ROOT / "system" / "composition" / "native"
WEB_ADAPTER = ROOT / "system" / "adapters" / "web" / "runtime.mjs"
WEB_PREFERENCE_ADAPTER = ROOT / "system" / "adapters" / "web" / "preferences.mjs"
WEB_IDENTITY_ADAPTER = ROOT / "system" / "adapters" / "web" / "identity.mjs"
WEB_IDENTITY_ACTIONS_ADAPTER = ROOT / "system" / "adapters" / "web" / "identity-actions.mjs"
NATIVE_POWER_ADAPTER = ROOT / "system" / "adapters" / "native" / "power-actions.mjs"
NATIVE_SURFACE_HEARTBEAT_ADAPTER = ROOT / "system" / "adapters" / "native" / "surface-heartbeat.mjs"
POWER_CONTROLS = SURFACE / "power-controls.mjs"
UPDATE_CONTROLS = SURFACE / "update-controls.mjs"
UPDATE_PRESENTATION = ROOT / "system" / "services" / "update" / "presentation.mjs"
DESKTOP_SHELL = SURFACE / "desktop-shell.mjs"
SURFACE_LOCALIZATION = ROOT / "system" / "services" / "i18n" / "surface.mjs"
SURFACE_LIFECYCLE = ROOT / "system" / "contracts" / "surface-render-lifecycle.mjs"



INTERNET_BROWSER_CONTROLS = APPS / "internet" / "ui" / "browser-controls.mjs"
INTERNET_BROWSER_SHORTCUTS = APPS / "internet" / "ui" / "browser-shortcuts.mjs"
SYSTEM_OVERVIEW_CONTROLS = SURFACE / "system-overview-controls.mjs"
ACCOUNT_OVERVIEW_CONTROLS = SURFACE / "account-overview-controls.mjs"
SETTINGS_OVERVIEW_CONTROLS = SURFACE / "settings-overview-controls.mjs"
SETTINGS_SECTIONS_OWNER = ROOT / "system" / "services" / "surface" / "settings-sections.mjs"
SETTINGS_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "settings.mjs"
SYSTEM_TRAY_QUICK_PANELS = SURFACE / "system-tray-quick-panels.mjs"
NETWORK_QUICK_PANEL = SURFACE / "network-quick-panel.mjs"
NETWORK_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "network.mjs"
POWER_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "power.mjs"
BATTERY_QUICK_PANEL = SURFACE / "battery-quick-panel.mjs"
HOST_CONTRACT = ROOT / "system" / "contracts" / "surface-host.mjs"
WEB_WORKFLOW = ROOT / ".github" / "workflows" / "surface-web-candidate.yml"
BROWSER_SMOKE = ROOT / "tools" / "surface-native" / "browser-smoke.mjs"
NATIVE_INDEX = NATIVE_COMPOSITION / "index.html"


class SurfaceUiContractTests(unittest.TestCase):
    def test_desktop_clock_reuses_regional_formatters(self):
        source = DESKTOP_SHELL.read_text(encoding="utf-8")
        section = source.split("export function mountDesktopClock(", 1)[1]
        self.assertIn("const nextKey = JSON.stringify([locale, timeZone]);", section)
        self.assertIn("if (nextKey !== formattingKey)", section)
        # Every formatter is built inside the cache block, so a clock tick allocates none.
        cache_block = section.split("if (nextKey !== formattingKey)", 1)[1].split("formattingKey = nextKey;", 1)[0]
        self.assertGreaterEqual(cache_block.count("new Intl.DateTimeFormat("), 2)
        self.assertEqual(
            section.count("new Intl.DateTimeFormat("),
            cache_block.count("new Intl.DateTimeFormat("),
        )
        self.assertIn("timeFormatter.format(now)", section)
        self.assertIn("dateFormatter.format(now)", section)
        self.assertIn("preferencePort?.subscribe(render)", section)
        self.assertIn("createVisibilityPoll({", section)
        self.assertIn("poll.destroy()", section)
        self.assertIn("60_000 - (Date.now() % 60_000)", section)

    def test_native_browser_smoke_loads_central_home_styles(self):
        # The Central home concept ships its layout in central.css, loaded
        # last by the native composition so it wins the cascade over
        # identity.css. The browser proof must load the same sheet in the
        # same trailing position, or it keeps proving the pre-Central layout.
        native_html = NATIVE_INDEX.read_text(encoding="utf-8")
        self.assertLess(native_html.index("identity.css"), native_html.index("central.css"))
        smoke = BROWSER_SMOKE.read_text(encoding="utf-8")
        # The proof derives its cascade from the composition index
        # (eager + deferred sheets, in order); a hardcoded CSS_FILES
        # copy drifted to 16 of the 30 shipped sheets.
        self.assertIn("nativeStylesheetPaths(bundleDir)", smoke)
        self.assertNotIn("const CSS_FILES = [", smoke)
        hrefs = [line for line in native_html.splitlines() if '.css"' in line]
        self.assertIn("central.css", hrefs[-2])
        self.assertIn("ring-look.css", hrefs[-1])
        # central.css references the wallpaper JPEG, and the proof inlines
        # CSS url() assets as data URIs, so JPEG must be a supported type.
        self.assertIn("image/jpeg", smoke)
        self.assertIn("'.jpg'", smoke)

    def test_optional_system_data_reads_require_visible_relevant_section(self):
        source = SYSTEM_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        self.assertIn("const refreshVisibleSection = () => {", source)
        self.assertIn("findSlot()?.closest(SYSTEM_WINDOW_SELECTOR)", source)
        self.assertIn('windowNode.dataset.active !== "true"', source)
        self.assertIn("windowNode.hidden", source)
        self.assertIn("let metricsPrimed = false", source)
        self.assertIn("let historyPrimed = false", source)
        self.assertIn("let recoveryPrimed = false", source)
        self.assertIn('["overview", "storage", "diagnostics", "about"].includes(activeSection)', source)
        self.assertIn('if (activeSection === "updates")', source)
        self.assertIn("historyPrimed = false;\n      refreshVisibleSection();", source)
        tail = source.split("const unsubscribeUpdate = updatePort?.subscribe(", 1)[1]
        self.assertIn("refreshVisibleSection();", tail)
        self.assertNotIn("if (metricsPort) void refreshMetrics();", tail)
        self.assertNotIn("if (historyPort) void refreshHistory();", tail)
        self.assertNotIn("if (recoveryPort) void refreshRecovery();", tail)
        self.assertIn("void refreshMetrics();", source)
        self.assertIn("void refreshHistory();", source)
        self.assertIn("void refreshRecovery();", source)

    def test_keyboard_layout_read_waits_for_visible_regional_settings(self):
        source = SETTINGS_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        self.assertIn("let keyboardLayoutWasVisible = false", source)
        self.assertNotIn("keyboardLayoutPrimed", source)
        self.assertIn("const refreshVisibleKeyboardLayout = () => {", source)
        self.assertIn("findSlot()?.closest(SETTINGS_WINDOW_SELECTOR)", source)
        self.assertIn('activeSection === "regional"', source)
        self.assertIn("windowNode.hidden", source)
        self.assertIn('windowNode.dataset.active === "true"', source)
        self.assertIn("const arrived = visible && !keyboardLayoutWasVisible", source)
        self.assertIn("void refreshKeyboardLayout();", source)
        self.assertIn("refreshVisibleKeyboardLayout();", source)
        self.assertNotIn("if (keyboardLayoutPort) void refreshKeyboardLayout();", source)
        self.assertIn("keyboardLayoutPort.configure(layoutId)", source)

    def test_visual_surface_app_preference_and_store_sources_exist(self):
        for path in (
            SURFACE / "surface.mjs",
            SURFACE / "surface-state.mjs",
            DESKTOP_SHELL,
            SURFACE_LOCALIZATION,
            SURFACE_LIFECYCLE,
            SYSTEM_OVERVIEW_CONTROLS,
            ACCOUNT_OVERVIEW_CONTROLS,
            SETTINGS_OVERVIEW_CONTROLS,
            SYSTEM_TRAY_QUICK_PANELS,
            NETWORK_QUICK_PANEL,
            SURFACE / "tokens.css",
            SURFACE / "surface.css",
                        SURFACE / "system.css",
            SURFACE / "account.css",
            SURFACE / "settings.css",
            POWER_CONTROLS,
            APP_CATALOG,
            APP_CONTRACT,
            *APP_OWNERS.values(),
            APPEARANCE,
            ACCESSIBILITY,
            PREFERENCE_CATALOG,
            PREFERENCE_STORE_CONTRACT,
            SYNC_RUNTIME_CONTRACT,
            SYNC_STATE_STORE_CONTRACT,
            WORKSPACE_METADATA_CONTRACT,
            PREFERENCE_SYNC_SERVICE,
            WORKSPACE_METADATA_SERVICE,
            WEB_SYNC_STATE_ADAPTER,
            NATIVE_SYNC_STATE_ADAPTER,
            IDENTITY_SESSION_CONTRACT,
            IDENTITY_ACTIONS_CONTRACT,
            POWER_ACTIONS_CONTRACT,
            APP_ACTIVATION_CONTRACT,
            APP_ACTIVATION_SERVICE,
            COMPONENT_MANIFEST_CONTRACT,
            COMPONENT_STATE_CONTRACT,
            COMPONENT_MANAGER_CONTRACT,
            COMPONENT_CATALOG,
            COMPONENT_MANAGER,
            NATIVE_COMPONENT_STATE,
            COMPOSITION / "index.html",
            COMPOSITION / "main.tsx",
            NATIVE_COMPOSITION / "index.html",
            NATIVE_COMPOSITION / "main.mjs",
            WEB_ADAPTER,
            WEB_PREFERENCE_ADAPTER,
            WEB_IDENTITY_ADAPTER,
            WEB_IDENTITY_ACTIONS_ADAPTER,
            NATIVE_POWER_ADAPTER,
            NATIVE_SURFACE_HEARTBEAT_ADAPTER,
            HOST_CONTRACT,
        ):
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 0, path)

    def test_shared_surface_never_imports_concrete_adapter(self):
        for path in SURFACE.rglob("*.mjs"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("adapters/", text, path)
            self.assertNotIn("navigator.", text, path)
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        power = POWER_CONTROLS.read_text(encoding="utf-8")
        self.assertIn("contracts/surface-host.mjs", surface)
        self.assertIn("contracts/preference-store.mjs", surface)
        self.assertIn("contracts/preference-runtime.mjs", surface)
        self.assertIn("PREFERENCE_RUNTIME_SCHEMA", surface)
        self.assertIn("preferences,", surface)
        self.assertNotIn("contracts/identity-session.mjs", surface)
        self.assertNotIn("contracts/identity-actions.mjs", surface)
        self.assertIn("contracts/app-activation.mjs", surface)
        self.assertIn("../../apps/runtime-catalog.mjs", surface)
        self.assertIn("assertAppRuntimeCatalog(appCatalog)", surface)
        self.assertIn("../../services/preferences/color-palette.mjs", surface)
        self.assertIn("resolveColorAppearance(state.preferences)", surface)
        palette = (PREFERENCES / "color-palette.mjs").read_text(encoding="utf-8")
        self.assertIn("from './appearance.mjs'", palette)
        self.assertIn("../../services/preferences/accessibility.mjs", surface)
        self.assertIn("./desktop-shell.mjs", surface)
        self.assertIn("contracts/surface-render-lifecycle.mjs", surface)
        self.assertIn("SURFACE_RENDER_LIFECYCLE_SCHEMA", surface)
        self.assertIn("subscribeRender(listener)", surface)
        self.assertIn("../../contracts/power-actions.mjs", power)

    def test_surface_owns_context_menu_boundary_instead_of_browser_chrome(self):
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        self.assertIn('const onContextMenu = (event) => {', surface)
        self.assertIn('event.preventDefault();', surface)
        self.assertIn('root.addEventListener("contextmenu", onContextMenu)', surface)
        self.assertIn('root.removeEventListener("contextmenu", onContextMenu)', surface)
        for browser_action in ("Back", "Forward", "Stop", "Reload"):
            self.assertNotIn(browser_action, surface)

    def test_shared_extensions_use_explicit_surface_render_lifecycle(self):
        lifecycle = SURFACE_LIFECYCLE.read_text(encoding="utf-8")
        self.assertIn('ordax.surface-render-lifecycle/5', lifecycle)
        self.assertIn("assertSurfaceRenderLifecycle", lifecycle)
        self.assertIn("getAppTarget", lifecycle)
        self.assertIn("setAppTarget", lifecycle)
        self.assertIn("assertLocalizationPort", lifecycle)
        self.assertIn("value.localization", lifecycle)
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        self.assertIn("getAppTarget(appId)", surface)
        self.assertIn("setAppTarget(appId, target)", surface)
        self.assertIn('type: "app.target"', surface)
        for path in (SYSTEM_OVERVIEW_CONTROLS, ACCOUNT_OVERVIEW_CONTROLS, SETTINGS_OVERVIEW_CONTROLS):
            text = path.read_text(encoding="utf-8")
            self.assertIn("contracts/surface-render-lifecycle.mjs", text, path)
            self.assertIn("assertSurfaceRenderLifecycle", text, path)
            self.assertIn("subscribeRender", text, path)
            self.assertNotIn("MutationObserver", text, path)
        self.assertFalse(INTERNET_BROWSER_CONTROLS.exists())
        self.assertFalse(INTERNET_BROWSER_SHORTCUTS.exists())

    def test_first_party_apps_have_independent_owners_and_thin_catalog(self):
        catalog = APP_CATALOG.read_text(encoding="utf-8")
        self.assertIn("../contracts/first-party-app.mjs", catalog)
        self.assertFalse((APPS / "app-contract.mjs").exists(), "obsolete app contract must not return")
        for app_id, path in APP_OWNERS.items():
            owner = path.read_text(encoding="utf-8")
            self.assertIn(f'id: "{app_id}"', owner)
            self.assertIn("defineFirstPartyApp", owner)
            self.assertIn("component:", owner)
            if app_id in {"files"}:
                self.assertIn("./component.mjs", owner)
            else:
                self.assertIn("../../components/manifests/apps.mjs", owner)
            source_import = f'../services/system-ui/{app_id}/app.mjs'
            self.assertIn(source_import, catalog)
        self.assertNotIn('./network/app.mjs', catalog)
        self.assertFalse((APPS / "network").exists())
        self.assertIn("listFirstPartyApps", catalog)
        self.assertIn("getFirstPartyApp", catalog)
        self.assertLess(len(catalog.splitlines()), 40, "catalog should stay composition-only")

    def test_app_contract_is_capability_preference_and_extension_driven(self):
        text = APP_CONTRACT.read_text(encoding="utf-8")
        self.assertIn("requiredCapabilities", text)
        self.assertIn("isAppAvailable", text)
        self.assertIn("every((capabilityId)", text)
        self.assertIn('"preference-choice"', text)
        self.assertIn('"extension"', text)
        self.assertIn("extensionId", text)
        self.assertIn("preferenceId", text)
        self.assertIn("PANEL_KINDS", text)
        self.assertNotIn('"identity-session"', text)
        self.assertNotIn('"identity-actions"', text)

    def test_assistant_external_source_never_implies_native_installation(self):
        import json
        policy = json.loads(
            (ROOT / "docs/contracts/runtime-component-package.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            policy["canonical_package_source_repository_by_component"].get("assistant"),
            "ordaxsystems/ordax-apps",
        )
        self.assertNotIn("assistant", policy["prelaunch_remove_first_pending"])
        self.assertNotIn("assistant", policy["canonical_external_source_repository_by_component"])
        self.assertFalse(policy["slot_activation_available"])
        self.assertFalse((APPS / "assistant").exists())
        self.assertFalse((ROOT / "system/services/i18n/catalog/assistant.mjs").exists())
        self.assertNotIn('./assistant/app.mjs', APP_CATALOG.read_text(encoding="utf-8"))
        self.assertNotIn('assistantComponent', COMPONENT_CATALOG.read_text(encoding="utf-8"))
        native = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        self.assertNotIn('import("../../apps/assistant/runtime.mjs")', native)
        self.assertNotIn('componentId: "assistant"', native)
        self.assertNotIn('assistantMemoryCapture', native)
        self.assertNotIn('railButton("assistant"', DESKTOP_SHELL.read_text(encoding="utf-8"))
        self.assertNotIn('ASSISTANT_SOURCE_MESSAGES', SURFACE_LOCALIZATION.read_text(encoding="utf-8"))
        # The only packaged Aura source is in Apps; the OS broker may read
        # its exact verified current slot. Pending probation uses only synthetic
        # context, not live Identity/Space/model ports or activation authority.
        self.assertIn("assistant", policy["native_loopback_broker_supported_components"])
        self.assertTrue(policy["native_loopback_broker_read_only"])
        self.assertTrue(policy["native_loopback_broker_requires_component_trust"])
        self.assertTrue(policy["runtime_file_read_revalidates_slot_and_hash"])
        self.assertIn("assistant", policy["native_loopback_broker_health_mutation_components"])
        self.assertIn("assistant", policy["runtime_health_bridge_supported_components"])
        self.assertEqual(policy["runtime_health_bridge_probe_mode_by_component"]["assistant"], "mount-contract")
        self.assertNotIn("assistant", policy["native_pending_decision_supported_components"])
        self.assertFalse(policy["canonical_component_trust_anchor_pinned"])
        self.assertFalse(policy["pending_health_promotion_available"])
        self.assertFalse(policy["publish_allowed"])


    def test_browser_engine_stays_in_platform_without_bundled_internet_app(self):
        native = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        web = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")
        for source in (INTERNET_BROWSER_CONTROLS, INTERNET_BROWSER_SHORTCUTS,
                       APPS / "internet" / "runtime.mjs", APPS / "internet" / "internet.css"):
            self.assertFalse(source.exists(), "Internet app source must be external")
        self.assertIn("createNativeBrowserSession", native)
        self.assertNotIn('componentId: "internet"', native)
        self.assertNotIn('import("../../apps/internet/runtime.mjs")', native)
        self.assertNotIn('from "../../surface/ui/internet-browser-controls.mjs"', native)
        self.assertNotIn('from "../../surface/ui/internet-browser-controls.mjs"', web)

    def test_system_uses_formal_shared_overview_extension(self):
        system = APP_OWNERS["system"].read_text(encoding="utf-8")
        overview = SYSTEM_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        css = (SURFACE / "system.css").read_text(encoding="utf-8")
        web_html = (COMPOSITION / "index.html").read_text(encoding="utf-8")
        native_html = (NATIVE_COMPOSITION / "index.html").read_text(encoding="utf-8")
        self.assertIn('kind: "extension"', system)
        self.assertIn('extensionId: "system-overview"', system)
        self.assertIn('SYSTEM_EXTENSION_SELECTOR', overview)
        self.assertIn("assertSurfaceHost", overview)
        self.assertIn("assertUpdateStatusPort", overview)
        self.assertIn("assertUpdateHistoryPort", overview)
        self.assertIn("assertSystemMetricsPort", overview)
        self.assertIn('t("system.page.releases")', overview)
        self.assertIn('t("system.about.delivery.unavailable")', overview)
        self.assertIn("assertComponentManager", overview)
        self.assertIn("validateComponentManagerSnapshot", overview)
        self.assertIn('t("system.components.scope.title")', overview)
        self.assertIn('"system.components.channel.systemBundle"', overview)
        self.assertIn('"system.components.channel.independent"', overview)
        self.assertIn('"system.components.channel.developmentGit"', overview)
        self.assertIn("services/update/presentation.mjs", overview)
        self.assertIn("createSectionPage(", overview)
        self.assertIn("../../surface/ui/system.css", native_html)

    def test_settings_uses_live_preference_runtime_and_shared_overview(self):
        settings = APP_OWNERS["settings"].read_text(encoding="utf-8")
        overview = SETTINGS_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        sections_owner = SETTINGS_SECTIONS_OWNER.read_text(encoding="utf-8")
        settings_i18n = SETTINGS_I18N.read_text(encoding="utf-8")
        appearance = APPEARANCE.read_text(encoding="utf-8")
        accessibility = ACCESSIBILITY.read_text(encoding="utf-8")
        preferences = PREFERENCE_CATALOG.read_text(encoding="utf-8")
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        css = (SURFACE / "settings.css").read_text(encoding="utf-8")
        web_main = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")
        native_main = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        self.assertIn('kind: "extension"', settings)
        self.assertIn('extensionId: "settings-overview"', settings)
        self.assertIn("contracts/app-activation.mjs", overview)
        self.assertIn("contracts/preference-runtime.mjs", overview)
        self.assertIn("contracts/network-management.mjs", overview)
        self.assertIn("assertPreferenceRuntimePort", overview)
        self.assertIn("assertNetworkManagementPort", overview)
        self.assertIn("listPreferenceDefinitions", overview)
        self.assertIn("createSectionPage(", overview)
        self.assertIn('id: "appearance"', sections_owner)
        self.assertIn('id: "accessibility"', sections_owner)
        self.assertIn('id: "network"', sections_owner)
        self.assertIn("definition.sectionId !== sectionId", overview)
        self.assertIn("validSettingsSection", overview)
        self.assertNotIn("CAPABILITY_LABELS", overview)
        self.assertNotIn("Capacidades disponíveis", overview)
        self.assertIn('"network.quick.action.scan"', overview)
        self.assertIn('"network.quick.action.connect"', overview)
        self.assertIn('"network.quick.action.disconnect"', overview)
        self.assertIn('"settings.network.action.forget"', overview)
        self.assertIn('"network.quick.action.reconnect"', overview)
        self.assertIn('type: "password"', overview)
        self.assertIn('input.value = ""', overview)
        self.assertIn("shouldSubmitTextInputOnEnter(event)", overview)
        self.assertIn('event.key === "Escape"', overview)
        self.assertIn('"appearance.theme"', appearance)
        self.assertIn('defaultValue: "light"', appearance)
        self.assertIn('value: "dark"', appearance)
        self.assertIn('"accessibility.contrast"', accessibility)
        self.assertIn('"accessibility.motion"', accessibility)
        self.assertIn('value: "high"', accessibility)
        self.assertIn('value: "reduced"', accessibility)
        self.assertIn('"./accessibility.mjs"', preferences)
        self.assertIn("createPreferenceSnapshot", preferences)
        self.assertIn("setPreferenceValue", preferences)
        self.assertIn("PREFERENCE_RUNTIME_SCHEMA", surface)
        self.assertIn("dataset.ordaxContrast", surface)
        self.assertIn("dataset.ordaxMotion", surface)
        self.assertIn("surface.preferences", native_main)
        self.assertIn("networkManagement,", native_main)
        self.assertIn("createPreferenceSyncRuntime", native_main)
        self.assertIn("preferenceSync", native_main)
        self.assertIn("createNativeSyncStateStore", native_main)
        self.assertIn("syncStateStore", native_main)
        self.assertIn("createWorkspaceMetadataBridge", native_main)
        self.assertIn("workspaceMetadata.store", native_main)
        self.assertIn("workspaceMetadata.source", native_main)
        self.assertNotIn("localStorage", overview)
        self.assertNotIn("/__ordax/native/preferences", overview)
        self.assertNotIn("/__ordax/native/network-management", overview)
        self.assertNotIn("localStorage", overview)

    def test_account_uses_formal_shared_overview_and_neutral_identity_ports(self):
        account = APP_OWNERS["account"].read_text(encoding="utf-8")
        overview = ACCOUNT_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        session_contract = IDENTITY_SESSION_CONTRACT.read_text(encoding="utf-8")
        actions_contract = IDENTITY_ACTIONS_CONTRACT.read_text(encoding="utf-8")
        session_adapter = WEB_IDENTITY_ADAPTER.read_text(encoding="utf-8")
        actions_adapter = WEB_IDENTITY_ACTIONS_ADAPTER.read_text(encoding="utf-8")
        css = (SURFACE / "account.css").read_text(encoding="utf-8")
        web_html = (COMPOSITION / "index.html").read_text(encoding="utf-8")
        native_html = (NATIVE_COMPOSITION / "index.html").read_text(encoding="utf-8")

        self.assertIn('kind: "extension"', account)
        self.assertIn('extensionId: "account-overview"', account)
        self.assertIn("contracts/app-activation.mjs", overview)
        self.assertIn("contracts/identity-session.mjs", overview)
        self.assertIn("contracts/identity-actions.mjs", overview)
        self.assertNotIn("contracts/surface-host.mjs", overview)
        self.assertNotIn("services/sync/runtime.mjs", overview)
        self.assertIn("contracts/sync-runtime.mjs", overview)
        self.assertIn("assertSyncRuntimePort", overview)
        self.assertIn('id: "overview"', overview)
        self.assertIn('id: "sync"', overview)
        self.assertIn("validAccountSection", overview)
        self.assertIn("pendingMutationCount", overview)
        self.assertIn("queuePersistence", overview)
        self.assertIn("contracts/workspace-metadata-source.mjs", overview)
        self.assertIn("assertWorkspaceMetadataSource", overview)
        self.assertIn("lifecycle.localization", overview)
        self.assertIn('t("account.card.workspace")', overview)
        self.assertIn('"account.card.queueDurable.detail" : "account.card.queueSession.detail"', overview)
        self.assertIn('t(`account.section.${activeSection}.title`)', overview)
        account_catalog = ACCOUNT_LOCALIZATION_CATALOG.read_text(encoding="utf-8")
        self.assertIn('"account.card.workspace": "Áreas e apps"', account_catalog)
        self.assertIn(
            "o tamanho e o lugar das janelas ficam aqui",
            account_catalog,
        )
        self.assertIn("Continuam aqui mesmo depois de reiniciar", account_catalog)
        self.assertIn("Isso não quer dizer que foi para a nuvem", account_catalog)
        self.assertNotIn('"Sincronização segura"', overview)
        self.assertNotIn('"Ativa"', overview)
        self.assertIn("createSectionPage(", overview)
        self.assertIn("ordax.identity-session/1", session_contract)
        self.assertIn("ordax.identity-actions/1", actions_contract)
        self.assertIn('state: "unavailable"', session_adapter)
        self.assertIn('SESSION_ENDPOINT = "/auth/session"', session_adapter)
        self.assertIn("actionsForSession", actions_adapter)
        self.assertIn("registrationPolicy", actions_adapter)
        self.assertIn("refreshRegistration", actions_adapter)
        self.assertIn('windowRef.fetch("/auth/logout"', actions_adapter)
        self.assertIn("registrationPolicy", overview)
        self.assertIn("registrationLegalAccepted", overview)
        self.assertIn("data-account-registration-legal-acceptance", overview)
        self.assertIn('legalLink(registrationPolicy.privacy, "account.registration.legal.privacy")', overview)
        self.assertIn('legalLink(registrationPolicy.terms, "account.registration.legal.terms")', overview)
        self.assertIn("../../surface/ui/account.css", native_html)
        self.assertNotIn("adapters/native", overview)
        self.assertNotIn("adapters/web", overview)
        self.assertNotIn("surface/ui", session_adapter)
        self.assertNotIn("surface/ui", actions_adapter)

    def test_native_power_controls_are_shared_and_capability_driven(self):
        contract = POWER_ACTIONS_CONTRACT.read_text(encoding="utf-8")
        controls = POWER_CONTROLS.read_text(encoding="utf-8")
        shell = DESKTOP_SHELL.read_text(encoding="utf-8")
        adapter = NATIVE_POWER_ADAPTER.read_text(encoding="utf-8")
        native_main = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        native_html = (NATIVE_COMPOSITION / "index.html").read_text(encoding="utf-8")
        web_main = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")

        self.assertIn("ordax.power-actions/1", contract)
        self.assertIn('"restart"', contract)
        self.assertIn('"shutdown"', contract)
        self.assertIn("assertPowerActionsPort", controls)
        self.assertIn('"power.controls.restart.confirm"', controls)
        self.assertIn('"power.controls.shutdown.confirm"', controls)
        self.assertIn("dataset.powerAction", controls)
        self.assertIn("[data-power-slot]", controls)
        self.assertIn("POWER_ACTION_SETTLE_MS = 30000", controls)
        self.assertNotIn("}, 5000);", controls)
        self.assertIn("data-power-slot", shell)
        self.assertIn("createNativePowerActions", native_main)
        self.assertIn("../../surface/ui/surface.mjs", native_main)
        self.assertIn("../../surface/ui/power-controls.mjs", native_main)
        self.assertIn("../../surface/ui/tokens.css", native_html)
        self.assertIn("../../surface/ui/surface.css", native_html)
        self.assertNotIn("<style", native_html.lower())
        self.assertIn("contracts/power-actions.mjs", adapter)
        self.assertIn("contracts/surface-render-lifecycle.mjs", controls)
        self.assertIn("assertSurfaceRenderLifecycle", controls)
        self.assertIn("localization.subscribe", controls)
        self.assertIn("mountPowerControls(root, powerActions, surface, updateWatcher)", native_main)
        self.assertIn('from "./session-read.mjs"', adapter)
        self.assertIn("/__ordax/native/session", (ROOT / "system/adapters/native/session-read.mjs").read_text(encoding="utf-8"))
        self.assertIn("/__ordax/native/power", adapter)
        self.assertNotIn("surface/ui", adapter)
        self.assertNotIn("innerHTML", adapter)
        self.assertNotIn("adapters/native", web_main)
        self.assertNotIn("power-actions", web_main)

    def test_native_composition_reports_rendered_surface_liveness_locally(self):
        adapter = NATIVE_SURFACE_HEARTBEAT_ADAPTER.read_text(encoding="utf-8")
        native_main = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        self.assertIn('/__ordax/native/surface-heartbeat', adapter)
        self.assertIn("nativeSurfaceSourceSha", adapter)
        self.assertIn("new URL(windowRef.location.href)", adapter)
        self.assertIn("createNativeSurfaceHeartbeat", native_main)
        self.assertIn("surfaceHeartbeat.dispose()", native_main)
        self.assertNotIn("http://", adapter)
        self.assertNotIn("https://", adapter)

    def test_update_center_distinguishes_git_head_from_surface_runtime(self):
        controls = UPDATE_CONTROLS.read_text(encoding="utf-8")
        overview = SYSTEM_OVERVIEW_CONTROLS.read_text(encoding="utf-8")
        presentation = UPDATE_PRESENTATION.read_text(encoding="utf-8")
        contract = (ROOT / "system" / "contracts" / "update-status.mjs").read_text(encoding="utf-8")
        self.assertIn("runtimeSurfaceSha", contract)
        self.assertIn("updateSnapshot.runtimeSurfaceSha", overview)
        self.assertIn('t("system.overview.delivery.number"', overview)
        self.assertIn("America/Bahia", overview)
        self.assertIn('add("runtimeSurface", updateSnapshot.runtimeSurfaceSha', overview)
        self.assertIn('target: "updates"', controls)

    def test_shared_preference_path_has_no_platform_storage_shortcut(self):
        paths = [
            APPEARANCE,
            PREFERENCE_CATALOG,
            APP_OWNERS["settings"],
            SURFACE / "surface-state.mjs",
            SURFACE / "surface.mjs",
            PREFERENCE_STORE_CONTRACT,
        ]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for forbidden in (
                "localStorage",
                "sessionStorage",
                "navigator.",
                "adapters/web",
                "adapters/mobile",
                "adapters/desktop",
                "adapters/native",
            ):
                self.assertNotIn(forbidden, text, path)

    def test_web_preference_adapter_owns_browser_storage(self):
        adapter = WEB_PREFERENCE_ADAPTER.read_text(encoding="utf-8")
        contract = PREFERENCE_STORE_CONTRACT.read_text(encoding="utf-8")
        composition = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        # Browser storage capability belongs to one Web helper. Preference
        # semantics and key remain owned by the preference adapter.
        storage_owner = (ROOT / "system/adapters/web/local-storage.mjs").read_text(encoding="utf-8")
        self.assertIn("windowRef?.localStorage", storage_owner)
        self.assertIn("resolveWebLocalStorage", adapter)
        self.assertNotIn("localStorage", adapter)
        for name in ("preferences", "workspace", "memory", "sync-state", "sync-checkpoint"):
            state_adapter = (ROOT / f"system/adapters/web/{name}.mjs").read_text(encoding="utf-8")
            self.assertIn("resolveWebLocalStorage", state_adapter)
            self.assertNotIn("function resolveStorage(", state_adapter)
        self.assertIn("contracts/preference-store.mjs", adapter)
        self.assertIn('"ordax.preferences.v1"', adapter)
        self.assertIn("ordax.preference-store/1", contract)
        self.assertIn("assertPreferenceStore", surface)
        self.assertIn("preferencePersistence.save(state.preferences)", surface)
        self.assertIn("createPreferencePersistence(store)", surface)
        self.assertNotIn("store.save(state.preferences)", surface)

    def test_app_source_is_platform_neutral(self):
        for path in APPS.rglob("*.mjs"):
            text = path.read_text(encoding="utf-8")
            for forbidden in (
                "adapters/web",
                "adapters/mobile",
                "adapters/desktop",
                "adapters/native",
                "navigator.",
                "window.",
            ):
                self.assertNotIn(forbidden, text, path)

    def test_workspace_state_has_window_and_preference_lifecycle(self):
        text = (SURFACE / "surface-state.mjs").read_text(encoding="utf-8")
        for action in (
            'case "app.launch"',
            'case "window.focus"',
            'case "window.minimize"',
            'case "window.maximize"',
            'case "window.close"',
            'case "workspace.show-desktop"',
            'case "preference.set"',
        ):
            self.assertIn(action, text)
        self.assertIn("appCatalog.isAvailable(app, state.capabilityIds)", text)
        self.assertIn("assertAppRuntimeCatalog(appCatalog)", text)
        self.assertIn("recoverPreferenceSnapshot", text)
        self.assertIn("setPreferenceValue", text)
        self.assertNotIn("platform", text.lower())
        self.assertNotIn("navigator.", text)

    def test_web_composition_wires_surface_without_duplicate_account_or_runtime(self):
        main = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")
        html = (COMPOSITION / "index.html").read_text(encoding="utf-8")
        self.assertIn("../../surface/workspace/components/central/central", main)
        self.assertIn("RouterProvider", main)
        self.assertIn("StoreCatalogProvider", main)
        self.assertIn("createUnavailableAppStoreCatalogPort", main)
        self.assertRegex(main, r"<Central(?:\s|/>)")
        self.assertNotIn("WebShell", main)
        self.assertIn("../../surface/ui/tokens.css", main)
        self.assertIn("../../surface/ui/boot-screen.css", main)
        self.assertIn('src="./main.tsx"', html)
        self.assertNotIn("<style", html.lower())
        self.assertNotIn("adapters/native", main)
        self.assertNotIn("createWebIdentitySession", main)

    def test_visual_surface_has_no_remote_asset_or_runtime_dependency(self):
        roots = [SURFACE, APPS, ROOT / "system" / "components", COMPOSITION, NATIVE_COMPOSITION, PREFERENCES]
        for path in [item for root in roots for item in root.rglob("*")]:
            if not path.is_file():
                continue
            # Binary assets are discovered by the offline source graph, not decoded
            # as source code. The wallpaper is independently pinned by SHA-256.
            if path.suffix in ('.png', '.woff2'):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            # XML namespace identifiers do not request network resources.
            if path.suffix == '.svg':
                text = text.replace('xmlns="http://www.w3.org/2000/svg"', '')
            # Explicit user navigation is not a remote asset/runtime dependency.
            # Only this literal anchor assignment is allowed; imports, images,
            # fetches or any other remote URL still fail the offline boundary.
            if path == APPS / "studio" / "ui" / "workspace-controls.mjs":
                self.assertIn('chatgpt.target = "_blank"', text)
                self.assertIn('chatgpt.rel = "noopener noreferrer"', text)
                text = text.replace('chatgpt.href = "https://chatgpt.com/";', '')
                # Inline SVG construction uses an XML namespace identifier,
                # never a fetch or an external image source.
                for tag in ('svg', 'path'):
                    text = text.replace(
                        f'documentObject.createElementNS("http://www.w3.org/2000/svg", "{tag}")',
                        f'documentObject.createElementNS(SVG_NAMESPACE, "{tag}")',
                    )
            if path == SURFACE / "first-run.mjs":
                for destination in (
                    'https://ordax.com.br/termos/',
                    'https://ordax.com.br/privacidade/',
                    'https://ordax.com.br/conta/',
                ):
                    self.assertIn(destination, text)
                    text = text.replace(destination, "")
            if path == SURFACE / "browser-vault-controls.mjs":
                # Placeholder hint for the origin field, never fetched or
                # loaded as an asset. Only this exact literal is allowed;
                # any other remote URL in the file still fails below.
                # The placeholder copy now lives in the i18n catalog
                # (owner-devtools-apps-vault.mjs), not in this file.
                placeholder = '"browserVault.origin": "Site (https://exemplo.com)"'
                text = text.replace(placeholder, "")
            if path == SURFACE / "network-quick-panel.mjs":
                # Displayed LAN access address for the stick MCP (mDNS
                # ordax.local), shown as text for the owner to type on
                # another device; never fetched or loaded as an asset.
                text = text.replace('"https://ordax.local:17641"', '""')
            # The name of the SVG language, never an address to fetch.
            text = text.replace('"http://www.w3.org/2000/svg"', '""')
            self.assertNotIn("http://", text, path)
            self.assertNotIn("https://", text, path)
            self.assertNotIn("cdn.", text.lower(), path)

    def test_web_adapter_exposes_host_contract_not_shared_ui(self):
        text = WEB_ADAPTER.read_text(encoding="utf-8")
        self.assertIn("contracts/surface-host.mjs", text)
        self.assertIn('"network.https"', text)
        self.assertNotIn("surface/ui", text)
        self.assertNotIn("innerHTML", text)

    def test_desktop_identity_shell_is_shared_semantic_and_non_remote(self):
        shell = DESKTOP_SHELL.read_text(encoding="utf-8")
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        css = (SURFACE / "surface.css").read_text(encoding="utf-8")
        tokens = (SURFACE / "meridian.tokens.css").read_text(encoding="utf-8")
        meridian = (SURFACE / "meridian.css").read_text(encoding="utf-8")
        # The Node render tests assert actual controls and a single profile.
        # Here validate delegation to their shared UI owners.
        self.assertIn('from "./sidebar-layout.mjs"', shell)
        self.assertIn('from "./sidebar-account.mjs"', shell)
        self.assertIn('createSidebarMarkup(', shell)
        self.assertIn('sidebarProfileMarkup(projectSidebarAccount(', shell)
        self.assertIn("data-power-slot", shell)
        self.assertIn("data-update-slot", shell)
        self.assertIn("data-ordax-tray-clock", shell)
        self.assertIn("data-battery-tray", shell)
        self.assertIn("data-battery-icon", shell)
        self.assertIn("data-battery-label", shell)
        self.assertIn('data-quick-panel-toggle="battery"', shell)
        self.assertIn('data-quick-panel="battery"', shell)
        self.assertIn("data-connectivity-icon", shell)
        self.assertIn("ordax-network-symbol-wifi", shell)
        self.assertIn("ordax-network-symbol-ethernet", shell)
        self.assertIn('data-signal-level="0"', shell)
        self.assertIn('data-quick-panel-toggle="network"', shell)
        self.assertIn('data-quick-panel-toggle="datetime"', shell)
        self.assertIn('data-quick-panel="network"', shell)
        self.assertIn('data-quick-panel="datetime"', shell)
        self.assertNotIn('data-connectivity-tray data-launch-app="settings"', shell)
        self.assertIn("ordax-system-tray", shell)
        self.assertIn('SURFACE_TIME_ZONE = "America/Bahia"', shell)
        self.assertIn("REGIONAL_TIME_ZONE_PREFERENCE_ID", shell)
        self.assertIn("regionalSettings(preferencePort?.getSnapshot() ?? {})", shell)
        self.assertIn("timeZoneNode.textContent = timeZone", shell)
        self.assertIn("trayTimeNode.textContent = formattedTime", shell)
        self.assertIn("quickTimeNode.textContent = formattedTime", shell)
        self.assertIn("quickDateNode.textContent", shell)
        self.assertIn('const connectivityIcon = root.querySelector("[data-connectivity-icon]")', surface)
        self.assertIn("connectivityIcon.dataset.state = state.connectivity", surface)
        self.assertIn("data-launcher-query", shell)
        self.assertIn('event.key.toLocaleLowerCase() === "k"', surface)
        self.assertIn("event.ctrlKey || event.metaKey", surface)
        self.assertIn("data-launcher-toggle", shell)
        # The product mark is owned by the shared Meridian sidebar brand
        # presenter, not duplicated inside Native desktop-shell markup.
        brand = (SURFACE / "sidebar-layout.mjs").read_text(encoding="utf-8")
        self.assertIn("sidebarBrandMarkup()", shell)
        self.assertIn('class="meridian-brand-symbol"', brand)
        self.assertNotIn("ordax-home-hero", shell)
        self.assertIn("data-home-running-windows", shell)
        self.assertIn("home.quick.title", shell)
        self.assertNotIn('data-native-store-catalog-preview="home"', shell)
        self.assertIn("data-show-desktop", shell)
        self.assertIn("ordax-home-action-grid", shell)
        self.assertIn("--md-accent:#9a4f0c;", tokens)
        self.assertIn('--md-font:Inter,"Inter Fallback",system-ui,"Segoe UI","Noto Sans CJK SC", "Noto Sans CJK TC", "Noto Sans CJK JP", "Noto Sans CJK KR", "PingFang SC", "PingFang TC", "Hiragino Sans", "Microsoft YaHei", "Microsoft JhengHei", "Malgun Gothic", "Noto Sans Arabic", "Noto Naskh Arabic", "Noto Nastaliq Urdu", "Noto Sans Hebrew", "Geeza Pro", "Arial Hebrew", Tahoma, "Noto Sans", "Noto Sans Symbols 2", "Noto Sans Symbols", "Segoe UI Symbol", "Apple Symbols", "DejaVu Sans", "Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji", sans-serif;', tokens)
        self.assertIn("--ordax-accent:var(--md-accent)", meridian)
        self.assertIn("--ordax-font:var(--md-font)", meridian)
        self.assertIn(".ordax-home-panel", (SURFACE / "identity.css").read_text(encoding="utf-8"))
        self.assertIn(".ordax-rail", css)
        self.assertIn(".ordax-statusbar", css)
        self.assertIn(".ordax-wifi-arc-outer", css)
        self.assertIn(".ordax-battery-segment", css)
        self.assertIn(".ordax-battery-bolt", css)
        self.assertIn('[data-network-kind="ethernet"]', css)
        self.assertIn(".ordax-quick-panel-layer", css)
        self.assertIn(".ordax-quick-panel-datetime", css)
        self.assertIn(".ordax-quick-panel-battery", css)

    def test_system_tray_quick_panels_are_shared_accessible_and_platform_neutral(self):
        controller = SYSTEM_TRAY_QUICK_PANELS.read_text(encoding="utf-8")
        network = NETWORK_QUICK_PANEL.read_text(encoding="utf-8")
        battery = BATTERY_QUICK_PANEL.read_text(encoding="utf-8")
        shell = DESKTOP_SHELL.read_text(encoding="utf-8")
        native_main = (NATIVE_COMPOSITION / "main.mjs").read_text(encoding="utf-8")
        web_main = (COMPOSITION / "main.tsx").read_text(encoding="utf-8")

        self.assertIn("data-quick-panel-toggle", controller)
        self.assertIn('event.key === "Escape"', controller)
        self.assertIn("ordax:quick-panel-open", controller)
        self.assertIn("ordax:quick-panel-close", controller)
        self.assertIn("aria-expanded", controller)
        self.assertIn("assertNetworkManagementPort", network)
        self.assertIn("assertNetworkStatusPort", network)
        self.assertIn("assertSurfaceRenderLifecycle", network)
        self.assertIn('t("network.quick.action.scan")', network)
        self.assertIn('t("network.quick.action.connect")', network)
        self.assertIn('t("network.quick.action.disconnect")', network)
        self.assertIn('t("network.quick.action.reconnect")', network)
        self.assertIn('t("network.quick.settings")', network)
        network_i18n = NETWORK_I18N.read_text(encoding="utf-8")
        self.assertIn('"network.quick.action.scan": "Procurar redes"', network_i18n)
        self.assertIn('"network.quick.action.scan": "Find networks"', network_i18n)
        self.assertIn('"network.quick.settings": "Open network settings"', network_i18n)
        self.assertIn('settings.dataset.appTarget = "network"', network)
        self.assertNotIn('"Esquecer"', network)
        self.assertIn('input.type = "password"', network)
        self.assertIn('input.autocomplete = "off"', network)
        self.assertIn('input.value = ""', network)
        self.assertIn("passwordDraft", network)
        self.assertIn("captureInteraction", network)
        self.assertIn("restoreInteraction", network)
        for forbidden in ("localStorage", "sessionStorage", "/__ordax/native/", "telemetry"):
            self.assertNotIn(forbidden, network)
        self.assertIn("assertPowerStatusPort", battery)
        self.assertIn("assertSurfaceRenderLifecycle", battery)
        self.assertIn("validatePowerStatusSnapshot", battery)
        self.assertIn("lastSnapshot", battery)
        self.assertIn("lastSuccessAt", battery)
        self.assertIn("powerObservation", battery)
        self.assertIn('root.querySelector("[data-quick-battery-power]")', battery)
        self.assertIn('t("power.quick.unavailable.state")', battery)
        self.assertIn("externalPowerMessageId", battery)
        power_i18n = POWER_I18N.read_text(encoding="utf-8")
        self.assertIn('"power.external.connected": "Conectada"', power_i18n)
        self.assertIn('"power.external.connected": "Connected"', power_i18n)
        localization = SURFACE_LOCALIZATION.read_text(encoding="utf-8")
        self.assertIn('"shell.quick.powerSource": "Fonte de energia"', localization)
        self.assertIn("data-ordax-power-source-label", shell)
        self.assertNotIn("/__ordax/native/", battery)
        self.assertIn("mountBatteryQuickPanel", native_main)
        self.assertIn('reportClientDiagnostic("battery-quick-panel", error)', native_main)
        self.assertIn("batteryQuickPanel?.destroy()", native_main)
        self.assertIn("mountSystemTrayQuickPanels", native_main)
        self.assertIn("mountNetworkQuickPanel", native_main)

    def test_windows_center_by_default_and_maximize_to_full_workspace(self):
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        css = (SURFACE / "surface.css").read_text(encoding="utf-8")
        self.assertIn('inset: 0;\n  pointer-events: none;', css)
        self.assertIn('top: calc(50% + var(--ordax-window-offset) / 3);', css)
        self.assertIn('left: calc(50% + var(--ordax-window-offset) / 2);', css)
        self.assertIn('transform: translate(-50%, -50%);', css)
        self.assertIn('.ordax-window[data-maximized="true"] {', css)
        self.assertIn('.ordax-window[data-maximized="true"] .ordax-window-body', css)
        self.assertIn('height: calc(100% - var(--ordax-window-titlebar-height, 3.625rem));', css)
        self.assertIn('((placementOrdinal - 1) % 5) * 18', surface)
        self.assertNotIn('inset: 8px 12px;', css)
        self.assertNotIn('transform: translateY(4px);', css)

    def test_surface_baseline_is_accessible_desktop_windowed_and_themeable(self):
        surface = (SURFACE / "surface.mjs").read_text(encoding="utf-8")
        shell = DESKTOP_SHELL.read_text(encoding="utf-8")
        power = POWER_CONTROLS.read_text(encoding="utf-8")
        css = (SURFACE / "surface.css").read_text(encoding="utf-8")
        tokens = (SURFACE / "tokens.css").read_text(encoding="utf-8")
        self.assertIn('aria-live="polite"', shell)
        localization = SURFACE_LOCALIZATION.read_text(encoding="utf-8")
        self.assertIn('"shell.statusbar.aria": "Estado e áreas da Surface"', localization)
        self.assertIn('aria-label="${t("shell.statusbar.aria")}"', shell)
        self.assertIn('role="dialog"', shell)
        self.assertIn("data-window-layer", shell)
        self.assertIn('event.key === "Escape"', surface)
        self.assertIn('event.key.toLocaleLowerCase() === "k"', surface)
        self.assertIn("root.dataset.ordaxTheme", surface)
        self.assertIn("root.dataset.ordaxContrast", surface)
        self.assertIn("root.dataset.ordaxMotion", surface)
        self.assertIn("documentElement.dataset.ordaxTextScale", surface)
        self.assertIn("delete documentElement.dataset.ordaxTextScale", surface)
        self.assertIn("data-preference-id", surface)
        self.assertNotIn("dataset.identityAction", surface)
        self.assertNotIn("IDENTITY_LABELS", surface)
        self.assertNotIn("IDENTITY_ACTION_LABELS", surface)
        self.assertIn('role", "dialog"', power)
        self.assertIn('aria-live", "polite"', power)
        self.assertIn('[data-ordax-theme="dark"]', tokens)
        self.assertIn('[data-ordax-theme="light"]', tokens)
        self.assertIn('[data-ordax-theme="light"][data-ordax-contrast="high"]', tokens)
        self.assertIn('[data-ordax-theme="dark"][data-ordax-contrast="high"]', tokens)
        self.assertIn("color-scheme: light", tokens)
        self.assertNotIn("@media (max-width:", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn('[data-ordax-motion="reduced"] *', tokens)
        self.assertIn("animation: none !important", tokens)
        self.assertIn("transition: none !important", tokens)
        native_entry = (NATIVE_COMPOSITION / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="../../surface/ui/tokens.css"', native_entry)
        self.assertIn('[data-ordax-motion="standard"] .ordax-window', css)
        self.assertIn('--ordax-display-scale-factor: 1;', tokens)
        self.assertIn('html[data-ordax-text-scale="large"] { font-size: 112.5%; }', tokens)
        self.assertIn('html[data-ordax-text-scale="extra-large"] { font-size: 125%; }', tokens)
        self.assertIn('zoom: var(--ordax-display-scale-factor);', tokens)
        self.assertIn('@media (min-width: 2560px) and (min-height: 1200px)', tokens)
        self.assertIn('@media (min-width: 3200px) and (min-height: 1800px)', tokens)
        self.assertIn('@media (min-width: 5120px) and (min-height: 2160px)', tokens)
        self.assertIn('.ordax-window[data-maximized="true"]', css)
        self.assertIn('.ordax-preference-choice[data-selected="true"]', css)

    def test_accessibility_focus_names_and_muted_contrast(self):
        # Meridian light muted text sits on canvas/surface/subtle in
        # real components (home search, navigation search, badges):
        # WCAG AA normal text needs >= 4.5:1 on every one.
        import re

        def luminance(hex_color):
            channels = [int(hex_color[i:i + 2], 16) / 255
                        for i in (1, 3, 5)]
            channels = [c / 12.92 if c <= 0.03928
                        else ((c + 0.055) / 1.055) ** 2.4
                        for c in channels]
            return (0.2126 * channels[0] + 0.7152 * channels[1]
                    + 0.0722 * channels[2])

        def contrast(a, b):
            la, lb = luminance(a), luminance(b)
            return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)

        tokens = (SURFACE / "meridian.tokens.css").read_text(
            encoding="utf-8")
        light = tokens.split('[data-theme="dark"]')[0]
        values = dict(re.findall(r"(--md-[a-z-]+):(#[0-9a-f]{6});", light))
        for background in ("--md-canvas", "--md-surface", "--md-subtle"):
            self.assertGreaterEqual(
                contrast(values["--md-muted"], values[background]), 4.5,
                f"muted on {background}")
        # Keyboard focus is visible on the space links, the window
        # titlebar (Alt+arrows move target) and the ask field.
        surface_css = (SURFACE / "surface.css").read_text(encoding="utf-8")
        self.assertIn(".ordax-space-link:focus-visible", surface_css)
        self.assertIn("box-shadow: inset 0 0 0 2px var(--ordax-focus)",
                      surface_css)
        self.assertIn(".ordax-window-titlebar:focus-visible", surface_css)
        ring_css = (SURFACE / "ring-look.css").read_text(encoding="utf-8")
        self.assertRegex(
            ring_css,
            r"\.ordax-ask-bar:focus-within \{ box-shadow:0 0 0 3px var\(--ring-amber\)")
        # Placeholder-only fields carry a real accessible name.
        shell = DESKTOP_SHELL.read_text(encoding="utf-8")
        self.assertIn("data-meridian-navigation-query", shell)
        self.assertIn('aria-label="${t("desktopShell.navSearch")}"',
                      shell)
        memory = (SURFACE / "memory-review-controls.mjs").read_text(
            encoding="utf-8")
        self.assertIn('search.setAttribute("aria-label", '
                      "copy.searchPlaceholder)", memory)
        self.assertIn('createInput.setAttribute("aria-label", '
                      "copy.addPlaceholder)", memory)

    def test_web_candidate_rebuilds_when_shared_and_native_product_sources_change(self):
        workflow = WEB_WORKFLOW.read_text(encoding="utf-8")
        self.assertGreaterEqual(workflow.count("'system/apps/**'"), 2)
        self.assertGreaterEqual(workflow.count("'system/services/account/**'"), 2)
        self.assertGreaterEqual(workflow.count("'system/services/preferences/**'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/preference-store.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/preference-runtime.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/sync-runtime.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/sync-state-store.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/workspace-metadata-source.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/identity-session.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/identity-actions.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/power-actions.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/contracts/app-activation.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'system/services/apps/**'"), 2)
        self.assertGreaterEqual(workflow.count("'system/adapters/native/**'"), 2)
        self.assertGreaterEqual(workflow.count("'system/composition/native/**'"), 2)
        self.assertGreaterEqual(workflow.count("'tests/test_surface_preferences.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'tests/test_identity_session.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'tests/test_identity_actions.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'tests/test_power_actions.mjs'"), 2)
        self.assertGreaterEqual(workflow.count("'tests/test_account_runtime.mjs'"), 2)
        self.assertIn("system/adapters/native", workflow)
        self.assertIn("system/composition/native", workflow)
        self.assertIn("node --test tests/test_power_actions.mjs", workflow)
        self.assertIn("node --test tests/test_app_activation.mjs", workflow)
        self.assertIn("node --test tests/test_app_contract.mjs", workflow)
        self.assertIn("system/services/components", workflow)
        self.assertIn("node --test tests/test_component_manager.mjs", workflow)
        self.assertIn("python -m unittest tests.test_native_component_state -v", workflow)


if __name__ == "__main__":
    unittest.main()
