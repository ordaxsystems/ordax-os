import { defineFirstPartyApp } from "../../../contracts/first-party-app.mjs";
import { accountComponent } from "../../components/manifests/apps.mjs";

export const accountApp = defineFirstPartyApp({
  id: "account",
  title: "Conta",
  description: "Sua conta OrdaX e seus espaços.",
  monogram: "CO",
  singleton: true,
  component: accountComponent,
  localization: {
    sourceLocale: "pt-BR",
    bundledLocales: ["pt-BR", "en-US"],
    packPolicy: "component-scoped",
  },
  requiredCapabilities: [],
  panels: [
    {
      kind: "extension",
      extensionId: "account-overview",
      label: "Conta",
      title: "Identidade e continuidade",
      body: "Este host não oferece uma integração de identidade para esta Surface.",
    },
  ],
});
