const DISKS_URL = "/__ordax/native/external-disks";
const LOOK_MS = 3000;
const NOTES = Object.freeze({
  ntfs: "Este disco usa o formato NTFS, do Windows, que o OrdaX ainda não abre. Nada nele foi alterado.",
  unknown: "O OrdaX não reconhece o formato deste disco. Nada nele foi alterado.",
});
const FAILURES = Object.freeze({
  gone: "Este disco não está mais ligado.",
  busy: "O disco ainda está em uso. Feche os arquivos abertos dele e tente de novo.",
});

const sizeOf = (bytes) => {
  const giga = bytes / 1e9;
  return giga >= 1 ? `${giga.toLocaleString("pt-BR", { maximumFractionDigits: giga < 10 ? 1 : 0 })} GB`
    : `${Math.round(bytes / 1e6)} MB`;
};

/**
 * The disks plugged into USB, above the owner's files. Nothing opens by itself:
 * the owner presses "Abrir", and "Remover com segurança" before unplugging.
 */
export function mountExternalDisks(windowRef, panel, { currentFolder, goTo, refresh }) {
  const documentObject = panel.ownerDocument;
  const make = (tag, text = "") => Object.assign(documentObject.createElement(tag), { textContent: text });
  const bar = make("section");
  bar.className = "ordax-external-disks";
  bar.setAttribute("aria-label", "Discos USB");
  const list = make("div");
  const message = make("p");
  message.setAttribute("role", "status");
  bar.append(list, message);
  bar.hidden = true;
  panel.prepend(bar);

  let disks = [];
  let shown = "[]";
  let busy = false;
  let destroyed = false;

  const say = (text) => {
    message.textContent = text;
    bar.hidden = !text && disks.length === 0;
  };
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
      row.append(make("strong", disk.name), make("span", sizeOf(disk.size) + (disk.readOnly ? " · somente leitura" : "")));
      if (disk.state === "ready" || disk.state === "open") row.append(button("Abrir", disk, "open", "Abrindo o disco…"));
      else row.append(make("span", NOTES[disk.state]));
      if (disk.state === "open") {
        row.append(button("Remover com segurança", disk, "remove", "Terminando de gravar. Não tire o disco ainda…"));
      }
      return row;
    }));
  };
  const open = () => disks.filter((disk) => disk.folder);

  const look = async () => {
    const response = await windowRef.fetch(DISKS_URL, { cache: "no-store", credentials: "same-origin" });
    if (!response.ok || destroyed) return;
    const next = (await response.json()).disks;
    if (destroyed || JSON.stringify(next) === shown) return;
    const before = open();
    if (next.length > disks.length) message.textContent = "";
    disks = next;
    shown = JSON.stringify(next);
    draw();
    bar.hidden = disks.length === 0 && !message.textContent;
    const folders = new Set(open().map((disk) => disk.folder));
    const here = currentFolder();
    const lost = before.filter((disk) => !folders.has(disk.folder));
    if (lost.some(({ folder }) => here === `/${folder}` || here?.startsWith(`/${folder}/`))) goTo("/");
    else if (here === "/" && (lost.length > 0 || folders.size !== before.length)) refresh();
  };
  const quietly = () => look().catch(() => {});

  async function act(disk, action, working) {
    if (busy) return;
    busy = true;
    draw();
    say(working);
    let outcome = "";
    let folder = null;
    try {
      const response = await windowRef.fetch(DISKS_URL, {
        method: "POST", cache: "no-store", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, id: disk.id }),
      });
      const answer = await response.json().catch(() => ({}));
      if (response.ok) {
        folder = answer.folder;
        if (action === "remove") outcome = `Pronto. Já pode tirar “${disk.name}”.`;
      } else {
        outcome = FAILURES[answer.reason] ?? (action === "open"
          ? "Não consegui abrir este disco. Ele pode estar com defeito."
          : "Não consegui terminar de gravar. Não tire o disco ainda.");
      }
    } catch {
      outcome = "O OrdaX não respondeu. Tente de novo.";
    }
    busy = false;
    if (destroyed) return;
    draw();
    await quietly();
    say(outcome);
    if (folder) goTo(`/${folder}`);
  }

  const timer = windowRef.setInterval(() => {
    if (!busy && !documentObject.hidden) void quietly();
  }, LOOK_MS);
  void quietly();

  return Object.freeze({
    /** Open disks, as folders of the owner's space. */
    folders: () => open().map(({ folder }) => ({ name: folder, kind: "directory", size: 0, modifiedAt: Date.now() })),
    destroy() {
      destroyed = true;
      windowRef.clearInterval(timer);
      bar.remove();
    },
  });
}
