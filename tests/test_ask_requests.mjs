import assert from "node:assert/strict";
import test from "node:test";
import { createAsk, understand } from "../system/services/ask/requests.mjs";

const kinds = {
  "abrir o YouTube": ["open-site", "https://www.youtube.com/"],
  "Abre o youtube pra mim": ["open-site", "https://www.youtube.com/"],
  "quero ver a netflix": ["open-site", "https://www.netflix.com/"],
  "abre o telegram": ["open-site", "https://web.telegram.org/"],
  "entra no github.com/ordaxsystems/OrdaX": ["open-site", "https://github.com/ordaxsystems/OrdaX"],
  "OrdaX, abre o gmail por favor": ["open-site", "https://mail.google.com/"],
  "Abra o navegador na página do Google": ["open-site", "https://www.google.com/"],
  "Oi, quero que você abra na internet, a página do Google.": ["open-site", "https://www.google.com/"],
  "agora abre o Gmail": ["open-site", "https://mail.google.com/"],
  "Bom dia, você pode abrir o youtube": ["open-site", "https://www.youtube.com/"],
  "abre o navegador no youtube": ["open-site", "https://www.youtube.com/"],
  "abra o site da Netflix": ["open-site", "https://www.netflix.com/"],
  "globo.com": ["open-site", "https://globo.com"],
  "youtube": ["open-site", "https://www.youtube.com/"],
  "abrir ajustes": ["open-app", "settings"],
  "abra as configurações": ["open-app", "settings"],
  "mostrar meus arquivos": ["open-app", "files"],
  "abrir internet": ["open-app", "internet"],
  "toca Legião Urbana": ["open-site", "https://www.youtube.com/results?search_query=legiao%20urbana"],
  "procura gatos engraçados no youtube": ["open-site", "https://www.youtube.com/results?search_query=gatos%20engracados"],
  "pesquisar preço do dólar na internet": ["open-site", "https://duckduckgo.com/?q=preco%20do%20dolar"],
  "volume 50": ["volume", 50],
  "coloca o volume em 300%": ["volume", 100],
  "som no máximo": ["volume", 100],
  "aumenta o som": ["volume-step", 15],
  "mais baixo o volume": ["volume-step", -15],
  "abaixa o volume": ["volume-step", -15],
  "tira o som": ["mute", true],
  "mudo": ["mute", true],
  "tira do mudo": ["mute", false],
  "liga o som": ["mute", false],
  "como está o volume?": ["volume-status"],
  "como está o notebook?": ["status"],
  "por que está tão lento?": ["status"],
  "tá quente?": ["status"],
  "como está a internet?": ["wifi-status"],
  "o wi-fi está conectado?": ["wifi-status"],
  "quais redes estão disponíveis": ["wifi-list"],
  "procurar redes": ["wifi-list"],
  "desligar o wifi": ["wifi-off"],
  "conectar o wi-fi": ["wifi-on"],
  "acha o arquivo contrato de aluguel": ["find-file", "contrato de aluguel"],
  "cadê minhas fotos da praia": ["find-file", "praia"],
  "desligar o notebook": ["not-yet-safe"],
  "apaga tudo": ["not-yet-safe"],
  "escreve um poema": ["unknown", "escreve um poema"],
  "abaixa o som que o bebê dormiu": ["volume-step", -15],
  "tira o som do jogo": ["mute", true],
  "o notebook ficou sem som": ["volume-status"],
  "não sai som": ["volume-status"],
  "o notebook está muito lento ultimamente": ["status"],
  "como está a memória?": ["status"],
  "como desligar o wi-fi": ["wifi-off"],
  "apaga as fotos da praia": ["not-yet-safe"],
  "faz o notebook desligar às dez": ["not-yet-safe"],
  "toca o som do mar": ["open-site", "https://www.youtube.com/results?search_query=som%20do%20mar"],
  "organizar downloads": ["organize-downloads"],
  "Organiza a minha pasta de Downloads, por favor": ["organize-downloads"],
  "listar os arquivos de Documentos": ["list-folder", "documentos"],
  "o que tem em downloads?": ["list-folder", "downloads"],
  "   ": ["empty"],
};
for (const [said, [kind, value]] of Object.entries(kinds)) {
  test(`entende: ${said}`, () => {
    const request = understand(said);
    assert.equal(request.kind, kind, JSON.stringify(request));
    if (value !== undefined) {
      assert.equal(request.url ?? request.appId ?? request.percent ?? request.step ?? request.muted ?? request.path ?? request.query, value);
    }
  });
}

const conversation = [
  "poema sobre o som do mar", "me explica o que é memória", "o que é memória?", "o que é uma rede neural",
  "qual a velocidade do som", "qual o volume de uma esfera de raio 10", "frase bonita sobre silêncio", "o silêncio dos inocentes",
  "como apagar mancha de café da roupa", "reiniciar o roteador da vizinha", "dicas para melhorar a memória", "como aumentar a memória do notebook",
  "quais redes sociais são mais usadas", "qual o lugar mais quente do mundo", "me explica como funciona o wi-fi",
  "quem inventou a internet", "formatar um texto no word", "escreve sobre a temperatura do sol",
];
for (const said of conversation) {
  test(`é conversa: ${said}`, () => { assert.equal(understand(said).kind, "unknown", JSON.stringify(understand(said))); });
}

function device(changes = {}) {
  const log = [];
  const sink = { id: "speaker", name: "Alto-falante", muted: false, volumePercent: 40 };
  const ports = {
    audio: {
      read: async () => ({ available: true, defaultOutputId: "speaker", outputs: [sink] }),
      setVolume: async (id, value) => { log.push(["volume", id, value]); },
      setMuted: async (id, value) => { log.push(["mute", id, value]); },
    },
    networkStatus: { read: async () => ({ interfaces: [{ name: "wlan0", kind: "wifi", state: "connected", signalDbm: -52 }] }) },
    networkManagement: { status: async () => ({ currentSsid: "Casa" }), disconnect: async () => { log.push(["wifi-off"]); } },
    metrics: { read: async () => ({ memoryAvailableBytes: 2 * 1024 ** 3, memoryTotalBytes: 4 * 1024 ** 3, userStorageFreeBytes: 2 * 1024 ** 3, userStorageTotalBytes: 3 * 1024 ** 3 }) },
    readHealth: async () => ({ temperatureC: 86, slowedForHeat: true, busy: true }),
    fileSearch: { search: async (query) => (query === "contrato" ? [{ name: "contrato.txt", path: "Documentos/casa/contrato.txt" }] : []) },
    ...changes,
  };
  const actions = {
    openApp: (id) => { log.push(["app", id]); return id !== "files"; },
    openSite: (url) => { log.push(["site", url]); },
    openFolder: (path) => { log.push(["folder", path]); },
  };
  return { ask: createAsk({ ports, actions }), log, sink };
}

test("acts on the device and says what it did", async () => {
  const { ask, log, sink } = device();
  assert.equal((await ask("aumenta o som")).text, "Volume em 55%.");
  sink.muted = true;
  assert.equal((await ask("volume 30")).text, "Volume em 30%.");
  assert.deepEqual(log, [["volume", "speaker", 55], ["mute", "speaker", false], ["volume", "speaker", 30]]);
  assert.equal((await ask("como está o wifi")).text, "Wi-Fi conectado em Casa, sinal forte.");
  assert.equal((await ask("abrir arquivos")).text, "Arquivos não está disponível agora.");
  assert.match((await ask("como está o notebook")).text, /^Está quente.*Temperatura 86 °C · memória livre 2 de 4 GB · espaço livre 2 GB · Wi-Fi conectado/);
});

test("anything that could cut the owner off waits for a click", async () => {
  const { ask, log } = device();
  const reply = await ask("desligar o wi-fi");
  assert.deepEqual(log, []);
  await reply.choices[0].run();
  assert.deepEqual(log, [["wifi-off"]]);
});

test("finds files, offers the web, and fails in plain words", async () => {
  const { ask, log } = device();
  const found = await ask("achar contrato");
  assert.equal(found.choices[0].label, "contrato.txt");
  found.choices[0].run();
  (await ask("achar unicornio")).choices[0].run();
  (await ask("qual a capital da França")).choices[0].run();
  assert.deepEqual(log, [["folder", "Documentos/casa"], ["site", "https://duckduckgo.com/?q=unicornio"],
    ["site", "https://duckduckgo.com/?q=qual%20a%20capital%20da%20Fran%C3%A7a"]]);
  const broken = device({ audio: { read: async () => { throw new Error("503"); } } });
  assert.equal((await broken.ask("volume 10")).text, "Não consegui fazer isso agora. Tente de novo em instantes.");
  assert.equal((await device({ audio: null }).ask("volume 10")).text, "Não encontrei uma saída de som neste aparelho.");
});
