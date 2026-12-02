import { localText } from "./i18n.js?v=20260811-69";

export function setupOscMonitor({ loadStatus, isEnabled }) {
  const workspace = document.querySelector(".workspace");
  const panel = document.querySelector("#osc-monitor-panel");
  const toggle = document.querySelector("#osc-monitor-toggle");
  const close = document.querySelector("#osc-monitor-close");
  const state = document.querySelector("#osc-monitor-state");
  const body = document.querySelector("#osc-monitor-messages");
  let timer;
  async function refresh() {
    if (document.hidden || (!isEnabled() && panel.hidden)) return;
    try {
      const status = await loadStatus();
      state.textContent = status.listening ? `${localText("Écoute", "Listening")} · ${status.host}:${status.port}` : `${localText("Désactivé", "Disabled")}${status.error ? ` · ${status.error}` : ""}`;
      if (!panel.hidden) body.replaceChildren(...status.messages.map((message) => {
        const row = document.createElement("tr");
        [message.source, message.address, message.values.map((value) => JSON.stringify(value)).join(", ")].forEach((value) => { const cell = document.createElement("td"); cell.textContent = value; row.append(cell); });
        return row;
      }));
      window.dispatchEvent(new CustomEvent("osctransport", { detail: status.transport || {} }));
    } catch (error) { state.textContent = error.message; }
  }
  function setOpen(open) {
    panel.hidden = !open; workspace.classList.toggle("osc-open", open); toggle.classList.toggle("active", open);
    if (open) { window.dispatchEvent(new CustomEvent("leftpanelopen", { detail: { panel: "osc" } })); refresh(); }
    synchronizePolling();
    window.dispatchEvent(new Event("resize"));
  }
  toggle.addEventListener("click", () => setOpen(panel.hidden)); close.addEventListener("click", () => setOpen(false));
  window.addEventListener("leftpanelopen", (event) => { if (event.detail?.panel !== "osc" && !panel.hidden) setOpen(false); });
  function synchronizePolling() {
    window.clearInterval(timer);
    timer = undefined;
    if (!isEnabled() && panel.hidden) return;
    refresh();
    timer = window.setInterval(refresh, 250);
  }
  window.addEventListener("oscpreferenceschange", () => {
    window.setTimeout(synchronizePolling, 0);
  });
  window.addEventListener("visibilitychange", synchronizePolling);
  synchronizePolling();
  window.addEventListener("beforeunload", () => window.clearInterval(timer));
}
