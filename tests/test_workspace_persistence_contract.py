from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "system" / "contracts" / "workspace-store.mjs"
SURFACE = ROOT / "system" / "surface" / "ui" / "surface.mjs"
STATE = ROOT / "system" / "surface" / "ui" / "surface-state.mjs"
SHELL = ROOT / "system" / "surface" / "ui" / "desktop-shell.mjs"
WEB_ADAPTER = ROOT / "system" / "adapters" / "web" / "workspace.mjs"
NATIVE_ADAPTER = ROOT / "system" / "adapters" / "native" / "workspace.mjs"
WEB_COMPOSITION = ROOT / "system" / "composition" / "web" / "main.tsx"
NATIVE_COMPOSITION = ROOT / "system" / "composition" / "native" / "main.mjs"


class WorkspacePersistenceContractTests(unittest.TestCase):
    def test_shared_surface_consumes_versioned_neutral_workspace_contract(self):
        contract = CONTRACT.read_text(encoding="utf-8")
        surface = SURFACE.read_text(encoding="utf-8")
        state = STATE.read_text(encoding="utf-8")
        self.assertIn('WORKSPACE_STORE_SCHEMA = "ordax.workspace-store/2"', contract)
        self.assertIn('LEGACY_WORKSPACE_STORE_SCHEMA = "ordax.workspace-store/1"', contract)
        self.assertIn("MAX_WORKSPACE_AREAS = 8", contract)
        self.assertIn("MAX_TARGET_LENGTH = 4096", contract)
        self.assertIn("validateWorkspaceTarget", contract)
        self.assertIn("migrateLegacyWorkspaceRecord", contract)
        self.assertIn("assertWorkspaceStore", surface)
        self.assertIn("createWorkspaceSnapshot", surface)
        self.assertIn("getAppTarget(appId)", surface)
        self.assertIn("target: activation.target", surface)
        self.assertIn("validateWorkspaceRecord", state)
        self.assertIn("target: windowState.target", state)
        self.assertIn('case "area.create"', state)
        self.assertIn('case "area.switch"', state)
        self.assertNotIn("adapters/native", surface)
        self.assertNotIn("adapters/web", surface)
        self.assertNotIn("localStorage", surface)
        self.assertNotIn("localStorage", state)

    def test_compositions_choose_mode_specific_workspace_adapters(self):
        web = WEB_COMPOSITION.read_text(encoding="utf-8")
        native = NATIVE_COMPOSITION.read_text(encoding="utf-8")
        self.assertIn('../../adapters/native/workspace.mjs', native)
        self.assertIn("createNativeWorkspaceStore", native)
        self.assertIn("workspaceStore,", native)
        self.assertNotIn('../../adapters/native/workspace.mjs', web)
        self.assertNotIn('../../adapters/web/workspace.mjs', native)

    def test_browser_backed_stores_are_bounded_namespaced_and_owner_scoped(self):
        web = WEB_ADAPTER.read_text(encoding="utf-8")
        native = NATIVE_ADAPTER.read_text(encoding="utf-8")
        contract = CONTRACT.read_text(encoding="utf-8")
        # The original Native v1/v2 records contained no verified subject.
        # They must remain untouched for authorized recovery, not be silently
        # imported into a guest or a newly signed-in account.
        self.assertIn('GUEST_STORAGE_KEY = "ordax.native.workspace.v2.guest"', native)
        self.assertIn('SUBJECT_STORAGE_PREFIX = "ordax.native.workspace.v2.subject."', native)
        self.assertIn("let currentKey = null", native)
        self.assertIn('identity?.state === "signed-out" ? GUEST_STORAGE_KEY : null', native)
        self.assertIn("validateIdentitySessionSnapshot(sessionSnapshot)", native)
        self.assertNotIn("migrateLegacyWorkspaceRecord", native)
        self.assertNotIn('storage.setItem("ordax.native.workspace.v2"', native)
        self.assertIn("MAX_WORKSPACE_WINDOWS = 32", contract)
        self.assertIn("MAX_WORKSPACE_AREAS = 8", contract)
        self.assertIn("MAX_WORKSPACE_COORDINATE = 1_000_000", contract)
        self.assertIn("MAX_TARGET_LENGTH = 4096", contract)
        self.assertNotIn("fetch(", native)

    def test_area_controls_are_real_not_disabled_placeholders(self):
        surface = SURFACE.read_text(encoding="utf-8")
        shell = SHELL.read_text(encoding="utf-8")
        self.assertIn("data-area-switcher", shell)
        self.assertIn("data-area-kicker", shell)
        self.assertNotIn("Áreas múltiplas entram na próxima etapa", shell)
        self.assertNotIn('disabled title=', shell)
        self.assertIn("dataset.areaId", surface)
        self.assertIn("dataset.areaCreate", surface)
        self.assertIn('type: "area.switch"', surface)
        self.assertIn('type: "area.create"', surface)

    def test_only_durable_workspace_actions_are_persisted(self):
        surface = SURFACE.read_text(encoding="utf-8")
        for action in (
            "area.create",
            "area.switch",
            "app.launch",
            "window.focus",
            "window.move",
            "window.minimize",
            "window.maximize",
            "window.close",
            "workspace.show-desktop",
        ):
            self.assertIn(f'"{action}"', surface)
        self.assertNotIn('"launcher.toggle",\n  "launcher.close"', surface)


if __name__ == "__main__":
    unittest.main()
