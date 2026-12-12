import assert from "node:assert/strict";
import test from "node:test";

import {
  FIRST_RUN_TRANSLATION_LOCALES,
  translateFirstRunText,
} from "../system/services/i18n/first-run.mjs";
import {
  NETWORK_ENGLISH_MESSAGES,
  NETWORK_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/network.mjs";
import {
  SURFACE_NETWORK_FRENCH_MESSAGES,
  SURFACE_NETWORK_GERMAN_MESSAGES,
  SURFACE_NETWORK_SPANISH_MESSAGES,
} from "../system/services/i18n/catalog/network-locales.mjs";

const LOCALES = ["en-US", "es-ES", "de-DE", "fr-FR"];

test("first-run catalog exposes the four translated launch locales", () => {
  assert.deepEqual([...FIRST_RUN_TRANSLATION_LOCALES], LOCALES);
});

test("each translated locale changes representative setup, Wi-Fi, account and completion strings", () => {
  const samples = [
    "Primeiro uso",
    "Nome do dispositivo (opcional)",
    "Continuar offline",
    "Confira suas escolhas para começar a usar o OrdaX Desktop.",
    "Idioma e região",
    "Leve o OrdaX no pendrive, organize seus projetos em Spaces e use a Aura com o contexto permitido.",
    "Mesma conta, dois modos",
    "Use a mesma Conta OrdaX no USB e na Web. A sincronização de idioma, fuso horário e continuidade entre esses modos ainda está em integração.",
    "Procurando redes Wi-Fi…",
    "A senha precisa ter de 8 a 63 bytes UTF-8 e não pode conter caracteres de controle.",
    "Disponível",
    "Sinal forte",
    "Continuar sem conta",
    "Memória automática",
    "Tudo pronto",
    "Confira suas escolhas. Ao concluir, o OrdaX registra a configuração neste pendrive.",
  ];
  for (const locale of LOCALES) {
    for (const sample of samples) {
      assert.notEqual(translateFirstRunText(locale, sample), sample, `${locale}: ${sample}`);
    }
  }
});

test("dynamic Wi-Fi password and signed-in identity text are localized", () => {
  for (const locale of LOCALES) {
    assert.notEqual(translateFirstRunText(locale, "Senha de MinhaRede"), "Senha de MinhaRede");
    assert.notEqual(
      translateFirstRunText(locale, "Conta autenticada como Ana."),
      "Conta autenticada como Ana.",
    );
  }
});

test("Portuguese remains the canonical source language and unknown locales fail back safely", () => {
  assert.equal(translateFirstRunText("pt-BR", "Continuar"), "Continuar");
  assert.equal(translateFirstRunText("it-IT", "Continuar"), "Continuar");
});

test("account status and session messages are translated for each supported first-run locale", () => {
  const messages = [
    "A sessão da Conta OrdaX mudou. Entre novamente ou continue sem conta.",
    "Verificando conta…",
    "Verificar conexão da Conta",
    "Não foi possível confirmar a sessão da Conta OrdaX. Verifique internet e horário e tente novamente.",
    "A autenticação não foi confirmada. O uso local continua disponível.",
  ];
  for (const locale of LOCALES) {
    for (const message of messages) {
      assert.notEqual(translateFirstRunText(locale, message), message, `${locale}: ${message}`);
    }
  }
});

test("network action/failure messages and singular Spaces are translated in every locale", async () => {
  const runtime = await import("../system/services/network/management-runtime.mjs");
  const messages = new Set([
    "1 escolhido",
    "1 sugestão escolhida; ainda não criada",
    "A ação de conta demorou demais. O uso local continua disponível; tente novamente.",
  ]);
  for (const action of ["scan", "connect", "disconnect", "reconnect", "forget"]) {
    messages.add(runtime.networkManagementActionMessage(action, 0));
    messages.add(runtime.networkManagementActionMessage(action, 1));
  }
  for (const reason of [
    "authentication-failed", "dhcp-failed", "supplicant-start-failed",
    "network-owner-unavailable", "dhcp-runtime-unavailable", "scan-failed",
    "connect-failed", "reconnect-failed", "saved-network-unavailable",
    "network-broker-unavailable", "network-broker-timeout",
    "network-broker-io-failed", "wifi-tools-unavailable",
    "wifi-key-derivation-unavailable", "no-wifi-interface",
    "credential-save-failed", "disconnect-state-failed",
    "credential-delete-failed", "reconnect-state-failed",
    "network-session-unavailable", "network-request-invalid",
    "invalid-credentials", "network-native-response-invalid",
    "network-host-unreachable", "network-endpoint-unavailable",
    "network-native-failure", "network-snapshot-invalid",
  ]) {
    messages.add(runtime.networkManagementFailureMessage(
      "connect", { status: 503, networkReason: reason }));
  }
  messages.add(runtime.networkManagementFailureMessage("connect", { status: 409 }));
  messages.add(runtime.networkManagementFailureMessage("reconnect", { status: 409 }));
  messages.add(runtime.networkManagementFailureMessage("connect", {}));
  // Spanish cognates that are legitimately identical to the pt-BR source.
  const identicalOk = new Set([
    "Wi-Fi conectado.", "Wi-Fi desconectado.", "Wi-Fi reconectado.",
  ]);
  for (const locale of LOCALES) {
    for (const message of messages) {
      if (locale === "es-ES" && identicalOk.has(message)) continue;
      assert.notEqual(
        translateFirstRunText(locale, message), message, `${locale}: ${message}`);
    }
  }
});

test("network management failure messages translate in every first-run locale", () => {
  // The first-run network step renders networkManagementFailureMessage()
  // output through translateFirstRunText, so every failure kind the runtime
  // can produce must have an entry here. Expected values come from the live
  // Surface network catalog (network.management.error.<kind>); the two tables
  // must stay in sync by design.
  const byLocale = {
    "en-US": NETWORK_ENGLISH_MESSAGES,
    "es-ES": SURFACE_NETWORK_SPANISH_MESSAGES,
    "de-DE": SURFACE_NETWORK_GERMAN_MESSAGES,
    "fr-FR": SURFACE_NETWORK_FRENCH_MESSAGES,
  };
  const kinds = [
    "connectConflict", "authentication", "dhcp", "supplicant", "ownerUnavailable",
    "dhcpRuntime", "scanFailed", "connectFailure", "reconnectFailure", "noSavedNetwork",
    "requestInvalid", "invalidCredentials", "sessionUnavailable", "hostUnreachable",
    "endpointUnavailable", "nativeFailure", "snapshotInvalid", "brokerUnavailable",
    "brokerTimeout", "brokerIo", "keyDerivationUnavailable", "wifiTools", "noInterface",
    "credentialSave", "disconnectState", "credentialDelete", "reconnectState",
    "reconnectConflict", "validation", "generic",
  ];
  assert.equal(kinds.length, 30);
  // The 27 entries added here must match the network catalog verbatim.
  // The 3 pre-existing entries (connectConflict, validation, generic) keep
  // their established first-run wording, which differs from the network
  // catalog in 7 locale slots (same meaning, different phrasing); unifying
  // those is a separate translation decision, so they only need to translate.
  const preExisting = new Set(["connectConflict", "validation", "generic"]);
  for (const kind of kinds) {
    const key = `network.management.error.${kind}`;
    const source = NETWORK_SOURCE_MESSAGES[key];
    assert.equal(typeof source, "string", `${key} must have a pt-BR source`);
    for (const locale of LOCALES) {
      if (preExisting.has(kind)) {
        assert.notEqual(translateFirstRunText(locale, source), source, `${locale}/${kind}`);
      } else {
        assert.equal(
          translateFirstRunText(locale, source),
          byLocale[locale][key],
          `${locale}/${kind}`,
        );
      }
    }
  }
});

test("network scan/connect progress messages translate in every first-run locale", () => {
  const expected = {
    "Procurando redes Wi-Fi…": {
      "en-US": "Scanning Wi-Fi networks…",
      "es-ES": "Buscando redes Wi-Fi…",
      "de-DE": "WLAN-Netzwerke werden gesucht…",
      "fr-FR": "Recherche des réseaux Wi-Fi…",
    },
    "Redes Wi-Fi atualizadas.": {
      "en-US": "Wi-Fi networks updated.",
      "es-ES": "Redes Wi-Fi actualizadas.",
      "de-DE": "WLAN-Netzwerke aktualisiert.",
      "fr-FR": "Réseaux Wi-Fi actualisés.",
    },
    "Conectando ao Wi-Fi…": {
      "en-US": "Connecting to Wi-Fi…",
      "es-ES": "Conectando al Wi-Fi…",
      "de-DE": "Verbindung mit WLAN wird hergestellt…",
      "fr-FR": "Connexion au Wi-Fi…",
    },
    "Wi-Fi conectado.": {
      "en-US": "Wi-Fi connected.",
      "es-ES": "Wi-Fi conectado.",
      "de-DE": "WLAN verbunden.",
      "fr-FR": "Wi-Fi connecté.",
    },
  };
  for (const [source, byLocale] of Object.entries(expected)) {
    for (const locale of LOCALES) {
      assert.equal(translateFirstRunText(locale, source), byLocale[locale], `${locale}: ${source}`);
    }
  }
});
test("representative translations are exact, not merely different from Portuguese", () => {
  // Mutation proof (test-quality sweep): assert.notEqual alone let a garbage
  // translation ("Xyzzy plover") pass every locale check. Pin exact copy for
  // representative static and dynamic strings in each launch locale.
  const expected = {
    "en-US": {
      "Primeiro uso": "First use",
      "Continuar offline": "Continue offline",
      "Continuar sem conta": "Continue without an account",
      "Tudo pronto": "All set",
      "Senha de MinhaRede": "Password for MinhaRede",
      "Conta autenticada como Ana.": "Signed in as Ana.",
    },
    "es-ES": {
      "Primeiro uso": "Primer uso",
      "Continuar offline": "Continuar sin conexión",
      "Continuar sem conta": "Continuar sin cuenta",
      "Tudo pronto": "Todo listo",
      "Senha de MinhaRede": "Contraseña de MinhaRede",
      "Conta autenticada como Ana.": "Cuenta autenticada como Ana.",
    },
    "de-DE": {
      "Primeiro uso": "Erste Einrichtung",
      "Continuar offline": "Offline fortfahren",
      "Continuar sem conta": "Ohne Konto fortfahren",
      "Tudo pronto": "Alles bereit",
      "Senha de MinhaRede": "Passwort für MinhaRede",
      "Conta autenticada como Ana.": "Angemeldet als Ana.",
    },
    "fr-FR": {
      "Primeiro uso": "Première utilisation",
      "Continuar offline": "Continuer hors ligne",
      "Continuar sem conta": "Continuer sans compte",
      "Tudo pronto": "Tout est prêt",
      "Senha de MinhaRede": "Mot de passe pour MinhaRede",
      "Conta autenticada como Ana.": "Connecté en tant que Ana.",
    },
  };
  for (const [locale, table] of Object.entries(expected)) {
    for (const [source, translation] of Object.entries(table)) {
      assert.equal(translateFirstRunText(locale, source), translation, `${locale}: ${source}`);
    }
  }
});
