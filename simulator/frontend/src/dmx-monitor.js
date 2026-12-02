// Moniteur des 512 canaux produits par le worker DMX.

import { localText } from "./i18n.js?v=20260802-41";

export function setupDmxMonitor({
  loadStatus,
  loadUniverses,
  connect,
  disconnect,
}) {
  const workspace = document.querySelector(".workspace");
  const panel = document.querySelector("#dmx-monitor-panel");
  const toggle = document.querySelector("#dmx-monitor-toggle");
  const close = document.querySelector("#dmx-monitor-close");
  const universeSelect = document.querySelector("#dmx-monitor-universe");
  const body = document.querySelector("#dmx-monitor-channels");
  const state = document.querySelector("#dmx-monitor-state");
  const footerState = document.querySelector("#dmx-footer-state");
  const connectionButton = document.querySelector("#dmx-connection-toggle");
  const values = [];
  let universes = [];
  let refreshTimer;
  let statusTimer;
  let refreshPending = false;
  let statusPending = false;
  let outputActive = false;
  let connected = false;
  let configured = false;

  for (let rowIndex = 0; rowIndex < 32; rowIndex += 1) {
    const row = document.createElement("tr");
    for (let column = 0; column < 16; column += 1) {
      const address = rowIndex * 16 + column + 1;
      const cell = document.createElement("td");
      const addressLabel = document.createElement("small");
      const value = document.createElement("strong");
      addressLabel.textContent = String(address);
      value.textContent = "0";
      cell.title = `${localText("Canal", "Channel")} DMX ${address}`;
      cell.dataset.dmxChannel = String(address);
      cell.append(addressLabel, value);
      row.append(cell);
      values.push(value);
    }
    body.append(row);
  }

  function setOpen(open) {
    panel.hidden = !open;
    workspace.classList.toggle("dmx-open", open);
    toggle.classList.toggle("active", open);
    if (open) {
      window.dispatchEvent(new CustomEvent("leftpanelopen", {
        detail: { panel: "dmx" },
      }));
      refresh();
      refreshTimer = window.setInterval(refresh, 500);
    } else {
      window.clearInterval(refreshTimer);
    }
    synchronizeStatusPolling();
    window.dispatchEvent(new Event("resize"));
  }

  async function refreshConnection() {
    if (document.hidden || statusPending) return;
    statusPending = true;
    try {
      const status = await loadStatus();
      outputActive = status.output_active;
      connected = status.connected;
      configured = (
        status.enabled && status.interface_type !== "disabled"
      );
      const outputDisabled = status.interface_type === "disabled";
      toggle.hidden = outputDisabled;
      connectionButton.hidden = outputDisabled;
      footerState.hidden = outputDisabled;
      if (outputDisabled && !panel.hidden) setOpen(false);
      window.dispatchEvent(new CustomEvent("dmxstatuschange", {
        detail: { status },
      }));
      connectionButton.textContent = connected
        ? localText("Déconnecter", "Disconnect")
        : localText("Connecter", "Connect");
      connectionButton.disabled = !configured && !connected;
      connectionButton.classList.toggle("configured", configured && !connected);
      connectionButton.classList.toggle("connected", connected);
      const labels = {
        disabled: localText("Désactivée", "Disabled"),
        artnet: "Art-Net",
        open_dmx_usb: "Open DMX USB",
        enttec_dmx_usb_pro: "DMX USB Pro",
      };
      const interfaceLabel = labels[status.interface_type] || "DMX";
      state.textContent = status.connected
        ? status.output_active
          ? localText("Émission active", "Output active")
          : "Blackout"
        : localText("Déconnecté", "Disconnected");
      footerState.textContent = status.connected
        ? status.output_active
          ? `${interfaceLabel} · ${localText("émission active", "output active")}`
          : `${interfaceLabel} · ${localText("connecté", "connected")} · blackout`
        : status.enabled
          ? `${interfaceLabel} · ${localText("autorisée", "enabled")}`
          : `${interfaceLabel} · ${localText("inactive", "inactive")}`;
      footerState.classList.toggle("active", status.connected);
      if (!outputActive) renderBlackout();
      synchronizeStatusPolling();
    } catch {
      outputActive = false;
      connected = false;
      connectionButton.textContent = localText("Connecter", "Connect");
      connectionButton.disabled = true;
      connectionButton.classList.remove("configured", "connected");
      footerState.textContent = `DMX · ${localText("état indisponible", "status unavailable")}`;
      footerState.classList.remove("active");
    } finally {
      statusPending = false;
    }
  }

  function synchronizeStatusPolling() {
    window.clearInterval(statusTimer);
    statusTimer = undefined;
    if (!configured && !connected && panel.hidden) return;
    statusTimer = window.setInterval(refreshConnection, 2000);
  }

  async function refresh() {
    if (
      panel.hidden
      || document.hidden
      || !outputActive
      || refreshPending
    ) return;
    refreshPending = true;
    try {
      const payload = await loadUniverses();
      universes = payload.universes;
      const selected = Number(universeSelect.value);
      const available = universes.map((universe) => universe.universe);
      universeSelect.replaceChildren(
        ...available.map((universe) =>
          new Option(
            `${localText("Univers", "Universe")} ${universe}`,
            String(universe),
          )),
      );
      if (available.includes(selected)) {
        universeSelect.value = String(selected);
      } else if (available.length) {
        universeSelect.value = String(available[0]);
      }
      renderValues();
    } catch (error) {
      state.textContent = error.message;
    } finally {
      refreshPending = false;
    }
  }

  function renderValues() {
    const selected = Number(universeSelect.value);
    const channels = universes.find(
      (universe) => universe.universe === selected,
    )?.channels || [];
    values.forEach((cell, index) => {
      const next = channels[index] ?? 0;
      if (cell.textContent !== String(next)) {
        cell.textContent = String(next);
        cell.parentElement.classList.add("changed");
        window.setTimeout(
          () => cell.parentElement.classList.remove("changed"),
          300,
        );
      }
    });
  }

  function renderBlackout() {
    values.forEach((value) => {
      if (value.textContent !== "0") {
        value.textContent = "0";
        value.parentElement.classList.remove("changed");
      }
    });
  }

  async function runConnectionAction() {
    connectionButton.disabled = true;
    try {
      await (connected ? disconnect() : connect());
    } catch (error) {
      state.textContent = error.message;
    } finally {
      await refreshConnection();
    }
  }

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  close.addEventListener("click", () => setOpen(false));
  connectionButton.addEventListener("click", runConnectionAction);
  universeSelect.addEventListener("change", renderValues);
  window.addEventListener("leftpanelopen", (event) => {
    if (event.detail?.panel !== "dmx" && !panel.hidden) setOpen(false);
  });
  window.addEventListener("dmxconfigurationchange", () => {
    refreshConnection();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      refreshConnection();
      refresh();
    }
  });
  window.addEventListener("languagechange", () => {
    values.forEach((value, index) => {
      value.parentElement.title =
        `${localText("Canal", "Channel")} DMX ${index + 1}`;
    });
    refreshConnection();
    refresh();
  });
  window.addEventListener("beforeunload", () => {
    window.clearInterval(statusTimer);
    window.clearInterval(refreshTimer);
  });
  refreshConnection();
}
