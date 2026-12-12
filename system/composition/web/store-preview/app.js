import { isLocalStorePreviewOrigin } from './preview-origin.js';

// Never import demonstration data, reducers or simulated install actions on
// deployed/non-loopback origins. This is an isolated local design preview only.
if (!isLocalStorePreviewOrigin(window.location)) {
  const notice = document.createElement('main');
  notice.setAttribute('role', 'alert');
  notice.textContent = 'Prévia de demonstração da Loja indisponível fora do ambiente local.';
  document.body.replaceChildren(notice);
} else {
  try {
    const { ensureStylesheetsLoaded } = await import('../../../surface/ui/stylesheet-load.mjs');
    const stylesheets = await ensureStylesheetsLoaded(document);
    if (stylesheets.failed.length > 0) {
      const notice = document.createElement('main');
      notice.setAttribute('role', 'alert');
      const message = document.createElement('p');
      message.textContent = 'Prévia da Loja indisponível: folha de estilo não carregou.';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = 'Tentar novamente';
      retry.addEventListener('click', () => window.location.reload());
      notice.append(message, retry);
      document.body.replaceChildren(notice);
    } else {
      const { mountStorePresentation } = await import('../../../surface/workspace/components/store/presentation/app.js');
      const presentation = mountStorePresentation(document);
      import.meta.hot?.dispose(() => presentation.destroy());
    }
  } catch {
    const view = document.getElementById('view');
    if (view) {
      const notice = document.createElement('p');
      notice.setAttribute('role', 'alert');
      notice.textContent = 'Não foi possível carregar a prévia da Loja.';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = 'Tentar novamente';
      retry.addEventListener('click', () => window.location.reload());
      view.replaceChildren(notice, retry);
    }
  }
}
