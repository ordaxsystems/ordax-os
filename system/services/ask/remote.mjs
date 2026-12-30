// The side of this device that receives: takes, one at a time, the orders the
// owner gave on another device (owner_ask_remote.py has the contract), runs
// them by the local rules and answers with one sentence.
const oneLine = (text) => String(text).replace(/\s+/g, " ").trim();
const quote = (text) => `“${text.length > 200 ? `${text.slice(0, 200)}…` : text}”`;

/**
 * send(message) => the host's answer. run({ text, at }) => createAsk().fromDevice.
 * show(reply) => false when the screen cannot take it now. notice({ title, message }).
 */
export function createRemote({ send, run, show, notice, isBlocked = () => false, sleep = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); }), onError = () => {} }) {
  let stopped = false;

  async function carryOut({ text, at, from }) {
    if (isBlocked()) return { understood: true, done: false, text: `A tela está bloqueada${at ? ` (${at})` : ""}. Nada foi feito.` };
    const { reply, ...result } = await run({ text, at });
    if (!result.understood) return result;
    if (reply && !show(reply)) return { understood: true, done: false, text: `O aparelho está ocupado ouvindo alguém${at ? ` (${at})` : ""}. Nada foi feito.` };
    notice({ title: oneLine(`Pedido de ${from || "você, no Forge"}`).slice(0, 96), message: oneLine(`${quote(text)}. ${reply && !result.done ? "Confirme na tela inicial." : result.text}`).slice(0, 360) });
    return result;
  }

  async function step() {
    const got = await send({ action: "take" }).catch(() => null);
    if (stopped) return 0;
    if (!got) return 5_000; // locked, or the host is busy
    if (!got.paired) return 30_000;
    if (!got.request) return got.waited === true ? 0 : 5_000;
    const { id, ...request } = got.request;
    let result;
    try { result = await carryOut(request); } catch (error) {
      onError(error);
      result = { understood: true, done: false, text: "Não consegui fazer isso agora." };
    }
    await send({ action: "answer", id, understood: result.understood, done: result.done === true, text: String(result.text ?? "").slice(0, 600) }).catch(onError);
    return 0;
  }

  return Object.freeze({
    step,
    async start() {
      while (!stopped) {
        const pause = await step();
        if (pause && !stopped) await sleep(pause);
      }
    },
    stop() { stopped = true; },
  });
}
