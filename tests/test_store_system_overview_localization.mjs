import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { translateSurfaceMessage } from "../system/services/i18n/surface.mjs";
import {
  STORE_ENGLISH_MESSAGES,
  STORE_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/store.mjs";
import {
  SURFACE_STORE_FRENCH_MESSAGES,
  SURFACE_STORE_GERMAN_MESSAGES,
  SURFACE_STORE_SPANISH_MESSAGES,
} from "../system/services/i18n/catalog/store-locales.mjs";
import {
  SYSTEM_ENGLISH_MESSAGES,
  SYSTEM_SOURCE_MESSAGES,
} from "../system/services/i18n/catalog/system.mjs";
import {
  SURFACE_SYSTEM_UPDATES_FRENCH_MESSAGES,
  SURFACE_SYSTEM_UPDATES_GERMAN_MESSAGES,
  SURFACE_SYSTEM_UPDATES_SPANISH_MESSAGES,
} from "../system/services/i18n/catalog/system-updates-locales.mjs";

// Owner-local Store copy and Supervisor remote-check causes used to be
// hard-coded pt-BR literals in the rendering modules (the last
// store/system-overview violations of
// test_english_surface_rendering_audit). They now live in the existing
// store/system catalogs, in every locale, as whole messages.
const STORE_IDS = Object.freeze([
  "store.ownerLocal.installAction",
  "store.ownerLocal.removeAction",
  "store.ownerLocal.unverifiedNote",
  "store.ownerLocal.installing",
  "store.ownerLocal.removing",
  "store.ownerLocal.installed",
  "store.ownerLocal.removed",
  "store.ownerLocal.installFailed",
  "store.ownerLocal.removeFailed",
  "store.ownerLocal.unknownError",
  "store.ownerLocal.title",
  "store.ownerLocal.description",
  "store.ownerLocal.sourcePlaceholder",
  "store.ownerLocal.sourceLabel",
  "store.ownerLocal.installingAction",
  "store.ownerLocal.sourceRequired",
]);

const REMOTE_CHECK_REASONS = Object.freeze([
  "dns",
  "tls",
  "repositoryNotFound",
  "rateLimited",
  "auth",
  "httpError",
  "timeout",
  "connectivity",
  "transport",
  "runtimeUnavailable",
  "diskFull",
  "unknown",
]);
const SYSTEM_IDS = Object.freeze(REMOTE_CHECK_REASONS.map(
  (reason) => `system.updates.diagnostic.remoteCheckReason.${reason}`,
));

const PORTUGUESE_MARKER = /(?:[ãõáéíóúâêôç])|\b(?:abrir|ajustes|agora|aguarde|arquivo|arquivos|atualização|atualizando|bateria|cadastro|carregando|conectar|conectado|conta|continuar|criar|degradado|desconectado|disponível|documentos|energia|escrita|excluir|falha|fechar|fuso|idioma|indisponível|início|leitura|nenhum|nenhuma|nota|notas|ontem|pendrive|primeiro|privacidade|pronto|procurar|rede|região|renomear|salvar|salvo|salva|segurança|senha|sessão|sinal|sistema|somente|termos|tudo|vigentes|voltar)\b/iu;

const placeholders = (text) => [...text.matchAll(/\{(\w+)\}/gu)]
  .map((match) => match[1]).sort();

function assertCatalogSet(ids, tables) {
  for (const id of ids) {
    const source = tables["pt-BR"][id];
    assert.equal(typeof source, "string", `pt-BR missing ${id}`);
    assert.ok(source.length > 0, `pt-BR empty ${id}`);
    for (const [locale, table] of Object.entries(tables)) {
      // Presence in the locale table itself, not pt-BR fallback.
      assert.equal(typeof table[id], "string", `${locale} missing ${id}`);
      assert.ok(table[id].length > 0, `${locale} empty ${id}`);
      assert.deepEqual(
        placeholders(table[id]),
        placeholders(source),
        `${locale} ${id} placeholders drifted from pt-BR`,
      );
      assert.equal(
        translateSurfaceMessage(locale, id, { app: "App", reason: "boom" })
          .includes("{"),
        false,
        `${locale} ${id} left an uninterpolated placeholder`,
      );
    }
    const english = tables["en-US"][id];
    assert.notEqual(english, source, `en-US untranslated ${id}`);
    assert.equal(
      PORTUGUESE_MARKER.test(english),
      false,
      `en-US ${id} leaks Portuguese: ${english}`,
    );
  }
}

test("owner-local Store messages exist in all five locales", () => {
  assertCatalogSet(STORE_IDS, {
    "pt-BR": STORE_SOURCE_MESSAGES,
    "en-US": STORE_ENGLISH_MESSAGES,
    "es-ES": SURFACE_STORE_SPANISH_MESSAGES,
    "de-DE": SURFACE_STORE_GERMAN_MESSAGES,
    "fr-FR": SURFACE_STORE_FRENCH_MESSAGES,
  });
  // pt-BR copy is unchanged from the former hard-coded literals.
  assert.equal(
    STORE_SOURCE_MESSAGES["store.ownerLocal.unverifiedNote"],
    "Instalação local sem verificação de assinatura do catálogo. (verified: false)",
  );
  assert.equal(
    translateSurfaceMessage("pt-BR", "store.ownerLocal.installFailed",
      { app: "Calculadora", reason: "disco cheio" }),
    "Falha ao instalar Calculadora localmente: disco cheio (verified: false)",
  );
  assert.equal(
    translateSurfaceMessage("en-US", "store.ownerLocal.removeFailed",
      { app: "Calculator", reason: "disk full" }),
    "Failed to uninstall Calculator locally: disk full (verified: false)",
  );
  assert.match(
    STORE_SOURCE_MESSAGES["store.ownerLocal.description"],
    /catálogo verificado é só sugestão/u,
  );
});

test("remote-check causes exist in all five locales", () => {
  assertCatalogSet(SYSTEM_IDS, {
    "pt-BR": SYSTEM_SOURCE_MESSAGES,
    "en-US": SYSTEM_ENGLISH_MESSAGES,
    "es-ES": SURFACE_SYSTEM_UPDATES_SPANISH_MESSAGES,
    "de-DE": SURFACE_SYSTEM_UPDATES_GERMAN_MESSAGES,
    "fr-FR": SURFACE_SYSTEM_UPDATES_FRENCH_MESSAGES,
  });
  // pt-BR copy is unchanged from the former REMOTE_CHECK_REASON_TEXT_PT_BR.
  assert.match(
    SYSTEM_SOURCE_MESSAGES["system.updates.diagnostic.remoteCheckReason.dns"],
    /resolver o endereço da fonte de atualização \(DNS\)/u,
  );
  assert.match(
    SYSTEM_SOURCE_MESSAGES["system.updates.diagnostic.remoteCheckReason.tls"],
    /certificado\/TLS/u,
  );
  assert.match(
    translateSurfaceMessage(
      "en-US", "system.updates.diagnostic.remoteCheckReason.diskFull"),
    /free space/iu,
  );
});

test("rendering modules consume the catalog ids, not PT literals", () => {
  const store = readFileSync(
    new URL("../system/surface/ui/store-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  for (const id of STORE_IDS) {
    assert.ok(store.includes(`"${id}"`), `store controls do not use ${id}`);
  }
  for (const literal of [
    "Instalação local sem verificação",
    "Falha ao ",
    "catálogo verificado",
    "Instalar do seu computador",
    "erro desconhecido",
  ]) {
    assert.equal(store.includes(literal), false, `store still hard-codes: ${literal}`);
  }

  const system = readFileSync(
    new URL("../system/surface/ui/system-overview-controls.mjs", import.meta.url),
    "utf8",
  );
  assert.ok(system.includes("REMOTE_CHECK_REASON_MESSAGE_IDS"));
  assert.equal(system.includes("REMOTE_CHECK_REASON_TEXT_PT_BR"), false);
  for (const id of SYSTEM_IDS) {
    assert.ok(system.includes(`"${id}"`), `system controls do not use ${id}`);
  }
  // Every Supervisor token, including the legacy "failed", maps to an id.
  for (const token of [
    "dns", "tls", "repository-not-found", "rate-limited", "auth",
    "http-error", "timeout", "connectivity", "transport",
    "runtime-unavailable", "disk-full", "unknown", "failed",
  ]) {
    assert.match(
      system,
      new RegExp(`"?${token}"?: "system\\.updates\\.diagnostic\\.remoteCheckReason\\.`),
      `remote-check token ${token} is not mapped`,
    );
  }
  for (const literal of [
    "fonte de atualização",
    "Sem espaço livre",
    "Sem caminho de rede",
  ]) {
    assert.equal(system.includes(literal), false, `system still hard-codes: ${literal}`);
  }
});
