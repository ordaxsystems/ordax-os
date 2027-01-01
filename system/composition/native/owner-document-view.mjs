const DOCUMENT_URL = "/__ordax/native/document";
const OPENS = /\.(docx|docm|xlsx|xlsm|pptx|pptm|doc|xls|ppt|odt|ods|odp|zip)$/i;
const PROGRAM = /\.(exe|msi)$/i;
const REASONS = Object.freeze({
  old: "Esta é uma apresentação no formato antigo do PowerPoint (.ppt), que a OrdaX ainda não abre. Peça uma cópia em .pptx, ou abra no Google Drive pela internet.",
  other: "O nome deste arquivo diz uma coisa, mas por dentro ele é de outro tipo (uma página da internet, um texto ou um Office anterior a 1997), que a OrdaX não abre aqui. Peça uma cópia em .docx, .xlsx ou .pptx.",
  locked: "Este arquivo tem senha ou está em um formato protegido, e a OrdaX ainda não o abre.",
  broken: "Este arquivo está com defeito ou incompleto. Baixe de novo, se puder.",
  big: "Este arquivo é grande demais para mostrar aqui.",
  slow: "Este arquivo demorou demais para abrir.",
  busy: "Ainda estou abrindo outro arquivo. Tente de novo em instantes.",
});
const LOOKS = [["b", "strong"], ["i", "em"], ["u", "u"], ["s", "s"]];

// A program, or a file that only an installed program opens.
const forWindows = (path, programs) => programs !== null && !OPENS.test(path) && (PROGRAM.test(path) || programs.opens?.(path) === true);
const nameOf = (path) => path.split("/").at(-1);
const sizeOf = (bytes) => {
  const [size, unit] = bytes >= 1e9 ? [bytes / 1e9, "GB"] : bytes >= 1e6 ? [bytes / 1e6, "MB"] : [bytes / 1e3, "KB"];
  return bytes < 1000 ? `${bytes} B` : `${size.toLocaleString("pt-BR", { maximumFractionDigits: size < 10 ? 1 : 0 })} ${unit}`;
};
export const columnName = (index) => (index < 26 ? "" : columnName(Math.floor(index / 26) - 1)) + String.fromCharCode(65 + (index % 26));

/** Takes a document to the Files window, opening it first when it is closed. */
export function createDocumentDesk({ appActivation, surface, programs = null }) {
  let view = null;
  let waiting = null;
  appActivation.subscribe(({ appId }) => {
    // Going to a folder means the owner is done with the document.
    if (appId === "files") view?.close();
  });
  return Object.freeze({
    programs,
    accepts: (path) => OPENS.test(path) || forWindows(path, programs),
    open(path) {
      if (!view || surface.getActiveAppId() !== "files") {
        appActivation.publish({ appId: "files", target: path.slice(0, path.lastIndexOf("/")) || "/" });
      }
      if (view) void view.show(path);
      else waiting = path;
    },
    attach(next) {
      view = next;
      if (waiting) void view.show(waiting);
      waiting = null;
      return () => { if (view === next) view = null; };
    },
  });
}

/** Word, Excel, PowerPoint, LibreOffice and .zip, to read, and what a Windows program answers. What they say only ever becomes text. */
export function mountDocumentView(windowRef, panel, { unpack, programs = null }) {
  const documentObject = panel.ownerDocument;
  const make = (tag, text = "", ...inside) => {
    const element = Object.assign(documentObject.createElement(tag), { textContent: text });
    element.append(...inside);
    return element;
  };
  const button = (label, run) => {
    const item = make("button", label);
    item.type = "button";
    item.addEventListener("click", run);
    return item;
  };
  const section = make("section");
  section.className = "ordax-document";
  section.tabIndex = -1;
  const title = make("strong");
  const extract = button("Extrair tudo", () => {
    const from = path;
    close();
    void unpack(from);
  });
  const stage = make("main");
  const tabs = make("nav");
  tabs.setAttribute("aria-label", "Planilhas");
  section.append(make("header", "", button("Voltar aos arquivos", () => close()), title, extract), stage, tabs);

  let path = "";
  let turn = 0;

  function close() {
    turn += 1;
    section.remove();
    stage.replaceChildren();
    tabs.replaceChildren();
  }
  const note = (text) => {
    const line = make("p", text);
    line.dataset.note = "";
    line.setAttribute("role", "status");
    return line;
  };
  const picture = (source) => {
    const image = make("img");
    image.alt = "";
    // The host only ever sends pictures, never an address to fetch from.
    if (/^data:image\/(png|jpeg|gif|webp);base64,/.test(source)) image.src = source;
    return image;
  };
  const written = ([look, text]) => LOOKS.reduce(
    (inside, [letter, tag]) => (look.includes(letter) ? make(tag, "", inside) : inside), documentObject.createTextNode(text));
  const block = (item) => {
    if (item.kind === "image") return picture(item.src);
    if (item.kind === "table") {
      return make("table", "", make("tbody", "", ...item.rows.map((row) =>
        make("tr", "", ...row.map((cell) => make("td", "", ...cell.map(block)))))));
    }
    // The window has a title of its own, so the document starts one level below.
    const tag = item.kind[0] === "h" ? `h${Number(item.kind[1]) + 1}` : "p";
    const element = make(tag, item.kind === "li" ? "•  " : "", ...item.runs.map(written));
    if (item.align) element.style.textAlign = item.align;
    return element;
  };
  const page = (...inside) => {
    const sheet = make("article", "", ...inside);
    sheet.dataset.page = "";
    return sheet;
  };
  const grid = ({ rows }) => {
    const width = rows.reduce((most, row) => Math.max(most, row.length), 0);
    const head = make("tr", "", make("th"), ...Array.from({ length: width }, (_, index) => make("th", columnName(index))));
    const table = make("table", "", make("thead", "", head), make("tbody", "", ...rows.map((row, at) =>
      make("tr", "", make("th", String(at + 1)), ...Array.from({ length: width }, (_, index) => {
        const value = row[index] ?? "";
        const text = typeof value === "string" ? value : value.n;
        const cell = make("td", text);
        if (typeof value !== "string") cell.dataset.number = "";
        if (text.length > 30) cell.title = text;
        return cell;
      })))));
    table.dataset.grid = "";
    return table;
  };
  const DRAW = {
    text: ({ blocks, more }) => [page(...blocks.map(block)), ...(more ? [note("O documento continua, mas a OrdaX mostra só esta primeira parte.")] : [])],
    slides: ({ slides, more }) => [...slides.map((slide, at) => {
      const sheet = page(make("h2", slide.title || `Slide ${at + 1}`), ...slide.lines.map((line) => make("p", line)), ...slide.images.map(picture));
      sheet.dataset.slide = "";
      return sheet;
    }), ...(more ? [note("A apresentação continua, mas a OrdaX mostra só esta primeira parte.")] : [])],
    sheet: (answer) => (answer.rows.length === 0 ? [note("Esta planilha está vazia.")]
      : [...(answer.more ? [note("Esta planilha é maior: aqui aparecem só as primeiras 2.000 linhas e 100 colunas.")] : []), grid(answer)]),
    archive({ entries, count, size, locked, more }) {
      const table = make("table", "", make("tbody", "", ...entries.map((entry) =>
        make("tr", "", make("td", entry.name), make("td", sizeOf(entry.size))))));
      table.dataset.entries = "";
      return [note(locked ? REASONS.locked : `${count.toLocaleString("pt-BR")} ${count === 1 ? "arquivo" : "arquivos"}, ${sizeOf(size)} depois de extrair.${more ? " A lista mostra só os primeiros." : ""}`), table];
    },
  };

  const load = async (part) => {
    const asked = turn += 1;
    extract.hidden = true;
    stage.replaceChildren(note("Abrindo…"));
    let shown;
    try {
      const response = await windowRef.fetch(`${DOCUMENT_URL}?path=${encodeURIComponent(path)}&part=${part}`, {
        cache: "no-store", credentials: "same-origin",
      });
      const answer = await response.json().catch(() => ({}));
      if (asked !== turn) return;
      if (response.ok) {
        shown = DRAW[answer.kind](answer);
        extract.hidden = answer.kind !== "archive" || answer.locked;
        tabs.replaceChildren(...(answer.parts?.length > 1 ? answer.parts.map((name, at) => {
          const tab = button(name, () => void load(at));
          tab.setAttribute("aria-pressed", String(at === answer.part));
          return tab;
        }) : []));
      } else {
        shown = [note(REASONS[answer.reason] ?? "Não consegui abrir este arquivo.")];
      }
    } catch {
      if (asked !== turn) return;
      shown = [note("Não consegui abrir este arquivo.")];
    }
    stage.replaceChildren(...shown);
    stage.scrollTop = 0;
    stage.scrollLeft = 0;
  };
  // It opened, or the host says why not and what the owner may agree to (a download).
  const program = ({ text, action }) => {
    const answer = [note(text)];
    if (action) {
      const agree = button(action, () => {
        agree.disabled = true;
        programs.open(path);
      });
      agree.dataset.agree = "";
      answer.push(agree);
    }
    stage.replaceChildren(...answer);
  };
  const release = programs?.subscribe((answer) => {
    if (section.isConnected && answer.path === path) program(answer);
  });
  const onKeyDown = (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    close();
  };
  section.addEventListener("keydown", onKeyDown);

  return Object.freeze({
    show(next) {
      path = next;
      title.textContent = nameOf(next);
      title.title = next;
      tabs.replaceChildren();
      panel.append(section);
      section.focus?.();
      if (!forWindows(next, programs)) return load(0);
      turn += 1;
      extract.hidden = true;
      stage.replaceChildren(note(PROGRAM.test(next) ? "Conferindo o programa…" : "Abrindo…"));
      return programs.ask(next);
    },
    close,
    destroy() {
      release?.();
      close();
    },
  });
}
