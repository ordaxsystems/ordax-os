import { LayoutDashboard, UserRound, Crown, ChartNoAxesCombined, CreditCard, ShieldCheck, MonitorSmartphone, Fingerprint, SlidersHorizontal, CircleHelp, History } from 'lucide-react';
export const account = { connection: 'unavailable' as const, profile: null, subscription: null, usage: null, invoices: [] as never[], sessions: [] as never[] };

type Translate = (id: string) => string;

// Section copy is message ids, resolved at render with the caller's
// translator (useWebI18n().t). Exact existing catalog ids are reused where
// the pt-BR copy already matches (overview title, personal-data title);
// the rest live under web.account.* in the surface catalog.
export const sections = [
  { path: '/', titleId: 'account.section.overview', icon: LayoutDashboard, descriptionId: 'web.account.section.overview.description' },
  { path: '/dados-pessoais', titleId: 'meridian.text.0109', icon: UserRound, descriptionId: 'web.account.section.personalData.description' },
  { path: '/assinatura', titleId: 'web.account.section.subscription.title', icon: Crown, descriptionId: 'web.account.section.subscription.description' },
  { path: '/consumo', titleId: 'web.account.section.usage.title', icon: ChartNoAxesCombined, descriptionId: 'web.account.section.usage.description' },
  { path: '/faturamento', titleId: 'web.account.section.billing.title', icon: CreditCard, descriptionId: 'web.account.section.billing.description' },
  { path: '/seguranca', titleId: 'web.account.section.security.title', icon: ShieldCheck, descriptionId: 'web.account.section.security.description' },
  { path: '/dispositivos', titleId: 'web.account.section.devices.title', icon: MonitorSmartphone, descriptionId: 'web.account.section.devices.description' },
  { path: '/privacidade', titleId: 'web.account.section.privacy.title', icon: Fingerprint, descriptionId: 'web.account.section.privacy.description' },
  { path: '/preferencias', titleId: 'web.account.section.preferences.title', icon: SlidersHorizontal, descriptionId: 'web.account.section.preferences.description' },
  { path: '/atividade', titleId: 'web.account.section.activity.title', icon: History, descriptionId: 'web.account.section.activity.description' },
  { path: '/suporte', titleId: 'web.account.section.support.title', icon: CircleHelp, descriptionId: 'web.account.section.support.description' },
] as const;
export type AccountPath = typeof sections[number]['path'];
export function localizeAccountSections(translate: Translate) {
  return sections.map((section) => ({
    path: section.path,
    title: translate(section.titleId),
    icon: section.icon,
    description: translate(section.descriptionId),
  }));
}
export function getAccountSummary() { return { plan: account.subscription, usage: account.usage, nextCharge: null, authenticated: account.profile !== null }; }
export const unavailableMessageId = 'web.account.unavailable';
export type ServiceStatus = 'unavailable' | 'connected';
/** SSOT: official owner and capabilities that power each account section.
 * Owner/capability values are message ids, resolved with a translator. */
export const sectionServices: Partial<Record<AccountPath, { ownerId: string; status: ServiceStatus; capabilityIds: string[] }>> = {
  '/': { ownerId: 'web.account.owner.identityAndAccount', status: 'unavailable', capabilityIds: ['web.account.capability.authenticatedProfile', 'web.account.capability.planSummary', 'web.account.capability.usageIndicators'] },
  '/dados-pessoais': { ownerId: 'web.account.owner.identity', status: 'unavailable', capabilityIds: ['web.account.capability.profileRead', 'web.account.capability.registrationEdit', 'web.account.capability.profilePhoto'] },
  '/assinatura': { ownerId: 'web.account.owner.subscriptions', status: 'unavailable', capabilityIds: ['web.account.capability.contractedPlan', 'web.account.capability.officialPlanCatalog', 'web.account.capability.changeAndCancel'] },
  '/consumo': { ownerId: 'web.account.owner.metering', status: 'unavailable', capabilityIds: ['web.account.capability.aiCredits', 'system.section.storage', 'web.account.capability.apiCalls', 'web.account.capability.historyByPeriod'] },
  '/faturamento': { ownerId: 'web.account.owner.billing', status: 'unavailable', capabilityIds: ['web.account.capability.paymentMethods', 'web.account.capability.invoicesReceipts', 'web.account.capability.taxData'] },
  '/seguranca': { ownerId: 'web.account.owner.identity', status: 'unavailable', capabilityIds: ['account.credentials.password', 'web.account.capability.twoFactor', 'meridian.text.0116', 'web.account.capability.accessEvents'] },
  '/dispositivos': { ownerId: 'web.account.owner.sessionsDevices', status: 'unavailable', capabilityIds: ['web.account.capability.activeSessions', 'web.account.capability.osDevices', 'web.account.capability.remoteSignOut'] },
  '/privacidade': { ownerId: 'web.account.owner.privacy', status: 'unavailable', capabilityIds: ['web.account.capability.dataExport', 'web.account.capability.consents', 'web.account.capability.accountDeletion'] },
  '/atividade': { ownerId: 'web.account.owner.audit', status: 'unavailable', capabilityIds: ['web.account.capability.accessEvents', 'web.account.capability.accountChanges', 'web.account.capability.periodFilters'] },
  '/preferencias': { ownerId: 'web.account.owner.preferences', status: 'unavailable', capabilityIds: ['web.account.capability.portalLanguage', 'web.account.capability.portalAppearance', 'web.account.capability.communications'] },
  // The help center itself is served by the portal (static answers); only
  // the support contact channel is still unavailable, so no Surface copy
  // may promise sending a request or receiving an answer.
  '/suporte': { ownerId: 'web.account.owner.support', status: 'unavailable', capabilityIds: ['web.account.capability.supportChannel'] },
};
export function localizeSectionServices(translate: Translate) {
  return Object.fromEntries(Object.entries(sectionServices).map(([path, service]) => [path, {
    owner: translate(service.ownerId),
    status: service.status,
    capabilities: service.capabilityIds.map((id) => translate(id)),
  }]));
}
