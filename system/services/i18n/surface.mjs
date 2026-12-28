import {MERIDIAN_SOURCE_MESSAGES, MERIDIAN_ENGLISH_MESSAGES} from "./catalog/meridian.mjs";
import { SIDEBAR_SOURCE_MESSAGES, SIDEBAR_ENGLISH_MESSAGES } from "./catalog/sidebar.mjs";
import {
  SURFACE_BOOT_SOURCE_MESSAGES,
  SURFACE_BOOT_ENGLISH_MESSAGES,
} from "./catalog/boot.mjs";
import { LOCALIZATION_SCHEMA, assertLocalizationPort } from "../../contracts/localization.mjs";
import { createLocaleProfile } from "../../contracts/locale-profile.mjs";
import { assertPreferenceRuntimePort } from "../../contracts/preference-runtime.mjs";
import { REGIONAL_LOCALE_PREFERENCE_ID } from "../preferences/regional.mjs";
import { interpolateLocalizationMessage } from "./interpolation.mjs";
import { SETTINGS_SOURCE_MESSAGES, SETTINGS_ENGLISH_MESSAGES } from "./catalog/settings.mjs";
import { STORE_SOURCE_MESSAGES, STORE_ENGLISH_MESSAGES } from "./catalog/store.mjs";
import { SYSTEM_SOURCE_MESSAGES, SYSTEM_ENGLISH_MESSAGES } from "./catalog/system.mjs";
import { SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES, SYSTEM_DIAGNOSTICS_ENGLISH_MESSAGES } from "./catalog/system-diagnostics.mjs";
import { ACCOUNT_SOURCE_MESSAGES, ACCOUNT_ENGLISH_MESSAGES } from "./catalog/account.mjs";
import { NETWORK_SOURCE_MESSAGES, NETWORK_ENGLISH_MESSAGES } from "./catalog/network.mjs";
import { POWER_SOURCE_MESSAGES, POWER_ENGLISH_MESSAGES } from "./catalog/power.mjs";
import { NOTIFICATIONS_SOURCE_MESSAGES, NOTIFICATIONS_ENGLISH_MESSAGES } from "./catalog/notifications.mjs";
import { LOCAL_SESSION_SOURCE_MESSAGES, LOCAL_SESSION_ENGLISH_MESSAGES } from "./catalog/local-session.mjs";
import { OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES, OWNER_TERMINAL_MEDIA_ENGLISH_MESSAGES } from "./catalog/owner-terminal-media.mjs";
import { OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES, OWNER_ACCESSIBILITY_BLUETOOTH_ENGLISH_MESSAGES } from "./catalog/owner-accessibility-bluetooth.mjs";
import { OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES, OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES } from "./catalog/owner-devtools-apps-vault.mjs";
import { OWNER_SYSTEM_PANELS_SOURCE_MESSAGES, OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES } from "./catalog/owner-system-panels.mjs";
import { WEB_DESKTOP_HOME_SOURCE_MESSAGES, WEB_DESKTOP_HOME_ENGLISH_MESSAGES } from "./catalog/web-desktop-home.mjs";
import { WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES, WEB_PROFILE_LAUNCHER_ENGLISH_MESSAGES } from "./catalog/web-profile-launcher.mjs";
import { WEB_CENTRAL_SOURCE_MESSAGES, WEB_CENTRAL_ENGLISH_MESSAGES } from "./catalog/web-central.mjs";
import { WEB_HOME_SPACES_SOURCE_MESSAGES, WEB_HOME_SPACES_ENGLISH_MESSAGES } from "./catalog/web-home-spaces.mjs";
import { WEB_AURA_SOURCE_MESSAGES, WEB_AURA_ENGLISH_MESSAGES } from "./catalog/web-aura.mjs";
import { WEB_SHELL_SOURCE_MESSAGES, WEB_SHELL_ENGLISH_MESSAGES } from "./catalog/web-shell.mjs";
import { WEB_STORE_ACCOUNT_SOURCE_MESSAGES, WEB_STORE_ACCOUNT_ENGLISH_MESSAGES } from "./catalog/web-store-account.mjs";

export const SURFACE_SOURCE_LOCALE = "pt-BR";
export const SURFACE_COMPLETE_LOCALES = Object.freeze(["pt-BR", "en-US"]);
export const SURFACE_ENGLISH_TARGET_LOCALE = "en-US";

const SOURCE = Object.freeze({
  ...MERIDIAN_SOURCE_MESSAGES,
  ...SIDEBAR_SOURCE_MESSAGES,
  "shell.rail.aria": "Aplicativos principais",
  "shell.theme.toggle": "Alternar tema",
  "shell.destination.home": "Início",
  "shell.destination.spaces": "Espaços",
  "shell.destination.apps": "Aplicativos",
  "shell.destination.devices": "Dispositivos",
  "shell.destination.store": "Loja",
  "shell.home.title": "Visão geral",
  "shell.profile.open": "Abrir meu perfil",
  "shell.sidebar.expand": "Expandir sidebar",
  "shell.sidebar.collapse": "Recolher sidebar",
  "shell.presentation.desktop": "Abrir área de trabalho",
  "shell.presentation.central": "Abrir Central",
  "shell.presentation.centralTitle": "Central",
  "shell.presentation.shortcuts": "Atalhos da área de trabalho",
  "shell.desktop.appsShortcut": "Aplicativos",
  "shell.home.greeting.morning": "Bom dia.",
  "shell.home.greeting.afternoon": "Boa tarde.",
  "shell.home.greeting.evening": "Boa noite.",
  "shell.home.tagline": "Retome seu trabalho ou encontre um aplicativo.",
  "shell.home.spacePicker.aria": "Contexto autorizado desta sessão",
  "shell.home.spacePicker.label": "SEU CONTEXTO",
  "shell.home.spacePicker.empty": "Nenhum Space nesta conta ainda.",
  "shell.home.spacePicker.emptyDetail": "A criação de Spaces ainda não está conectada nesta sessão. Consulte Espaços para acompanhar.",
  "shell.home.spacePicker.offline": "Sem conexão",
  "shell.home.spacePicker.choose": "Escolher um Space",
  "shell.home.spacePicker.loading": "Consultando Spaces",
  "shell.home.spacePicker.note": "Seleção nesta página; recarregar exige escolher novamente.",
  "shell.home.spacePicker.manage": "Gerenciar meus Spaces",
  "shell.home.spacePicker.consult": "Consultar Espaços",
  "shell.home.spacePicker.error.offline": "Reconecte para selecionar um Space.",
  "shell.home.spacePicker.error.contextChanged": "O contexto da conta mudou. Atualize seus Spaces para continuar.",
  "shell.home.spacePicker.error.failed": "Não foi possível selecionar este Space. Consulte seus Spaces e tente novamente.",
  "shell.home.quickDescription": "Suas ferramentas do dia a dia.",
  "shell.home.explore.title": "Outros recursos",
  "shell.home.explore.description": "Dispositivos, perfis e Loja, quando precisar.",
  "shell.home.explore.spaces": "Um contexto para cada projeto ou negócio.",
  "shell.home.explore.profiles": "Ferramentas para o seu jeito de trabalhar.",
  "shell.home.explore.devices": "Consulte e gerencie seus dispositivos.",
  "shell.home.explore.store": "Descubra aplicativos e novos recursos.",
  "shell.home.system": "Sistema e atualizações",
  "shell.home.preview.dismiss": "Fechar aviso",
  "shell.home.preview.badge": "Exemplo",
  "shell.home.preview.seeAll": "Ver todos",
  "shell.home.preview.resume": "Continue de onde parou",
  "shell.home.preview.modelDetail": "Editado há 2 horas",
  "shell.home.preview.cityDetail": "Última atividade hoje, 16:20",
  "shell.home.preview.worldDetail": "Última atividade hoje, 11:45",
  "shell.home.preview.projectsNote": "Projetos ilustrativos · sem conexão com seus arquivos.",
  "home.quick.title": "Acesso rápido",
  "home.quick.apps": "Aplicativos",
  "home.quick.spaces": "Espaços",
  "home.quick.system": "Sistema",
  "home.quick.network": "Rede",
  "home.windows.title": "Janelas abertas",
  "home.windows.active": "Em uso",
  "home.windows.minimized": "Minimizada",
  "home.windows.open": "Aberta",
  "home.status.title": "Estado do OrdaX",
  "home.status.expand": "Ver detalhes",
  "home.status.collapse": "Ocultar detalhes",
  "home.status.connection.attention": "Atenção",
  "home.status.note.attention": "Confira os serviços que precisam de atenção ou estão em andamento.",
  "home.status.network.label": "Rede",
  "home.status.account.label": "Conta OrdaX",
  "home.status.sync.label": "Sincronização",
  "home.status.storage.label": "Armazenamento",
  "home.status.updates.label": "Atualizações",
  "home.space.title": "Seu espaço atual",
  "home.space.loading": "Carregando",
  "home.space.loadingKind": "Lendo o contexto atual",
  "home.space.unavailable": "Space indisponível",
  "home.space.unavailableDetail": "A leitura do contexto não está disponível neste dispositivo.",
  "home.space.unselected": "Selecione um espaço",
  "home.space.unselectedDetail": "Escolha onde você quer trabalhar.",
  "home.space.stateSelected": "Em uso",
  "home.space.stateUnselected": "Não selecionado",
  "home.space.stateUnavailable": "Indisponível",
  "home.status.loading": "Carregando",
  "home.status.unavailable": "Indisponível",
  "home.status.connection.ready": "Serviços locais",
  "home.status.connection.partial": "Leitura parcial",
  "home.status.connection.unavailable": "Serviços indisponíveis",
  "home.status.note.loading": "Lendo os serviços nativos deste dispositivo.",
  "home.status.note.ready": "Estado fornecido pelos serviços locais do OrdaX.",
  "home.status.note.partial": "Alguns serviços do dispositivo não estão disponíveis no momento.",
  "home.status.note.unavailable": "Os serviços nativos não estão disponíveis neste ambiente.",
  "home.status.network.wifi": "Wi-Fi conectado",
  "home.status.network.ethernet": "Ethernet conectada",
  "home.status.network.connected": "Conectada",
  "home.status.network.none": "Nenhuma interface",
  "home.status.network.unknown": "Estado desconhecido",
  "home.status.network.disconnected": "Sem conexão",
  "home.status.account.connected": "Conectada",
  "home.status.account.signedOut": "Sem conta",
  "home.status.sync.current": "Sem pendências",
  "home.status.sync.waiting": "Aguardando serviço",
  "home.status.sync.pendingOne": "item pendente",
  "home.status.sync.pendingMany": "itens pendentes",
  "home.status.updates.active": "Em execução",
  "home.status.updates.applied": "Aplicada",
  "home.status.updates.checking": "Verificando",
  "home.status.updates.fetching": "Baixando",
  "home.status.updates.validating": "Validando",
  "home.status.updates.activating": "Aplicando",
  "home.status.updates.finalizing": "Finalizando",
  "home.status.updates.waitingPause": "Pronta; entra quando você pausar",
  "home.status.updates.rollback": "Revertida",
  "home.status.updates.blocked": "Bloqueada",
  "home.status.updates.error": "Falha",
  "home.status.updates.networkError": "Sem conexão",
  "home.status.updates.sourceError": "Fonte indisponível",
  "home.status.updates.paused": "Pausada",
  "home.status.updates.basePending": "Base pendente",
  "shell.home.preview.folder.modelsDioramas": "Modelos/Dioramas",
  "shell.home.preview.folder.projectsSalvador": "Projetos/Salvador3D",
  "shell.home.preview.folder.notes": "Notas",
  "shell.home.preview.folder.modelsArea": "Modelos/Área",
  "shell.home.preview.recent": "Arquivos recentes",
  "shell.home.preview.projects": "Projetos e atividades",
  "shell.home.preview.feedback": "Este recurso está em prévia visual. A integração será implementada depois; nenhuma ação foi executada.",
  "shell.home.preview.search": "Buscar aplicativos e destinos…",
  "home.aura.title": "Em que posso te ajudar hoje?",
  "home.aura.description": "Converse, explore ideias e planeje próximos passos com a inteligência local.",
  "shell.home.preview.attach": "Anexar arquivo · prévia",
  "home.aura.status.loading": "Carregando modelo local",
  "home.aura.status.ready": "Disponível · local",
  "home.aura.status.busy": "Processando",
  "home.aura.status.unavailable": "Indisponível",
  "home.aura.note.loading": "Conectando à Intelligence local…",
  "home.aura.note.ready": "Resposta consultiva com modelo local. Aura não executa comandos nem altera seus arquivos.",
  "home.aura.note.busy": "Gerando uma resposta local…",
  "home.aura.note.unavailable": "O modelo local está indisponível. Confira o estado da Aura em Sistema.",
  "home.aura.note.error": "Não foi possível concluir. Seu texto foi preservado para uma nova tentativa.",
  "home.aura.response.title": "Resposta do Aura",
  "home.aura.response.working": "Aura está pensando…",
  "home.aura.response.error": "Não foi possível obter uma resposta. Tente novamente.",
  "home.aura.suggestion.summary": "Resumir um texto",
  "home.aura.suggestion.note": "Organizar uma ideia",
  "home.aura.suggestion.plan": "Planejar meu dia",
  "home.aura.suggestion.image": "Escrever um prompt de imagem",
  "shell.home.preview.apps": "Seus aplicativos",
  "shell.home.preview.app.notes": "Notas",
  "shell.home.preview.app.browser": "Internet",
  "shell.home.preview.app.blender": "Blender",
  "shell.home.preview.app.unity": "Unity",
  "shell.home.preview.app.stlforge": "STLForge",
  "shell.home.preview.add": "Adicionar",
  "shell.home.datetime": "Data e hora",
  "shell.home.quickAccess": "Acesso rápido",
  "shell.home.session.aria": "Sessão e serviços",
  "shell.home.session.native": "Neste computador",
  "shell.home.session.account": "Conta OrdaX",
  "shell.home.session.store": "Loja e recursos",
  "shell.home.session.pending": "Personalizar o sistema",
  "shell.home.aura.aria": "Aura contextual",
  "shell.home.aura.placeholder": "Uma ideia, uma tarefa, um próximo passo…",
  "shell.home.aura.voice": "Interação por voz indisponível neste ambiente",
  "shell.home.aura.send": "Enviar ao Aura",
  "shell.home.loadingDate": "Carregando data…",
  "shell.launcher.command": "Abrir aplicativo…",
  "shell.space.title": "Seus arquivos",
  "shell.space.documents": "Documentos",
  "shell.space.images": "Imagens",
  "shell.space.downloads": "Downloads",
  "shell.slogan": "IDEIAS\nORGANIZAM\nREALIDADES",
  "shell.launcher.dialog": "Abrir aplicativo",
  "shell.launcher.search": "Buscar aplicativos",
  "shell.statusbar.aria": "Estado e áreas da Surface",
  "shell.areas.aria": "Áreas de trabalho",
  "shell.runningApps.aria": "Aplicações abertas",
  "shell.systemStatus.aria": "Estado do sistema",
  "shell.network.quickOpen": "Abrir acesso rápido de Wi-Fi",
  "shell.battery.quickOpen": "Abrir estado da bateria",
  "shell.audio.quickOpen": "Abrir volume",
  "shell.quick.audioKicker": "Som",
  "shell.quick.audio": "Volume",
  "shell.quick.audioClose": "Fechar volume",
  "shell.quick.audioMute": "Silenciar",
  "shell.quick.audioUnmute": "Ativar o som",
  "shell.quick.audioMuted": "Sem som",
  "shell.datetime.quickOpen": "Abrir data e hora",
  "shell.quick.access": "Acesso rápido",
  "shell.quick.wifiClose": "Fechar acesso rápido de Wi-Fi",
  "shell.quick.wifiReading": "Lendo estado do Wi-Fi…",
  "shell.quick.energy": "Energia",
  "shell.quick.battery": "Bateria",
  "shell.quick.batteryClose": "Fechar estado da bateria",
  "shell.quick.batteryReading": "Lendo estado da bateria…",
  "shell.quick.powerSource": "Fonte de energia",
  "shell.quick.checking": "Verificando…",
  "shell.quick.dateTime": "Data e hora",
  "shell.quick.dateTimeClose": "Fechar data e hora",
  "shell.quick.timeZone": "Fuso horário",
  "shell.clock.timeZone": "Fuso horário: {timeZone}",
  ...SURFACE_BOOT_SOURCE_MESSAGES,
  "home.apps.title": "Seus aplicativos",
  "home.apps.openAll": "Ver todos",
  "home.apps.add": "Adicionar",
  "home.continuation.title": "Continue de onde parou",
  "home.continuation.openFiles": "Abrir arquivos",
  "home.continuation.empty": "Os projetos e arquivos que você abrir aparecerão aqui.",
  "home.continuation.activityUnknown": "atividade desconhecida",
  "home.continuation.sessionSuffix": " · somente nesta sessão",
  "home.continuation.projectDetail": "Projeto · {path} · {activity}{persistence}",
  "home.continuation.projectAction": "Continuar projeto {name}",
  "home.continuation.recentDetail": "Arquivo recente · {folder} · {activity}{persistence}",
  "home.continuation.recentAction": "Mostrar {name} em Arquivos",
  "home.pending.heading": "Pendências",
  "home.pending.notifications.title.one": "1 notificação não lida",
  "home.pending.notifications.title.many": "{count} notificações não lidas",
  "home.pending.notifications.detail.center": "Central de Notificações",
  "home.pending.notifications.detail.dnd": "Não perturbe ativo",
  "home.pending.notifications.detail.session": "histórico somente nesta sessão",
  "home.pending.notifications.action.one": "Abrir notificações — 1 não lida",
  "home.pending.notifications.action.many": "Abrir notificações — {count} não lidas",
  "home.pending.sync.title.one": "1 alteração local pendente",
  "home.pending.sync.title.many": "{count} alterações locais pendentes",
  "home.pending.sync.transport.available": "transporte disponível",
  "home.pending.sync.transport.unavailable": "transporte remoto não está ativo",
  "home.pending.sync.account.active": "continuidade de conta ativa",
  "home.pending.sync.account.inactive": "continuidade de conta não está ativa",
  "home.pending.sync.queue.device": "fila salva neste dispositivo",
  "home.pending.sync.queue.session": "fila somente nesta sessão",
  "home.pending.sync.action": "Abrir Conta em Sincronização",

  "surface.connectivity.online": "Online",
  "surface.connectivity.offline": "Offline",
  "surface.connectivity.unknown": "Conectividade desconhecida",
  "surface.area.label": "Área {ordinal}",
  "surface.capability.available": "Disponível",
  "surface.capability.unavailable": "Indisponível neste host",
  "surface.capability.none": "Nenhuma capacidade adicional foi declarada.",
  "surface.window.move": "Mover {app}. Use Alt mais setas ou arraste quando houver espaço.",
  "surface.window.minimize": "Minimizar {app}",
  "surface.window.maximize": "Maximizar {app}",
  "surface.window.restore": "Restaurar {app}",
  "surface.window.close": "Fechar {app}",
  "surface.launcher.open": "Abrir {app}",
  "surface.launcher.unavailable": "{app} indisponível",
  "surface.launcher.requirementsUnavailable": "Capacidades necessárias indisponíveis",
  "surface.launcher.empty": "Nenhum aplicativo encontrado.",
  "surface.dock.restore": "Restaurar {app}",
  "surface.dock.focus": "Focar {app}",
  "surface.area.switch": "Mudar para {area}",
  "surface.area.create": "Criar nova área de trabalho",
  "surface.area.close": "Fechar {area}",
  "surface.network.label": "Rede: {status}",
  "surface.capability.destinationRequired": "Este destino requer o espaço local do usuário.",

  "app.files.title": "Arquivos",
  "app.files.description": "Organize documentos, imagens, downloads e conteúdo persistente do usuário.",
  "app.files.panel.0.label": "Espaço do usuário",
  "app.files.panel.0.title": "Arquivos",
  "app.files.panel.0.body": "Este host não expõe um espaço local de arquivos para esta Surface.",
  "app.notes.title": "Notas",
  "app.notes.description": "Escrita local, projetos, tarefas e referências disponíveis offline.",
  "app.notes.panel.0.label": "Notas",
  "app.notes.panel.0.title": "Seu espaço de escrita",
  "app.notes.panel.0.body": "O espaço local de Notas não está disponível nesta composição.",
  "app.settings.title": "Ajustes",
  "app.settings.description": "Suas preferências: rede, som, tela, aparência e segurança.",
  "app.settings.panel.0.label": "Ajustes",
  "app.settings.panel.0.title": "Preferências do OrdaX",
  "app.settings.panel.0.body": "As preferências desta Surface não estão disponíveis neste host.",
  "app.account.title": "Conta",
  "app.account.description": "Sua conta OrdaX e seus espaços.",
  "app.account.panel.0.label": "Conta",
  "app.account.panel.0.title": "Identidade e continuidade",
  "app.account.panel.0.body": "Este host não oferece uma integração de identidade para esta Surface.",
  "app.store.title": "Loja",
  "app.store.description": "Encontre e instale aplicativos.",
  "app.store.panel.0.label": "Loja",
  "app.store.panel.0.title": "Aplicativos OrdaX",
  "app.store.panel.0.body": "O catálogo verificado ainda não está disponível neste host.",
  "app.system.title": "Sistema",
  "app.system.description": "Entrega de atualizações, conectividade, armazenamento e diagnóstico.",
  "app.system.panel.0.label": "Sistema",
  "app.system.panel.0.title": "Visão geral",
  "app.system.panel.0.body": "O estado detalhado do sistema não está disponível neste host.",
  ...SETTINGS_SOURCE_MESSAGES,
  ...STORE_SOURCE_MESSAGES,
  ...SYSTEM_SOURCE_MESSAGES,
  ...SYSTEM_DIAGNOSTICS_SOURCE_MESSAGES,
  ...ACCOUNT_SOURCE_MESSAGES,
  ...NETWORK_SOURCE_MESSAGES,
  ...POWER_SOURCE_MESSAGES,
  ...NOTIFICATIONS_SOURCE_MESSAGES,
  ...LOCAL_SESSION_SOURCE_MESSAGES,
  ...OWNER_TERMINAL_MEDIA_SOURCE_MESSAGES,
  ...OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES,
  ...OWNER_DEVTOOLS_APPS_VAULT_SOURCE_MESSAGES,
  ...OWNER_SYSTEM_PANELS_SOURCE_MESSAGES,
  ...WEB_DESKTOP_HOME_SOURCE_MESSAGES,
  ...WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES,
  ...WEB_CENTRAL_SOURCE_MESSAGES,
  ...WEB_HOME_SPACES_SOURCE_MESSAGES,
  ...WEB_AURA_SOURCE_MESSAGES,
  ...WEB_SHELL_SOURCE_MESSAGES,
  ...WEB_STORE_ACCOUNT_SOURCE_MESSAGES
});

const ENGLISH = Object.freeze({
  ...MERIDIAN_ENGLISH_MESSAGES,
  ...SIDEBAR_ENGLISH_MESSAGES,
  "shell.rail.aria": "Main applications",
  "shell.theme.toggle": "Toggle theme",
  "shell.destination.home": "Home",
  "shell.destination.spaces": "Spaces",
  "shell.destination.apps": "Applications",
  "shell.destination.devices": "Devices",
  "shell.destination.store": "Store",
  "shell.home.title": "Overview",
  "shell.profile.open": "Open my profile",
  "shell.sidebar.expand": "Expand sidebar",
  "shell.sidebar.collapse": "Collapse sidebar",
  "shell.presentation.desktop": "Open desktop",
  "shell.presentation.central": "Open Central",
  "shell.presentation.centralTitle": "Central",
  "shell.presentation.shortcuts": "Desktop shortcuts",
  "shell.desktop.appsShortcut": "Apps",
  "shell.home.greeting.morning": "Good morning.",
  "shell.home.greeting.afternoon": "Good afternoon.",
  "shell.home.greeting.evening": "Good evening.",
  "shell.home.tagline": "Resume work, find tools and manage your current Space.",
  "shell.home.spacePicker.aria": "Authorized context for this session",
  "shell.home.spacePicker.label": "YOUR CONTEXT",
  "shell.home.spacePicker.empty": "No Space in this account yet.",
  "shell.home.spacePicker.emptyDetail": "Space creation is not connected in this session yet. Check Spaces to follow along.",
  "shell.home.spacePicker.offline": "Offline",
  "shell.home.spacePicker.choose": "Choose a Space",
  "shell.home.spacePicker.loading": "Loading Spaces",
  "shell.home.spacePicker.note": "Selection on this page only; reloading requires choosing again.",
  "shell.home.spacePicker.manage": "Manage my Spaces",
  "shell.home.spacePicker.consult": "View Spaces",
  "shell.home.spacePicker.error.offline": "Reconnect to select a Space.",
  "shell.home.spacePicker.error.contextChanged": "The account context changed. Refresh your Spaces to continue.",
  "shell.home.spacePicker.error.failed": "Could not select this Space. Check your Spaces and try again.",
  "shell.home.quickDescription": "Your everyday tools, close at hand.",
  "shell.home.explore.title": "More resources",
  "shell.home.explore.description": "Devices, profiles and Store when you need them.",
  "shell.home.explore.spaces": "A context for every project or business.",
  "shell.home.explore.profiles": "Tools for the way you work.",
  "shell.home.explore.devices": "View and manage your devices.",
  "shell.home.explore.store": "Discover apps and new capabilities.",
  "shell.home.system": "System and updates",
  "shell.home.preview.dismiss": "Dismiss notice",
  "shell.home.preview.badge": "Example",
  "shell.home.preview.seeAll": "View all",
  "shell.home.preview.resume": "Pick up where you left off",
  "shell.home.preview.modelDetail": "Edited 2 hours ago",
  "shell.home.preview.cityDetail": "Last activity today, 16:20",
  "shell.home.preview.worldDetail": "Last activity today, 11:45",
  "shell.home.preview.projectsNote": "Illustrative projects · not connected to your files.",
  "home.quick.title": "Quick access",
  "home.quick.apps": "Apps",
  "home.quick.spaces": "Spaces",
  "home.quick.system": "System",
  "home.quick.network": "Network",
  "home.windows.title": "Open windows",
  "home.windows.active": "In use",
  "home.windows.minimized": "Minimized",
  "home.windows.open": "Open",
  "home.status.title": "OrdaX status",
  "home.status.expand": "View details",
  "home.status.collapse": "Hide details",
  "home.status.connection.attention": "Attention",
  "home.status.note.attention": "Review services needing attention or still in progress.",
  "home.status.network.label": "Network",
  "home.status.account.label": "OrdaX Account",
  "home.status.sync.label": "Sync",
  "home.status.storage.label": "Storage",
  "home.status.updates.label": "Updates",
  "home.space.title": "Your current Space",
  "home.space.loading": "Loading",
  "home.space.loadingKind": "Reading current context",
  "home.space.unavailable": "Space unavailable",
  "home.space.unavailableDetail": "Context is unavailable on this device.",
  "home.space.unselected": "Choose a Space",
  "home.space.unselectedDetail": "No context is currently in use.",
  "home.space.stateSelected": "In use",
  "home.space.stateUnselected": "Not selected",
  "home.space.stateUnavailable": "Unavailable",
  "home.status.loading": "Loading",
  "home.status.unavailable": "Unavailable",
  "home.status.connection.ready": "Local services",
  "home.status.connection.partial": "Partial data",
  "home.status.connection.unavailable": "Services unavailable",
  "home.status.note.loading": "Reading this device's native services.",
  "home.status.note.ready": "Status supplied by local OrdaX services.",
  "home.status.note.partial": "Some device services are currently unavailable.",
  "home.status.note.unavailable": "Native services are unavailable in this environment.",
  "home.status.network.wifi": "Wi-Fi connected",
  "home.status.network.ethernet": "Ethernet connected",
  "home.status.network.connected": "Connected",
  "home.status.network.none": "No interface",
  "home.status.network.unknown": "Unknown state",
  "home.status.network.disconnected": "Disconnected",
  "home.status.account.connected": "Connected",
  "home.status.account.signedOut": "No account",
  "home.status.sync.current": "No pending changes",
  "home.status.sync.waiting": "Waiting for service",
  "home.status.sync.pendingOne": "pending item",
  "home.status.sync.pendingMany": "pending items",
  "home.status.updates.active": "Running",
  "home.status.updates.applied": "Applied",
  "home.status.updates.checking": "Checking",
  "home.status.updates.fetching": "Downloading",
  "home.status.updates.validating": "Validating",
  "home.status.updates.activating": "Applying",
  "home.status.updates.finalizing": "Finalizing",
  "home.status.updates.waitingPause": "Ready; applies when you pause",
  "home.status.updates.rollback": "Rolled back",
  "home.status.updates.blocked": "Blocked",
  "home.status.updates.error": "Failed",
  "home.status.updates.networkError": "No connection",
  "home.status.updates.sourceError": "Source unavailable",
  "home.status.updates.paused": "Paused",
  "home.status.updates.basePending": "Base pending",
  "shell.home.preview.folder.modelsDioramas": "Models/Dioramas",
  "shell.home.preview.folder.projectsSalvador": "Projects/Salvador3D",
  "shell.home.preview.folder.notes": "Notes",
  "shell.home.preview.folder.modelsArea": "Models/Area",
  "shell.home.preview.recent": "Recent files",
  "shell.home.preview.projects": "Projects and activity",
  "shell.home.preview.feedback": "This feature is a visual preview. Integration will follow later; no action was performed.",
  "shell.home.preview.search": "Search apps and destinations…",
  "home.aura.title": "How can I help you today?",
  "home.aura.description": "Explore ideas and plan next steps with local intelligence.",
  "shell.home.preview.attach": "Attach file · preview",
  "home.aura.status.loading": "Loading local model",
  "home.aura.status.ready": "Available · local",
  "home.aura.status.busy": "Processing",
  "home.aura.status.unavailable": "Unavailable",
  "home.aura.note.loading": "Connecting to local Intelligence…",
  "home.aura.note.ready": "Consultative response from the local model. Aura does not run commands or modify files.",
  "home.aura.note.busy": "Generating a local response…",
  "home.aura.note.unavailable": "The local model is unavailable. Check Aura status in System.",
  "home.aura.note.error": "Could not finish. Your text was preserved so you can try again.",
  "home.aura.response.title": "Aura response",
  "home.aura.response.working": "Aura is thinking…",
  "home.aura.response.error": "Could not get a response. Try again.",
  "home.aura.suggestion.summary": "Summarize text",
  "home.aura.suggestion.note": "Organize an idea",
  "home.aura.suggestion.plan": "Plan my day",
  "home.aura.suggestion.image": "Write an image prompt",
  "shell.home.preview.apps": "Your apps",
  "shell.home.preview.app.notes": "Notes",
  "shell.home.preview.app.browser": "Internet",
  "shell.home.preview.app.blender": "Blender",
  "shell.home.preview.app.unity": "Unity",
  "shell.home.preview.app.stlforge": "STLForge",
  "shell.home.preview.add": "Add",
  "shell.home.datetime": "Date and time",
  "shell.home.quickAccess": "Quick access",
  "shell.home.session.aria": "Session and services",
  "shell.home.session.native": "On this computer",
  "shell.home.session.account": "OrdaX Account",
  "shell.home.session.store": "Store and resources",
  "shell.home.session.pending": "Personalize your system",
  "shell.home.aura.aria": "Contextual Aura",
  "shell.home.aura.placeholder": "An idea, a task, a next step…",
  "shell.home.aura.voice": "Voice interaction is unavailable in this environment",
  "shell.home.aura.send": "Send to Aura",
  "shell.home.loadingDate": "Loading date…",
  "shell.launcher.command": "Open application…",
  "shell.space.title": "Your files",
  "shell.space.documents": "Documents",
  "shell.space.images": "Pictures",
  "shell.space.downloads": "Downloads",
  "shell.slogan": "IDEAS\nORGANIZE\nREALITIES",
  "shell.launcher.dialog": "Open application",
  "shell.launcher.search": "Search applications",
  "shell.statusbar.aria": "Surface status and workspaces",
  "shell.areas.aria": "Workspaces",
  "shell.runningApps.aria": "Open applications",
  "shell.systemStatus.aria": "System status",
  "shell.network.quickOpen": "Open Wi-Fi quick access",
  "shell.battery.quickOpen": "Open battery status",
  "shell.audio.quickOpen": "Open volume",
  "shell.quick.audioKicker": "Sound",
  "shell.quick.audio": "Volume",
  "shell.quick.audioClose": "Close volume",
  "shell.quick.audioMute": "Mute",
  "shell.quick.audioUnmute": "Unmute",
  "shell.quick.audioMuted": "Muted",
  "shell.datetime.quickOpen": "Open date and time",
  "shell.quick.access": "Quick access",
  "shell.quick.wifiClose": "Close Wi-Fi quick access",
  "shell.quick.wifiReading": "Reading Wi-Fi status…",
  "shell.quick.energy": "Power",
  "shell.quick.battery": "Battery",
  "shell.quick.batteryClose": "Close battery status",
  "shell.quick.batteryReading": "Reading battery status…",
  "shell.quick.powerSource": "Power source",
  "shell.quick.checking": "Checking…",
  "shell.quick.dateTime": "Date and time",
  "shell.quick.dateTimeClose": "Close date and time",
  "shell.quick.timeZone": "Time zone",
  "shell.clock.timeZone": "Time zone: {timeZone}",
  ...SURFACE_BOOT_ENGLISH_MESSAGES,
  "home.apps.title": "Your apps",
  "home.apps.openAll": "View all",
  "home.apps.add": "Add",
  "home.continuation.title": "Pick up where you left off",
  "home.continuation.openFiles": "Open files",
  "home.continuation.empty": "Projects and files you open will appear here.",
  "home.continuation.activityUnknown": "unknown activity",
  "home.continuation.sessionSuffix": " · this session only",
  "home.continuation.projectDetail": "Project · {path} · {activity}{persistence}",
  "home.continuation.projectAction": "Continue project {name}",
  "home.continuation.recentDetail": "Recent file · {folder} · {activity}{persistence}",
  "home.continuation.recentAction": "Show {name} in Files",
  "home.pending.heading": "Pending",
  "home.pending.notifications.title.one": "1 unread notification",
  "home.pending.notifications.title.many": "{count} unread notifications",
  "home.pending.notifications.detail.center": "Notification Center",
  "home.pending.notifications.detail.dnd": "Do Not Disturb active",
  "home.pending.notifications.detail.session": "history for this session only",
  "home.pending.notifications.action.one": "Open notifications — 1 unread",
  "home.pending.notifications.action.many": "Open notifications — {count} unread",
  "home.pending.sync.title.one": "1 pending local change",
  "home.pending.sync.title.many": "{count} pending local changes",
  "home.pending.sync.transport.available": "transport available",
  "home.pending.sync.transport.unavailable": "remote transport is not active",
  "home.pending.sync.account.active": "account continuity active",
  "home.pending.sync.account.inactive": "account continuity is not active",
  "home.pending.sync.queue.device": "queue saved on this device",
  "home.pending.sync.queue.session": "queue for this session only",
  "home.pending.sync.action": "Open Account in Sync",

  "surface.connectivity.online": "Online",
  "surface.connectivity.offline": "Offline",
  "surface.connectivity.unknown": "Connectivity unknown",
  "surface.area.label": "Area {ordinal}",
  "surface.capability.available": "Available",
  "surface.capability.unavailable": "Unavailable on this host",
  "surface.capability.none": "No additional capabilities were declared.",
  "surface.window.move": "Move {app}. Use Alt plus arrow keys or drag when there is space.",
  "surface.window.minimize": "Minimize {app}",
  "surface.window.maximize": "Maximize {app}",
  "surface.window.restore": "Restore {app}",
  "surface.window.close": "Close {app}",
  "surface.launcher.open": "Open {app}",
  "surface.launcher.unavailable": "{app} unavailable",
  "surface.launcher.requirementsUnavailable": "Required capabilities unavailable",
  "surface.launcher.empty": "No applications found.",
  "surface.dock.restore": "Restore {app}",
  "surface.dock.focus": "Focus {app}",
  "surface.area.switch": "Switch to {area}",
  "surface.area.create": "Create a new workspace",
  "surface.area.close": "Close {area}",
  "surface.network.label": "Network: {status}",
  "surface.capability.destinationRequired": "This destination requires local user storage.",

  "app.files.title": "Files",
  "app.files.description": "Organize documents, pictures, downloads, and persistent user content.",
  "app.files.panel.0.label": "User space",
  "app.files.panel.0.title": "Files",
  "app.files.panel.0.body": "This host does not expose local file storage to this Surface.",
  "app.notes.title": "Notes",
  "app.notes.description": "Local writing, projects, tasks, and references available offline.",
  "app.notes.panel.0.label": "Notes",
  "app.notes.panel.0.title": "Your writing space",
  "app.notes.panel.0.body": "The local Notes workspace is unavailable in this composition.",
  "app.settings.title": "Settings",
  "app.settings.description": "Shared preferences, appearance, and OrdaX network settings.",
  "app.settings.panel.0.label": "Settings",
  "app.settings.panel.0.title": "OrdaX preferences",
  "app.settings.panel.0.body": "Surface preferences are unavailable on this host.",
  "app.account.title": "Account",
  "app.account.description": "Identity, access, and secure continuity across OrdaX modes.",
  "app.account.panel.0.label": "Account",
  "app.account.panel.0.title": "Identity and continuity",
  "app.account.panel.0.body": "This host does not provide identity integration for this Surface.",
  "app.store.title": "Store",
  "app.store.description": "Discover verified apps and request installation through the platform lifecycle.",
  "app.store.panel.0.label": "Store",
  "app.store.panel.0.title": "OrdaX applications",
  "app.store.panel.0.body": "The verified catalog is not available on this host yet.",
  "app.system.title": "System",
  "app.system.description": "Delivery, updates, connectivity, and resources for this OrdaX run.",
  "app.system.panel.0.label": "System",
  "app.system.panel.0.title": "Overview",
  "app.system.panel.0.body": "Detailed system status is unavailable on this host.",
  ...SETTINGS_ENGLISH_MESSAGES,
  ...STORE_ENGLISH_MESSAGES,
  ...SYSTEM_ENGLISH_MESSAGES,
  ...SYSTEM_DIAGNOSTICS_ENGLISH_MESSAGES,
  ...ACCOUNT_ENGLISH_MESSAGES,
  ...NETWORK_ENGLISH_MESSAGES,
  ...POWER_ENGLISH_MESSAGES,
  ...NOTIFICATIONS_ENGLISH_MESSAGES,
  ...LOCAL_SESSION_ENGLISH_MESSAGES,
  ...OWNER_TERMINAL_MEDIA_ENGLISH_MESSAGES,
  ...OWNER_ACCESSIBILITY_BLUETOOTH_ENGLISH_MESSAGES,
  ...OWNER_DEVTOOLS_APPS_VAULT_ENGLISH_MESSAGES,
  ...OWNER_SYSTEM_PANELS_ENGLISH_MESSAGES,
  ...WEB_DESKTOP_HOME_ENGLISH_MESSAGES,
  ...WEB_PROFILE_LAUNCHER_ENGLISH_MESSAGES,
  ...WEB_CENTRAL_ENGLISH_MESSAGES,
  ...WEB_HOME_SPACES_ENGLISH_MESSAGES,
  ...WEB_AURA_ENGLISH_MESSAGES,
  ...WEB_SHELL_ENGLISH_MESSAGES,
  ...WEB_STORE_ACCOUNT_ENGLISH_MESSAGES
});

// The three additional locales (es-ES, de-DE, fr-FR) are complete but lazy:
// their tables live in ./surface-locale-tables.mjs behind dynamic import(),
// so a pt-BR/en-US boot never parses the ~588 KB of *-locales catalog files.
// Selecting a lazy locale renders the source table until its table arrives,
// then subscribers are notified and the Surface re-renders in that locale.
// A failed load is named and retried on the next request; it never blocks
// boot or leaves the shell without strings.
export const SURFACE_LAZY_LOCALES = Object.freeze(["es-ES", "de-DE", "fr-FR"]);

const TABLES = Object.freeze({
  [SURFACE_SOURCE_LOCALE]: SOURCE,
  [SURFACE_ENGLISH_TARGET_LOCALE]: ENGLISH,
});

const lazyTables = new Map();
const lazyLoadListeners = new Set();
let lazyLoadPromise = null;
let lazyLoadError = null;

function lazyLocaleFor(locale) {
  if (typeof locale !== "string" || !locale.trim()) return null;
  const requested = locale.trim().replace(/_/g, "-").toLowerCase();
  for (const lazyLocale of SURFACE_LAZY_LOCALES) {
    if (lazyLocale.toLowerCase() === requested) return lazyLocale;
  }
  const language = requested.split("-")[0];
  for (const lazyLocale of SURFACE_LAZY_LOCALES) {
    if (lazyLocale.split("-")[0].toLowerCase() === language) return lazyLocale;
  }
  return null;
}

export function isSurfaceLocaleLoaded(locale) {
  if (resolveEagerTable(locale)) return true;
  const lazyLocale = lazyLocaleFor(locale);
  return lazyLocale !== null && lazyTables.has(lazyLocale);
}

export function surfaceLocaleLoadError() {
  return lazyLoadError;
}

/**
 * Ensure the table for `locale` is available. Resolves true when the exact
 * locale table is ready (immediately for pt-BR/en-US), false for an unknown
 * locale or a failed load (see surfaceLocaleLoadError()). Safe to call
 * repeatedly; concurrent calls share one load.
 */
export function loadSurfaceLocale(locale) {
  if (resolveEagerTable(locale)) return Promise.resolve(true);
  const lazyLocale = lazyLocaleFor(locale);
  if (!lazyLocale) return Promise.resolve(false);
  if (lazyTables.has(lazyLocale)) return Promise.resolve(true);
  lazyLoadPromise ??= import("./surface-locale-tables.mjs")
    .then((module) => module.loadSurfaceLazyLocaleTables())
    .then((tables) => {
      for (const [tableLocale, table] of Object.entries(tables)) {
        lazyTables.set(tableLocale, table);
      }
      lazyLoadError = null;
      for (const listener of [...lazyLoadListeners]) listener();
      return true;
    })
    .catch((error) => {
      // Do not poison later attempts (e.g. after an update replaces files).
      lazyLoadPromise = null;
      lazyLoadError = error instanceof Error ? error.message : String(error);
      return false;
    });
  return lazyLoadPromise;
}

function onSurfaceLocaleLoaded(listener) {
  lazyLoadListeners.add(listener);
  return () => lazyLoadListeners.delete(listener);
}

function resolveEagerTable(locale) {
  if (typeof locale !== "string" || !locale.trim()) return SOURCE;
  const requested = locale.trim().replace(/_/g, "-").toLowerCase();
  for (const [tableLocale, table] of Object.entries(TABLES)) {
    if (tableLocale.toLowerCase() === requested) return table;
  }
  const language = requested.split("-")[0];
  for (const [tableLocale, table] of Object.entries(TABLES)) {
    if (tableLocale.split("-")[0].toLowerCase() === language) return table;
  }
  return null;
}

// Locale resolution for message tables: exact table first, then the
// table for the same language (en, es-MX and EN-US resolve to en-US /
// es-ES instead of silently rendering Portuguese), then the source
// table. A lazy locale whose table has not arrived yet resolves to the
// source table and kicks off its load; an unknown message id still
// fails closed in translateSurfaceMessage below.
function resolveSurfaceTable(locale) {
  const eager = resolveEagerTable(locale);
  if (eager) return eager;
  const lazyLocale = lazyLocaleFor(locale);
  if (!lazyLocale) return SOURCE;
  const table = lazyTables.get(lazyLocale);
  if (table) return table;
  void loadSurfaceLocale(lazyLocale);
  return SOURCE;
}

export function translateSurfaceMessage(locale, messageId, values = {}) {
  if (typeof messageId !== "string" || !messageId) {
    throw new TypeError("Localization message id must be a non-empty string");
  }
  const source = SOURCE[messageId];
  if (typeof source !== "string") {
    throw new TypeError(`Unknown Surface localization message: ${messageId}`);
  }
  const translated = resolveSurfaceTable(locale)[messageId] ?? source;
  return interpolateLocalizationMessage(translated, values);
}

/** Serializable public locale projection for the opaque installed-app runtime. */
/**
 * Public, serializable localization projection for an isolated installed app.
 * The snapshot contains only the active locale's public UI strings; it never
 * exposes preference, account, or host state beyond the selected locale.
 */
export function createSurfaceLocalizationSnapshot(localization) {
  const port = assertLocalizationPort(localization);
  const locale = port.getLocale();
  const profile = port.getProfile();
  return Object.freeze({
    schema: LOCALIZATION_SCHEMA,
    locale,
    profile,
    messages: resolveSurfaceTable(locale),
  });
}

export function createSurfaceLocalization(preferenceRuntime) {
  const preferences = assertPreferenceRuntimePort(preferenceRuntime);
  let observedLocale = preferences.getSnapshot()[REGIONAL_LOCALE_PREFERENCE_ID] ?? SURFACE_SOURCE_LOCALE;
  const listeners = new Set();
  const currentLocale = () => preferences.getSnapshot()[REGIONAL_LOCALE_PREFERENCE_ID] ?? SURFACE_SOURCE_LOCALE;

  const translate = (messageId, values = {}) =>
    translateSurfaceMessage(currentLocale(), messageId, values);

  const port = {
    schema: LOCALIZATION_SCHEMA,
    getLocale() { return currentLocale(); },
    getProfile() { return createLocaleProfile(currentLocale()); },
    translate,
    subscribe(listener) {
      if (typeof listener !== "function") throw new TypeError("Localization listener must be a function");
      listeners.add(listener);
      listener(currentLocale());
      return () => listeners.delete(listener);
    },
    dispose() {
      unsubscribePreferences();
      unsubscribeLazyLoad();
      listeners.clear();
    },
  };

  const unsubscribePreferences = preferences.subscribe((snapshot) => {
    const next = snapshot[REGIONAL_LOCALE_PREFERENCE_ID] ?? SURFACE_SOURCE_LOCALE;
    if (next === observedLocale) return;
    observedLocale = next;
    void loadSurfaceLocale(observedLocale);
    for (const listener of [...listeners]) listener(observedLocale);
  });

  // A lazy locale selected before its table arrived rendered the source
  // table; re-notify so subscribers re-render in the real locale.
  const unsubscribeLazyLoad = onSurfaceLocaleLoaded(() => {
    if (isSurfaceLocaleLoaded(observedLocale)) {
      for (const listener of [...listeners]) listener(observedLocale);
    }
  });
  void loadSurfaceLocale(observedLocale);

  assertLocalizationPort(port);
  return Object.freeze(port);
}

export function surfaceMessageIds() {
  return Object.freeze(Object.keys(SOURCE));
}

export function surfaceCatalogCoverage(locale) {
  const table = TABLES[locale] ?? lazyTables.get(locale) ?? null;
  const sourceIds = Object.keys(SOURCE);
  const tableIds = table ? Object.keys(table) : [];
  const total = sourceIds.length;
  const translated = table
    ? sourceIds.reduce((count, messageId) => count + (typeof table[messageId] === "string" ? 1 : 0), 0)
    : 0;
  const exactIdentity = table !== null
    && tableIds.length === total
    && sourceIds.every((messageId) => Object.prototype.hasOwnProperty.call(table, messageId))
    && tableIds.every((messageId) => Object.prototype.hasOwnProperty.call(SOURCE, messageId));
  return Object.freeze({
    locale,
    sourceLocale: SURFACE_SOURCE_LOCALE,
    translated,
    total,
    complete: locale === SURFACE_SOURCE_LOCALE || exactIdentity,
    loaded: table !== null,
  });
}
