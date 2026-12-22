import { defineComponentManifest } from "../contracts/component-manifest.mjs";
import { defineFirstPartyApp } from "../contracts/first-party-app.mjs";
import { validateAppPresentationManifest } from "../contracts/app-presentation-manifest.mjs";

// Presentation is descriptive data; runtime, grants and installation stay with
// the signed component broker and host. Never import an app contract from apps/.
export function defineExternalFirstPartyApp(componentValue, presentationValue) {
  const component = defineComponentManifest(componentValue);
  if (component.kind !== "app" || component.releaseMode !== "component-slot") {
    throw new TypeError("External presentation requires a component-slot app");
  }
  const presentation = validateAppPresentationManifest(presentationValue, {
    appId: component.id,
    appVersion: component.version,
  });
  const app = defineFirstPartyApp({
    id: component.id,
    title: component.title,
    description: presentation.description,
    monogram: presentation.monogram,
    singleton: presentation.singleton,
    component,
    localization: {
      sourceLocale: presentation.sourceLocale,
      bundledLocales: [presentation.sourceLocale, ...Object.keys(presentation.translations)],
      packPolicy: "component-scoped",
    },
    requiredCapabilities: [],
    optionalCapabilities: [],
    panels: [{
      kind: "extension",
      extensionId: component.id,
      label: component.title,
      title: component.title,
      body: "",
    }],
  });
  return Object.freeze({
    ...app,
    presentation: Object.freeze({
      sourceLocale: presentation.sourceLocale,
      source: Object.freeze({ title: component.title, description: presentation.description }),
      translations: presentation.translations,
    }),
  });
}

export function externalAppCopy(app, locale) {
  if (!app?.presentation || typeof app.presentation !== "object") {
    throw new TypeError("External app presentation metadata is missing");
  }
  // Fallback policy is base-language only, not full BCP 47: a regional
  // locale falls back to its base language (pt-BR -> pt) before the source
  // copy, so a regional caller never silently loses a translation. There is
  // no reverse fallback (locale "en" does not use an "en-US" translation)
  // and no intermediate script step ("zh-Hans-CN" goes straight to "zh").
  const baseLocale = typeof locale === "string" ? locale.split(/[-_]/)[0] : null;
  const translated = app.presentation.translations?.[locale]
    ?? (baseLocale && baseLocale !== locale
      ? app.presentation.translations?.[baseLocale] ?? null
      : null);
  return Object.freeze({
    title: translated?.title ?? app.presentation.source.title,
    description: translated?.description ?? app.presentation.source.description,
  });
}
