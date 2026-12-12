import assert from "node:assert/strict";
import test from "node:test";

import {
  FIRST_RUN_TRANSLATION_LOCALES,
  translateFirstRunText,
} from "../system/services/i18n/first-run.mjs";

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
