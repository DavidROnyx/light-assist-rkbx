import { localText } from "./i18n.js?v=20260807-49";

export function setupFullscreenUi() {
  const button = document.querySelector("#fullscreen-toggle");
  if (!button) return;

  const root = document.documentElement;
  const requestFullscreen = root.requestFullscreen || root.webkitRequestFullscreen;
  const exitFullscreen = document.exitFullscreen || document.webkitExitFullscreen;
  const fullscreenElement = () => document.fullscreenElement || document.webkitFullscreenElement;
  const label = (active) => active
    ? localText("Quitter le plein écran", "Exit fullscreen", "Salir de pantalla completa")
    : localText("Plein écran", "Fullscreen", "Pantalla completa");

  function update() {
    const active = Boolean(fullscreenElement());
    const text = label(active);
    button.setAttribute("aria-label", text);
    button.setAttribute("title", text);
    button.setAttribute("aria-pressed", String(active));
    button.querySelector(".fullscreen-enter-icon").hidden = active;
    button.querySelector(".fullscreen-exit-icon").hidden = !active;
  }

  if (!requestFullscreen || !exitFullscreen) {
    button.disabled = true;
    update();
    return;
  }

  button.addEventListener("click", async () => {
    try {
      if (fullscreenElement()) await exitFullscreen.call(document);
      else await requestFullscreen.call(root);
    } catch (error) {
      console.warn("Le passage en plein écran a échoué.", error);
    } finally {
      update();
    }
  });
  document.addEventListener("fullscreenchange", update);
  document.addEventListener("webkitfullscreenchange", update);
  window.addEventListener("languagechange", update);
  update();
}
