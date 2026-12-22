from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIRST_RUN = ROOT / "system" / "surface" / "ui" / "first-run.mjs"
I18N = ROOT / "system" / "services" / "i18n" / "first-run.mjs"
POLICY_TEXT = "Use pelo menos 6 caracteres e repita exatamente a mesma senha."
LOCALIZED_POLICY_TEXT = "Use pelo menos 6 caracteres e repita exatamente a mesma credencial."
OPTIONAL_TEXT = "Deixe os dois campos vazios para continuar sem bloqueio autenticado. Você poderá configurar depois em Ajustes."
# Issue #2110: a sessao de conta so sobrevive ao reboot do USB com senha
# local forte (>=16, cofre AEAD); PIN curto e so bloqueio de tela. A
# orientacao precisa continuar visivel no passo de seguranca do USB para o
# usuario nao descobrir isso so depois de reiniciar e cair deslogado.
PERSISTENCE_TEXT = (
    "Para manter a Conta OrdaX conectada após reiniciar o USB, use uma "
    "senha local forte com pelo menos 16 caracteres. PIN curto desbloqueia "
    "apenas a tela."
)


class FirstRunCredentialPolicyTests(unittest.TestCase):
    def test_security_policy_is_visible_before_submission(self):
        source = FIRST_RUN.read_text(encoding="utf-8")
        form_end = source.index("panel.append(form);", source.index("const renderSecurity"))
        visible_policy = source.index(f'"{POLICY_TEXT}"', form_end)
        pin_policy = source.index('"Use 6 dígitos e repita exatamente o mesmo PIN."', form_end)
        optional_path = source.index(f'"{OPTIONAL_TEXT}"', visible_policy)
        reactive_error = source.index("if (localSessionMessage)", optional_path)

        self.assertLess(form_end, visible_policy)
        self.assertLess(form_end, pin_policy)
        self.assertLess(pin_policy, optional_path)
        self.assertLess(visible_policy, optional_path)
        self.assertLess(optional_path, reactive_error)
        self.assertGreaterEqual(source.count(f'"{POLICY_TEXT}"'), 2)

    def test_usb_persistence_guidance_is_visible_before_submission(self):
        source = FIRST_RUN.read_text(encoding="utf-8")
        security = source.index("const renderSecurity")
        form_end = source.index("panel.append(form);", security)
        usb_gate = source.index('if (productMode === "usb")', form_end)
        guidance = source.index(f'"{PERSISTENCE_TEXT}"', usb_gate)
        optional_path = source.index(f'"{OPTIONAL_TEXT}"', guidance)

        self.assertLess(form_end, usb_gate)
        self.assertLess(usb_gate, guidance)
        self.assertLess(guidance, optional_path)

        translations = I18N.read_text(encoding="utf-8")
        # pt (chave) traduzida para en/es/de/fr no catalogo do first-run.
        self.assertGreaterEqual(translations.count(f'"{PERSISTENCE_TEXT}"'), 4)

    def test_visible_policy_matches_the_enforced_minimum(self):
        source = FIRST_RUN.read_text(encoding="utf-8")
        self.assertIn("secret.minLength = 6;", source)
        self.assertIn("confirm.minLength = 6;", source)
        self.assertIn("validateLocalSessionSecret(localSessionSecretDraft)", source)

    def test_existing_policy_copy_remains_localized(self):
        translations = I18N.read_text(encoding="utf-8")
        self.assertGreaterEqual(translations.count(f'"{LOCALIZED_POLICY_TEXT}"'), 2)
        self.assertIn("Use at least 6 characters and enter exactly the same credential twice.", translations)
        self.assertIn("Usa al menos 6 caracteres y repite exactamente la misma credencial.", translations)


if __name__ == "__main__":
    unittest.main()
