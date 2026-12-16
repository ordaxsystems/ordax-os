(function () {
  var boot = document.getElementById("ordax-boot-screen");
  if (!boot) return;
  var messages = {
    pt: ["Não foi possível iniciar a interface", "Tentar novamente"],
    en: ["The interface could not be started", "Try again"],
    es: ["No fue posible iniciar la interfaz", "Intentar de nuevo"],
    de: ["Die Oberfläche konnte nicht gestartet werden", "Erneut versuchen"],
    fr: ["Impossible de démarrer l'interface", "Réessayer"]
  };
  var lang = (document.documentElement.lang || "pt").slice(0, 2).toLowerCase();
  var message = messages[lang] || messages.pt;
  var done = false;
  var timer = null;
  function disarm() {
    if (done) return;
    done = true;
    if (timer !== null) clearTimeout(timer);
    window.removeEventListener("error", onError, true);
    observer.disconnect();
  }
  function fail() {
    if (done || boot.dataset.state !== "loading") return;
    disarm();
    boot.dataset.state = "error";
    boot.hidden = false;
    boot.removeAttribute("aria-hidden");
    var status = boot.querySelector("[data-ordax-boot-status]");
    if (status) status.textContent = message[0];
    var retry = document.createElement("button");
    retry.type = "button";
    retry.className = "ordax-boot-retry";
    retry.textContent = message[1];
    retry.addEventListener("click", function () { window.location.reload(); });
    (boot.querySelector(".ordax-boot-screen-card") || boot).appendChild(retry);
  }
  function onError(event) {
    if (window.__ordaxModuleAlive) { disarm(); return; }
    var target = event && event.target;
    if (target && target.tagName === "SCRIPT") fail();
    else if (event && event.message) fail();
  }
  function arm() {
    if (timer !== null) clearTimeout(timer);
    timer = setTimeout(fail, 30000);
  }
  var observer = new MutationObserver(function () {
    if (boot.dataset.state !== "loading") disarm();
    else arm();
  });
  window.addEventListener("error", onError, true);
  observer.observe(boot, { attributes: true, attributeFilter: ["data-state"], childList: true, subtree: true, characterData: true });
  arm();
})();
