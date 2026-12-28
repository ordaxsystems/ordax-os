/** Tells the owner where the PrintScreen picture went. */
export function mountScreenshotNotice(windowRef, notifications) {
  const onHostEvent = ({ detail }) => {
    if (detail?.type !== "owner-screenshot") return;
    notifications.publish(detail.name ? {
      sourceId: "owner-screenshot", level: "success", title: "Captura de tela salva",
      message: `“${detail.name}” está na pasta Imagens.`, destination: { appId: "files", target: "/Imagens" },
    } : {
      sourceId: "owner-screenshot", level: "warning", title: "A captura de tela não foi salva",
      message: "Não foi possível guardar a imagem. Veja se há espaço livre e tente de novo.",
    });
  };
  windowRef.addEventListener("ordax-browser-host", onHostEvent);
  return () => windowRef.removeEventListener("ordax-browser-host", onHostEvent);
}
