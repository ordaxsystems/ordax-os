const DISKS_URL = "/__ordax/native/external-disks";
const LOOK_MS = 3000;
const NOTES = Object.freeze({
  ntfs: "Este disco usa o formato NTFS, do Windows, e este OrdaX só o abre depois de reiniciar com a atualização. Nada nele foi alterado.",
  bitlocker: "Este disco está trancado pelo BitLocker, do Windows, e o OrdaX não o abre. Nada nele foi alterado.",
  broken: "O computador não consegue ler este disco. Ele pode estar com defeito. O OrdaX funciona sem ele.",
  slow: "Este disco não está respondendo. O OrdaX funciona sem ele e tenta de novo sozinho.",
  unknown: "O OrdaX não reconhece o formato deste disco. Nada nele foi alterado.",
});
const FAILURES = Object.freeze({
  gone: "Este disco não está mais ligado.",
  busy: "O disco ainda está em uso. Feche os arquivos abertos dele e tente de novo.",
  windows: "O Windows não desligou por completo: ele só ficou em pausa, e gravar agora poderia estragar o disco. Ligue o Windows e escolha Reiniciar (não Desligar). Depois volte ao OrdaX. Até lá, dá para abrir e copiar.",
  dirty: "O Windows marcou este disco para ser conferido. Copie antes o que for importante, ligue o Windows, deixe ele conferir e escolha Reiniciar. Até lá, dá para abrir e copiar.",
  worn: "Este disco está com defeito. O OrdaX não grava nele, para não piorar. Copie o que importa para outro disco.",
  slow: "O disco está demorando para responder. Espere um pouco: se ele abrir, aparece aqui sozinho.",
  copying: "Já existe uma cópia em andamento. Espere ela terminar.",
});
const STOPPED = "O disco deu erro, e o OrdaX parou de gravar nele para não piorar. Ainda dá para abrir e copiar. Confira o último arquivo que você gravou.";
const RESCUE_ENDS = Object.freeze({
  done: "Resgate terminado. O que o disco não conseguiu ler, se houver, está anotado em “Não copiados.txt”.",
  stopped: "Resgate parado. Para continuar de onde parou, aperte Resgatar de novo na mesma pasta.",
  failed: "O disco parou de responder. Deixe ele descansar uns minutos e aperte Resgatar de novo na mesma pasta: continua de onde parou.",
});
const COPY_ENDS = Object.freeze({
  stopped: "Cópia parada. O que já tinha sido copiado ficou lá.",
  full: "Acabou o espaço no destino. A cópia ficou incompleta.",
  "too-big": "Este disco não aceita um arquivo desse tamanho. Em FAT32, o limite é 4 GB.",
  kept: "Alguns itens não puderam ser copiados, então o original continua no lugar.",
  locked: "Este .zip tem senha, e a OrdaX ainda não abre os que têm senha.",
  broken: "Este .zip está com defeito ou incompleto. Baixe de novo, se puder.",
  big: "Este .zip tem itens demais para a OrdaX abrir.",
  failed: "A cópia parou por causa de um erro. O original não foi alterado.",
});

const short = (name) => (name.length > 32 ? `${name.slice(0, 31)}…` : name);
const sizeOf = (bytes) => {
  const giga = bytes / 1e9;
  return giga >= 1 ? `${giga.toLocaleString("pt-BR", { maximumFractionDigits: giga < 10 ? 1 : 0 })} GB`
    : `${Math.round(bytes / 1e6)} MB`;
};

/**
 * The disks plugged into USB and the Windows disk, above the owner's files. A USB disk never opens by itself:
 * the owner presses "Abrir", and "Remover com segurança" before unplugging. The Windows disk is
 * read-only until the owner presses "Permitir gravar".
 */
export function mountExternalDisks(windowRef, panel, { currentFolder, chosenItem, goTo, refresh }) {
  const documentObject = panel.ownerDocument;
  const make = (tag, text = "") => Object.assign(documentObject.createElement(tag), { textContent: text });
  const bar = make("section");
  bar.className = "ordax-external-disks";
  bar.setAttribute("aria-label", "Discos");
  const list = make("div");
  const message = make("p");
  message.setAttribute("role", "status");
  const progress = make("div");
  progress.hidden = true;
  const progressText = make("span");
  const stop = make("button", "Parar");
  stop.type = "button";
  stop.addEventListener("click", () => void send({ action: "stop-copy" }).catch(() => {}));
  progress.append(progressText, stop);
  const hand = make("div");
  hand.hidden = true;
  bar.append(list, hand, progress, message);
  bar.hidden = true;
  panel.prepend(bar);

  let disks = [];
  let shown = "[]";
  let chosen = "";
  let copying = false;
  let turn = 0;
  let busy = false;
  let held = null; // what "Copiar" or "Recortar" took, waiting for "Colar"
  let destroyed = false;

  const say = (text) => {
    message.textContent = text;
    bar.hidden = !text && disks.length === 0 && hand.hidden;
  };
  const send = (request) => windowRef.fetch(DISKS_URL, {
    method: "POST", cache: "no-store", credentials: "same-origin",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(request),
  });
  const button = (label, disk, action, working) => {
    const item = make("button", label);
    item.type = "button";
    item.disabled = busy;
    item.setAttribute("aria-label", `${label}: ${disk.name}`);
    item.addEventListener("click", () => act(disk, action, working));
    return item;
  };
  const draw = () => {
    list.replaceChildren(...disks.map((disk) => {
      const row = make("div");
      row.append(make("strong", disk.name), make("span", sizeOf(disk.size) + (disk.windows ? ` · Windows${disk.readOnly ? ", só para copiar" : ""}` : disk.readOnly ? " · somente leitura" : "")));
      if (disk.worn) row.append(make("span", "Disco com defeito: só para copiar. Escolha uma pasta dele, aperte Copiar, abra outro disco e aperte Resgatar."));
      if (disk.state === "ready" || disk.state === "open") row.append(button("Abrir", disk, "open", "Abrindo o disco…"));
      else row.append(make("span", NOTES[disk.state]));
      if (disk.state === "open") {
        row.append(button("Remover com segurança", disk, "remove", "Terminando de gravar. Não tire o disco ainda…"));
        if (disk.windows && disk.readOnly && !disk.worn) {
          row.append(button("Permitir gravar", disk, "write", "Preparando o disco para gravar…"));
        }
        if (!disk.readOnly) row.append(button("Guardar cópia dos meus arquivos", disk, "save-mine", ""));
      }
      return row;
    }));
  };
  const nameOf = (path) => short(path.split("/").at(-1));
  // A whole disk is a place, not a thing to carry.
  const mayTake = () => chosen && !disks.some(({ folder }) => folder && chosen === `/${folder}`);
  const take = (move) => {
    if (!mayTake()) return;
    held = { path: chosen, move };
    drawHand();
    say(`“${nameOf(held.path)}” ${move ? "recortado" : "copiado"}. Abra a pasta de destino e aperte Colar.`);
  };
  // Out of a failing disk a copy goes on from an earlier try and leaves behind what does not read.
  const onWorn = (path) => disks.some(({ folder, worn }) => folder && worn && path.startsWith(`/${folder}/`));
  const rescues = () => held !== null && onWorn(held.path);
  const paste = async () => {
    const to = currentFolder();
    if (!held || copying || !to) return;
    const { path, move } = held;
    const rescue = rescues();
    if (to === path || to.startsWith(`${path}/`)) return say("Uma pasta não pode ir para dentro dela mesma.");
    copying = true;
    if (move) held = null;
    drawHand();
    say("");
    const response = await send(rescue ? { action: "rescue", path, to } : { action: "paste", path, to, move }).catch(() => null);
    if (!response?.ok) {
      copying = false;
      if (move) held = { path, move };
      const answer = await response?.json().catch(() => ({}));
      say(FAILURES[answer?.reason] ?? "Não consegui colar aqui.");
    }
    turn += 1;
    drawHand();
    await quietly();
  };
  const unpack = async (path) => {
    if (copying) return say(FAILURES.copying);
    copying = true;
    drawHand();
    say("");
    const response = await send({ action: "unpack", path }).catch(() => null);
    if (!response?.ok) {
      copying = false;
      const answer = await response?.json().catch(() => ({}));
      say(FAILURES[answer?.reason] ?? "Não consegui extrair este arquivo.");
    }
    turn += 1;
    drawHand();
    await quietly();
  };
  const tool = (label, run) => {
    const item = make("button", label);
    item.type = "button";
    item.addEventListener("click", run);
    return item;
  };
  function drawHand() {
    hand.replaceChildren(
      ...(mayTake() ? [tool("Copiar", () => take(false)), ...(onWorn(chosen) ? [] : [tool("Recortar", () => take(true))])] : []),
      ...(mayTake() && !copying && /\.zip$/i.test(chosen) ? [tool("Extrair", () => unpack(chosen))] : []),
      ...(held && !copying ? [tool(`${rescues() ? "Resgatar" : "Colar"} “${nameOf(held.path)}” aqui`, paste)] : []),
    );
    hand.hidden = !mayTake() && !held;
    bar.hidden = hand.hidden && disks.length === 0 && !message.textContent;
  }
  const onKeys = (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.target?.closest?.("input, textarea, [contenteditable], .ordax-document")) return;
    const run = { c: mayTake() && (() => take(false)), x: mayTake() && !onWorn(chosen) && (() => take(true)), v: held && paste }[event.key.toLowerCase()];
    if (!run) return;
    event.preventDefault();
    event.stopPropagation();
    void run();
  };
  panel.addEventListener("keydown", onKeys, true);
  const showCopy = (copy) => {
    const running = copy?.state === "running";
    if (running) progressText.textContent = `${copy.unpack ? "Extraindo" : copy.rescue ? "Resgatando" : "Copiando"} “${short(copy.name)}”… ${sizeOf(copy.bytes)}${copy.rescue && copy.skipped ? `, ${copy.skipped} sem ler` : ""}`;
    // Only the end of a copy seen here is news.
    if (copying && !running && copy) {
      const left = copy.skipped ? ` ${copy.skipped} ${copy.skipped === 1 ? "item ficou" : "itens ficaram"} de fora.` : "";
      say(((copy.rescue ? RESCUE_ENDS[copy.state] : null) ?? COPY_ENDS[copy.state] ?? (copy.unpack ? `“${short(copy.name)}” foi extraído para uma pasta ao lado dele.` : `“${short(copy.name)}” foi copiado.`)) + left);
      refresh();
    }
    copying = running;
    drawHand();
    progress.hidden = !running;
  };
  const open = () => disks.filter((disk) => disk.folder);

  const look = async () => {
    const asked = turn;
    const response = await windowRef.fetch(DISKS_URL, { cache: "no-store", credentials: "same-origin" });
    if (!response.ok || destroyed) return;
    const { disks: next, copy } = await response.json();
    // What was read before the owner's last order is already old.
    if (destroyed || asked !== turn) return;
    showCopy(copy);
    if (JSON.stringify(next) === shown) return;
    const before = open();
    if (next.length > disks.length) message.textContent = "";
    if (next.some((disk) => disk.stopped && disks.some((old) => old.id === disk.id && !old.readOnly))) message.textContent = STOPPED;
    disks = next;
    shown = JSON.stringify(next);
    draw();
    bar.hidden = disks.length === 0 && !message.textContent && hand.hidden;
    const folders = new Set(open().map((disk) => disk.folder));
    const here = currentFolder();
    const lost = before.filter((disk) => !folders.has(disk.folder));
    if (lost.some(({ folder }) => here === `/${folder}` || here?.startsWith(`/${folder}/`))) goTo("/");
    else if (here === "/" && (lost.length > 0 || folders.size !== before.length)) refresh();
  };
  function quietly() { return look().catch(() => {}); }

  async function act(disk, action, working) {
    if (busy) return;
    busy = true;
    draw();
    say(working);
    let outcome = "";
    let folder = null;
    try {
      const response = await send({ action, id: disk.id });
      const answer = await response.json().catch(() => ({}));
      if (response.ok) {
        folder = answer.folder;
        copying ||= action === "save-mine";
        if (action === "write") outcome = `Agora você pode gravar em “${disk.name}”.`;
        if (action === "remove") outcome = `Pronto. Já pode tirar “${disk.name}”.`;
      } else {
        outcome = FAILURES[answer.reason] ?? {
          write: "Não consegui liberar a gravação. O disco continua só para copiar.",
          open: "Não consegui abrir este disco. Ele pode estar com defeito.",
          remove: "Não consegui terminar de gravar. Não tire o disco ainda.",
          "save-mine": "Não consegui começar a cópia.",
        }[action];
      }
    } catch {
      outcome = "O OrdaX não respondeu. Tente de novo.";
    }
    busy = false;
    turn += 1;
    if (destroyed) return;
    draw();
    say(outcome);
    await quietly();
    if (folder && action === "open") goTo(`/${folder}`);
  }

  const timer = windowRef.setInterval(() => {
    if (!busy && !documentObject.hidden) void quietly();
  }, LOOK_MS);
  void quietly();

  return Object.freeze({
    /** The owner may have chosen another item in the list. */
    look() {
      const now = chosenItem() ?? "";
      if (now === chosen) return;
      chosen = now;
      if (!busy) draw();
      drawHand();
    },
    unpack,
    /** Open disks, as folders of the owner's space. */
    folders: () => open().map(({ folder }) => ({ name: folder, kind: "directory", size: 0, modifiedAt: Date.now() })),
    destroy() {
      destroyed = true;
      windowRef.clearInterval(timer);
      panel.removeEventListener("keydown", onKeys, true);
      bar.remove();
    },
  });
}
