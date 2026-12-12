import {
  SPACE_TYPE_CATALOG_SCHEMA,
  SPACE_TYPE_DEFINITION_SCHEMA,
  validateSpaceTypeCatalog,
} from "../../contracts/space-experience.mjs";

// Canonical UX/semantic registry for Space types. This does not replace Profile Packs:
// manifests remain the owner of technical composition, while this catalog owns domain
// semantics and the allowed projection shape. A declared capability is never availability.
// H3 trigger (owner decision 2026-12-11): navigation/dashboard/card-metric items carry
// raw pt labels with no label_id and stay dormant while Aura (no metrics) is the only
// wired provider. The first transactional provider must add label_id + five-locale keys
// in the same PR, before publishing metrics. Guard: tests/test_space_taxonomy_h3_trigger.mjs.
const rawCatalog = {
  schema: SPACE_TYPE_CATALOG_SCHEMA,
  types: [
    // Zero-component, owner-isolated first Space. No implied apps or grants.
    {
      "schema": "ordax.space-type-definition/2",
      "domain": "general",
      "subtype": "personal",
      "label_id": "space.type.general.personal",
      "lifecycle": "mvp-foundation",
      "profile_bindings": [
        "pessoal-basico",
        "pessoal-basico@1"
      ],
      "creation_default_profile": {
        "slug": "pessoal-basico",
        "version": 1
      },
      "capabilities": [
        "aura"
      ],
      "navigation": [
        {
          "id": "overview",
          "capability": null,
          "label": "Visao geral"
        },
        {
          "id": "settings",
          "capability": null,
          "label": "Configuracoes"
        }
      ],
      "dashboard": [],
      "card_metrics": [],
      "aura": {
        "capability": "aura",
        "scope": "current-space-only"
      },
      "resources": []
    },
    {
      schema: SPACE_TYPE_DEFINITION_SCHEMA,
      domain: "food",
      subtype: "pizzeria",
      label_id: "space.type.food.pizzeria",
      lifecycle: "mvp-foundation",
      profile_bindings: ["pizzaria-br", "pizzaria-br@1"],
      creation_default_profile: { slug: "pizzaria-br", version: 1 },
      capabilities: [
        "orders", "tables", "delivery", "menu", "inventory", "customers", "payments",
        "finance", "team", "reports", "reservations", "offers", "aura",
      ],
      navigation: [
        { id: "overview", capability: null, label: "Visão geral" },
        { id: "orders", capability: "orders", label: "Pedidos" },
        // KDS is a Food module under the same canonical orders capability,
        // not a second installed app or another provider/storage owner.
        { id: "kitchen", capability: "orders", label: "Cozinha (KDS)" },
        { id: "tables", capability: "tables", label: "Mesas e Salão" },
        { id: "delivery", capability: "delivery", label: "Delivery e Retirada" },
        { id: "menu", capability: "menu", label: "Cardápio" },
        { id: "inventory", capability: "inventory", label: "Estoque" },
        { id: "customers", capability: "customers", label: "Clientes" },
        { id: "reservations", capability: "reservations", label: "Reservas" },
        { id: "finance", capability: "finance", label: "Financeiro" },
        { id: "team", capability: "team", label: "Equipe" },
        { id: "reports", capability: "reports", label: "Relatórios" },
        { id: "offers", capability: "offers", label: "Ofertas e Marketing" },
        { id: "settings", capability: null, label: "Configurações" },
      ],
      dashboard: [
        { id: "orders.today", capability: "orders", label: "Pedidos hoje" },
        { id: "orders.realtime", capability: "orders", label: "Pedidos em tempo real" },
        { id: "orders.delayed", capability: "orders", label: "Pedidos atrasados" },
        { id: "finance.revenue_today", capability: "finance", label: "Faturamento hoje" },
        { id: "finance.average_ticket", capability: "finance", label: "Ticket médio" },
        { id: "tables.occupancy", capability: "tables", label: "Ocupação das mesas" },
        { id: "delivery.active", capability: "delivery", label: "Entregas ativas" },
        { id: "inventory.alerts", capability: "inventory", label: "Alertas de estoque" },
        { id: "menu.top_products", capability: "menu", label: "Produtos mais pedidos" },
        { id: "aura.summary", capability: "aura", label: "Aura — atenção" },
      ],
      card_metrics: ["orders.today", "tables.occupancy", "finance.revenue_today"],
      aura: { capability: "aura", scope: "current-space-only" },
      resources: [],
    },
    {
      schema: SPACE_TYPE_DEFINITION_SCHEMA,
      domain: "fabrication",
      subtype: "3d-printing",
      label_id: "space.type.fabrication.3d-printing",
      lifecycle: "mvp-foundation",
      profile_bindings: ["impressao-3d-br", "impressao-3d-br@1"],
      creation_default_profile: { slug: "impressao-3d-br", version: 1 },
      capabilities: [
        "orders", "quotes", "models", "files", "jobs", "printers", "print_queue", "materials",
        "inventory", "customers", "quality", "maintenance", "finance", "team", "reports",
        "deliveries", "aura",
      ],
      navigation: [
        { id: "overview", capability: null, label: "Visão geral" },
        { id: "orders", capability: "orders", label: "Pedidos" },
        { id: "quotes", capability: "quotes", label: "Orçamentos" },
        { id: "models", capability: "models", label: "Modelos" },
        { id: "files", capability: "files", label: "Arquivos" },
        { id: "printers", capability: "printers", label: "Impressoras" },
        { id: "print_queue", capability: "print_queue", label: "Fila de impressão" },
        { id: "materials", capability: "materials", label: "Materiais e Estoque" },
        { id: "quality", capability: "quality", label: "Qualidade" },
        { id: "maintenance", capability: "maintenance", label: "Manutenção" },
        { id: "customers", capability: "customers", label: "Clientes" },
        { id: "finance", capability: "finance", label: "Financeiro" },
        { id: "team", capability: "team", label: "Equipe" },
        { id: "reports", capability: "reports", label: "Relatórios" },
        { id: "settings", capability: null, label: "Configurações" },
      ],
      dashboard: [
        { id: "orders.today", capability: "orders", label: "Pedidos hoje" },
        { id: "finance.revenue_today", capability: "finance", label: "Faturamento hoje" },
        { id: "printers.active", capability: "printers", label: "Impressoras ativas" },
        { id: "printers.status", capability: "printers", label: "Estado das impressoras" },
        { id: "jobs.queue", capability: "jobs", label: "Fila de jobs" },
        { id: "jobs.completed_today", capability: "jobs", label: "Jobs concluídos hoje" },
        { id: "jobs.average_duration", capability: "jobs", label: "Duração média dos jobs" },
        { id: "models.active", capability: "models", label: "Modelos ativos" },
        { id: "materials.alerts", capability: "materials", label: "Alertas de materiais" },
        { id: "quality.failures", capability: "quality", label: "Falhas de qualidade" },
        { id: "aura.summary", capability: "aura", label: "Aura — atenção" },
      ],
      card_metrics: ["jobs.queue", "printers.active", "models.active", "materials.alerts"],
      aura: { capability: "aura", scope: "current-space-only" },
      resources: [
        { kind: "job", multiplicity: "many", owner: "fabrication", open_with: null },
      ],
    },
    {
      schema: SPACE_TYPE_DEFINITION_SCHEMA,
      domain: "product-operations",
      subtype: "territorial-platform",
      label_id: "space.type.product-operations.territorial-platform",
      lifecycle: "deferred",
      profile_bindings: [],
      capabilities: [
        "users", "businesses", "requests", "claims", "territories", "subscriptions", "payments",
        "moderation", "support", "analytics", "reports", "messages", "offers", "jobs_publications",
        "orders_public", "team", "aura",
      ],
      navigation: [
        { id: "overview", capability: null, label: "Visão geral" },
        { id: "users", capability: "users", label: "Usuários" },
        { id: "businesses", capability: "businesses", label: "Empresas" },
        { id: "requests", capability: "requests", label: "Solicitações" },
        { id: "claims", capability: "claims", label: "Claims" },
        { id: "territories", capability: "territories", label: "Territórios" },
        { id: "subscriptions", capability: "subscriptions", label: "Assinaturas" },
        { id: "payments", capability: "payments", label: "Pagamentos" },
        { id: "orders", capability: "orders_public", label: "Pedidos" },
        { id: "offers", capability: "offers", label: "Ofertas" },
        { id: "jobs", capability: "jobs_publications", label: "Vagas" },
        { id: "messages", capability: "messages", label: "Mensagens" },
        { id: "moderation", capability: "moderation", label: "Moderação" },
        { id: "support", capability: "support", label: "Suporte" },
        { id: "reports", capability: "reports", label: "Relatórios" },
        { id: "team", capability: "team", label: "Equipe" },
        { id: "settings", capability: null, label: "Configurações" },
      ],
      dashboard: [
        { id: "users.total", capability: "users", label: "Usuários" },
        { id: "users.growth", capability: "users", label: "Crescimento de usuários" },
        { id: "businesses.active", capability: "businesses", label: "Empresas ativas" },
        { id: "businesses.pending", capability: "businesses", label: "Empresas pendentes" },
        { id: "requests.pending", capability: "requests", label: "Solicitações pendentes" },
        { id: "claims.pending", capability: "claims", label: "Claims pendentes" },
        { id: "subscriptions.active", capability: "subscriptions", label: "Assinaturas ativas" },
        { id: "subscriptions.churn", capability: "subscriptions", label: "Churn" },
        { id: "payments.revenue_month", capability: "payments", label: "Receita no mês" },
        { id: "moderation.pending", capability: "moderation", label: "Moderação pendente" },
        { id: "territories.growth", capability: "territories", label: "Crescimento territorial" },
        { id: "orders.today", capability: "orders_public", label: "Pedidos hoje" },
        { id: "offers.active", capability: "offers", label: "Ofertas ativas" },
        { id: "aura.summary", capability: "aura", label: "Aura — atenção" },
      ],
      card_metrics: ["users.total", "businesses.active", "requests.pending"],
      aura: { capability: "aura", scope: "current-space-only" },
      resources: [],
    },
    {
      schema: SPACE_TYPE_DEFINITION_SCHEMA,
      domain: "education",
      subtype: "school",
      label_id: "space.type.education.school",
      lifecycle: "deferred",
      profile_bindings: [],
      capabilities: [
        "students", "guardians", "teachers", "classes", "subjects", "attendance", "grades",
        "report_cards", "activities", "authorizations", "meetings", "calendar", "documents",
        "billing", "payments", "transport", "notifications", "team", "reports", "aura",
      ],
      navigation: [
        { id: "overview", capability: null, label: "Visão geral" },
        { id: "students", capability: "students", label: "Alunos" },
        { id: "guardians", capability: "guardians", label: "Responsáveis" },
        { id: "teachers", capability: "teachers", label: "Professores" },
        { id: "classes", capability: "classes", label: "Turmas" },
        { id: "subjects", capability: "subjects", label: "Disciplinas" },
        { id: "attendance", capability: "attendance", label: "Frequência" },
        { id: "grades", capability: "grades", label: "Notas e Boletins" },
        { id: "activities", capability: "activities", label: "Atividades" },
        { id: "authorizations", capability: "authorizations", label: "Autorizações" },
        { id: "meetings", capability: "meetings", label: "Reuniões" },
        { id: "calendar", capability: "calendar", label: "Calendário" },
        { id: "documents", capability: "documents", label: "Documentos" },
        { id: "billing", capability: "billing", label: "Financeiro" },
        { id: "transport", capability: "transport", label: "Transporte" },
        { id: "reports", capability: "reports", label: "Relatórios" },
        { id: "team", capability: "team", label: "Equipe" },
        { id: "settings", capability: null, label: "Configurações" },
      ],
      dashboard: [
        { id: "students.total", capability: "students", label: "Alunos" },
        { id: "attendance.today", capability: "attendance", label: "Presença hoje" },
        { id: "attendance.alerts", capability: "attendance", label: "Alertas de frequência" },
        { id: "grades.pending", capability: "grades", label: "Notas pendentes" },
        { id: "authorizations.pending", capability: "authorizations", label: "Autorizações pendentes" },
        { id: "meetings.upcoming", capability: "meetings", label: "Próximas reuniões" },
        { id: "billing.open", capability: "billing", label: "Cobranças em aberto" },
        { id: "transport.active", capability: "transport", label: "Transporte ativo" },
        { id: "notices.recent", capability: "notifications", label: "Comunicados recentes" },
        { id: "aura.summary", capability: "aura", label: "Aura — atenção" },
      ],
      card_metrics: ["students.total", "attendance.today", "authorizations.pending"],
      aura: { capability: "aura", scope: "current-space-only" },
      resources: [],
    },
    {
      schema: SPACE_TYPE_DEFINITION_SCHEMA,
      domain: "development",
      subtype: "software",
      label_id: "space.type.development.software",
      lifecycle: "deferred",
      profile_bindings: ["developer", "developer@1"],
      capabilities: [
        "projects", "repositories", "files", "tasks", "docs", "issues", "pull_requests", "tests",
        "ci", "environments", "previews", "deployments", "logs", "integrations", "aura",
      ],
      navigation: [
        { id: "overview", capability: null, label: "Visão geral" },
        { id: "projects", capability: "projects", label: "Projetos" },
        { id: "code", capability: "repositories", label: "Código" },
        { id: "tasks", capability: "tasks", label: "Tarefas" },
        { id: "issues", capability: "issues", label: "Issues" },
        { id: "pull_requests", capability: "pull_requests", label: "Pull Requests" },
        { id: "tests", capability: "tests", label: "Testes" },
        { id: "environments", capability: "environments", label: "Ambientes" },
        { id: "deployments", capability: "deployments", label: "Deploys" },
        { id: "logs", capability: "logs", label: "Logs" },
        { id: "docs", capability: "docs", label: "Documentação" },
        { id: "files", capability: "files", label: "Arquivos" },
        { id: "integrations", capability: "integrations", label: "Integrações" },
        { id: "settings", capability: null, label: "Configurações" },
      ],
      dashboard: [
        { id: "projects.total", capability: "projects", label: "Projetos" },
        { id: "pull_requests.open", capability: "pull_requests", label: "PRs abertos" },
        { id: "ci.active", capability: "ci", label: "Builds em execução" },
        { id: "deployments.active", capability: "deployments", label: "Deploys ativos" },
        { id: "aura.summary", capability: "aura", label: "Aura — atenção" },
      ],
      card_metrics: ["projects.total", "pull_requests.open", "ci.active", "deployments.active"],
      aura: { capability: "aura", scope: "current-space-only" },
      resources: [
        { kind: "project", multiplicity: "many", owner: "space", open_with: "studio" },
      ],
    },
  ],
};

export const SPACE_TYPE_CATALOG = validateSpaceTypeCatalog(rawCatalog);

export function getSpaceType(domain, subtype) {
  return SPACE_TYPE_CATALOG.types.find((type) => type.domain === domain && type.subtype === subtype) ?? null;
}

export function getSpaceTypeByProfile(profilePack) {
  if (typeof profilePack !== "string" || !profilePack) return null;
  return SPACE_TYPE_CATALOG.types.find((type) => type.profileBindings.includes(profilePack)) ?? null;
}
