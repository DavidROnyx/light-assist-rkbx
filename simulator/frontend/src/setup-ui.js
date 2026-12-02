import {
  deleteGoboImage,
  disconnectDmx,
  getDmxInterface,
  getDmxPatch,
  getDmxStatus,
  goboImageUrl,
  importRekordboxDmxPatch,
  listOpenDmxUsbDevices,
  listFixtureProfiles,
  saveDmxInterface,
  saveDmxPatch,
  testDmxConnection,
  uploadGoboImage,
  validateDmxPatch,
  getDirectControls,
  publishDirectControls,
  getRemoteStatus,
  getRekordboxPaths,
  getStorageStatus,
  migrateStorage,
} from "./api.js?v=20260815-59";
import { setupDirectControlUi } from "./direct-control-ui.js?v=20260813-11";
import { localText } from "./i18n.js?v=20260815-81";
import { setupFixtureGroupingUi } from "./fixture-grouping-ui.js?v=20260811-2";

export function setupSettingsUi({
  preferences,
  onPrismOptionsChange,
  onMacroDatabasePathChange,
  loadFixtures,
  loadGroups,
  saveGroups,
}) {
  const trigger = document.querySelector("#setup-open");
  const dialog = document.querySelector("#setup-dialog");
  const close = document.querySelector("#setup-close");
  const tabs = [...dialog.querySelectorAll("[data-setup-tab]")];
  const pages = [...dialog.querySelectorAll("[data-setup-page]")];
  const controls = {
    language: document.querySelector("#setup-language"),
    rekordboxLightingPath: document.querySelector("#setup-rekordbox-lighting-path"),
    rekordboxFixtureDatabase: document.querySelector("#setup-rekordbox-fixture-database"),
    storageRoot: document.querySelector("#setup-storage-root"),
    bpm: document.querySelector("#setup-bpm"),
    speed: document.querySelector("#setup-speed"),
    loop: document.querySelector("#setup-loop"),
    showXmlButton: document.querySelector("#setup-show-xml-button"),
    showDmxButton: document.querySelector("#setup-show-dmx-button"),
    showOscButton: document.querySelector("#setup-show-osc-button"),
    showDmxDimmerButton: document.querySelector("#setup-show-dmx-dimmer-button"),
    oscEnabled: document.querySelector("#setup-osc-enabled"),
    oscIp: document.querySelector("#setup-osc-ip"),
    oscPort: document.querySelector("#setup-osc-port"),
    oscState: document.querySelector("#setup-osc-state"),
    showDirectControlPanel: document.querySelector("#setup-show-direct-control-panel"),
    remoteEnabled: document.querySelector("#setup-remote-enabled"),
    remoteUrl: document.querySelector("#setup-remote-url"),
    prismIntensity: document.querySelector("#setup-prism-intensity"),
    prismRayStep: document.querySelector("#setup-prism-ray-step"),
    goboRayDiffusion: document.querySelector("#setup-gobo-ray-diffusion"),
    goboRayThickness: document.querySelector("#setup-gobo-ray-thickness"),
    linkRotateWithPrism: document.querySelector("#setup-link-rotate-prism"),
    forcePrismForMh: document.querySelector("#setup-force-prism-mh"),
  };
  const dmxUi = setupDmxUi();
  const directControlUi = setupDirectControlUi({ getDirectControls, publishDirectControls });
  const fixtureGroupingUi = setupFixtureGroupingUi({ loadFixtures, loadGroups, saveGroups });

  function activateTab(name) {
    tabs.forEach((tab) => {
      const active = tab.dataset.setupTab === name;
      tab.setAttribute("aria-selected", String(active));
    });
    pages.forEach((page) => {
      page.hidden = page.dataset.setupPage !== name;
    });
    if (name === "interface") dmxUi.loadInterface();
    if (name === "patching") dmxUi.loadPatching();
    if (name === "direct-control") directControlUi.load();
    if (name === "fixture-grouping") fixtureGroupingUi.load();
    if (name === "remote-display") refreshRemoteDisplay();
    if (name === "general") refreshStorage();
  }

  async function refreshStorage() {
    const message = document.querySelector("#setup-storage-message");
    try {
      const status = await getStorageStatus();
      controls.storageRoot.value = status.selected_root || status.current_root || "";
      controls.storageRoot.dataset.currentRoot = status.current_root || "";
      message.textContent = "";
    } catch (error) {
      controls.storageRoot.disabled = true;
      document.querySelector("#setup-storage-choose").disabled = true;
      document.querySelector("#setup-storage-open").disabled = true;
      document.querySelector("#setup-storage-migrate").disabled = true;
      message.textContent = error.message;
    }
  }

  document.querySelector("#setup-storage-choose").addEventListener("click", async () => {
    const desktopApi = window.pywebview?.api;
    if (!desktopApi?.choose_save_directory) {
      document.querySelector("#setup-storage-message").textContent = localText(
        "Saisissez le chemin du répertoire utilisé par le backend.",
        "Enter the directory path used by the backend.",
      );
      controls.storageRoot.focus();
      return;
    }
    const selected = await desktopApi.choose_save_directory();
    if (selected) controls.storageRoot.value = selected;
  });
  document.querySelector("#setup-storage-open").addEventListener("click", async () => {
    const desktopApi = window.pywebview?.api;
    const path = controls.storageRoot.dataset.currentRoot || controls.storageRoot.value.trim();
    if (desktopApi?.open_directory && path) await desktopApi.open_directory(path);
  });
  document.querySelector("#setup-storage-migrate").addEventListener("click", async () => {
    const message = document.querySelector("#setup-storage-message");
    const path = controls.storageRoot.value.trim();
    if (!path) return;
    if (!window.confirm(localText(
      "Copier toutes les données vers ce répertoire ? L'ancienne racine sera conservée.",
      "Copy all data to this directory? The previous root will be kept.",
    ))) return;
    try {
      message.textContent = localText("Copie des données…", "Copying data…");
      const result = await migrateStorage(path);
      controls.storageRoot.value = result.selected_root || path;
      message.textContent = result.restart_required
        ? localText("Données copiées. Redémarrez l'application pour utiliser la nouvelle racine.", "Data copied. Restart the application to use the new root.")
        : localText("Ce répertoire est déjà utilisé.", "This directory is already in use.");
    } catch (error) {
      message.textContent = error.message;
    }
  });

  function synchronizeFromApplication() {
    controls.language.value = document.querySelector("#language-select").value;
    controls.rekordboxLightingPath.value = preferences.rekordbox_lighting_path || "";
    controls.rekordboxFixtureDatabase.value = preferences.rekordbox_fixture_database_path || "";
    controls.bpm.value = document.querySelector("#bpm").value;
    controls.speed.value = document.querySelector(
      "input[name=speed]:checked",
    ).value;
    controls.loop.checked = document.querySelector("#loop-enabled").checked;
    controls.showXmlButton.checked = preferences.show_xml_button;
    controls.showDmxButton.checked = preferences.show_dmx_button;
    controls.showOscButton.checked = preferences.show_osc_button;
    controls.showDmxDimmerButton.checked = preferences.show_dmx_dimmer_button;
    controls.showDirectControlPanel.checked = preferences.show_direct_control_panel;
    controls.remoteEnabled.checked = preferences.remote_display_enabled;
    controls.oscEnabled.checked = preferences.osc_enabled;
    controls.oscIp.value = preferences.osc_listen_ip;
    controls.oscPort.value = String(preferences.osc_listen_port);
    controls.prismIntensity.value = String(preferences.prism_intensity);
    controls.prismRayStep.value = String(preferences.prism_ray_step);
    controls.goboRayDiffusion.value = String(preferences.gobo_ray_diffusion);
    controls.goboRayThickness.value = String(preferences.gobo_ray_thickness);
    controls.linkRotateWithPrism.checked = preferences.link_rotate_with_prism;
    controls.forcePrismForMh.checked = preferences.force_prism_for_mh;
    updateSwitchOutputs();
  }

  function updateControl(selector, value, property = "value") {
    const control = document.querySelector(selector);
    control[property] = value;
    control.dispatchEvent(new Event("change", { bubbles: true }));
  }

  trigger.addEventListener("click", () => {
    synchronizeFromApplication();
    activateTab("general");
    dialog.showModal();
    if (!preferences.macro_database_path
      || !controls.rekordboxLightingPath.value
      || !controls.rekordboxFixtureDatabase.value) {
      detectRekordboxPaths();
    }
  });
  close.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => activateTab(tab.dataset.setupTab));
  });
  controls.language.addEventListener("change", () => {
    updateControl("#language-select", controls.language.value);
  });
  const updateRekordboxPaths = () => {
    preferences.rekordbox_lighting_path = controls.rekordboxLightingPath.value.trim();
    preferences.rekordbox_fixture_database_path = controls.rekordboxFixtureDatabase.value.trim();
    persistPathPreferences();
  };
  function persistPathPreferences() {
    window.dispatchEvent(new CustomEvent("displaypreferenceschange", { detail: preferences }));
  }
  [controls.rekordboxLightingPath, controls.rekordboxFixtureDatabase]
    .forEach((control) => control.addEventListener("change", updateRekordboxPaths));
  async function detectRekordboxPaths() {
    const message = document.querySelector("#setup-rekordbox-path-message");
    try {
      const paths = await getRekordboxPaths();
      controls.rekordboxLightingPath.value = paths.lighting_directory || "";
      controls.rekordboxFixtureDatabase.value = paths.fixture_database || "";
      Object.assign(preferences, {
        macro_database_path: paths.macro_database || "",
        rekordbox_lighting_path: controls.rekordboxLightingPath.value,
        rekordbox_fixture_database_path: controls.rekordboxFixtureDatabase.value,
      });
      onMacroDatabasePathChange(preferences.macro_database_path);
      persistPathPreferences();
      document.querySelector("#setup-rekordbox-path-status").innerHTML = [
        [localText("Système", "System"), paths.platform],
        ["macro.db3", paths.macro_database],
        ["user.db3", paths.user_database],
        [localText("Fixtures", "Fixtures"), paths.fixture_database],
        [localText("Installation", "Installation"), paths.installation_directory],
      ].filter(([, value]) => value).map(([label, value]) =>
        `<div><dt>${label}</dt><dd></dd></div>`).join("");
      [...document.querySelectorAll("#setup-rekordbox-path-status dd")]
        .forEach((node, index) => { node.textContent = [
          paths.platform, paths.macro_database, paths.user_database,
          paths.fixture_database, paths.installation_directory,
        ].filter(Boolean)[index]; });
      message.textContent = paths.complete
        ? localText("Configuration Rekordbox complète.", "Rekordbox configuration complete.", "Configuración de Rekordbox completa.")
        : localText("Détection partielle : vérifiez les chemins manquants.", "Partial detection: check the missing paths.", "Detección parcial: compruebe las rutas que faltan.");
    } catch (error) { message.textContent = error.message; }
  }
  document.querySelector("#setup-rekordbox-detect").addEventListener("click", detectRekordboxPaths);
  controls.bpm.addEventListener("change", () => {
    updateControl("#bpm", controls.bpm.value);
  });
  controls.speed.addEventListener("change", () => {
    updateControl(
      `input[name=speed][value="${controls.speed.value}"]`,
      true,
      "checked",
    );
  });
  controls.loop.addEventListener("change", () => {
    updateControl("#loop-enabled", controls.loop.checked, "checked");
  });
  const updateOsc = () => {
    Object.assign(preferences, { osc_enabled: controls.oscEnabled.checked, osc_listen_ip: controls.oscIp.value.trim() || "127.0.0.1", osc_listen_port: Number(controls.oscPort.value) || 4460 });
    updateSwitchOutputs();
    window.dispatchEvent(new CustomEvent("oscpreferenceschange", { detail: preferences }));
  };
  [controls.oscEnabled, controls.oscIp, controls.oscPort].forEach((control) => control.addEventListener("change", updateOsc));
  async function refreshRemoteDisplay() {
    try {
      const status = await getRemoteStatus();
      controls.remoteUrl.value = status.url;
      const qr = document.querySelector("#setup-remote-qrcode");
      qr.src = `/api/remote/qrcode?v=${Date.now()}`;
      qr.hidden = !preferences.remote_display_enabled;
      document.querySelector("#setup-remote-state").textContent = preferences.remote_display_enabled
        ? localText("Prêt sur le réseau local", "Ready on the local network", "Lista en la red local")
        : localText("Affichage distant désactivé", "Remote display disabled", "Pantalla remota desactivada");
    } catch (error) {
      document.querySelector("#setup-remote-state").textContent = error.message;
    }
  }
  controls.remoteEnabled.addEventListener("change", () => {
    preferences.remote_display_enabled = controls.remoteEnabled.checked;
    updateSwitchOutputs();
    window.dispatchEvent(new CustomEvent("displaypreferenceschange", { detail: preferences }));
    window.setTimeout(refreshRemoteDisplay, 150);
  });
  document.querySelector("#setup-remote-open").addEventListener("click", () => {
    if (controls.remoteUrl.value) window.open(controls.remoteUrl.value, "_blank", "noopener");
  });
  document.querySelector("#setup-remote-copy").addEventListener("click", async () => {
    await navigator.clipboard.writeText(controls.remoteUrl.value);
    document.querySelector("#setup-remote-state").textContent = localText(
      "Adresse copiée", "Address copied", "Dirección copiada",
    );
  });
  [controls.showXmlButton, controls.showDmxButton, controls.showOscButton, controls.showDmxDimmerButton,
    controls.showDirectControlPanel].forEach((control) => control.addEventListener("change", () => {
    Object.assign(preferences, {
      show_xml_button: controls.showXmlButton.checked,
      show_dmx_button: controls.showDmxButton.checked,
      show_osc_button: controls.showOscButton.checked,
      show_dmx_dimmer_button: controls.showDmxDimmerButton.checked,
      show_direct_control_panel: controls.showDirectControlPanel.checked,
    });
    window.dispatchEvent(new CustomEvent("displaypreferenceschange", { detail: preferences }));
  }));
  const updatePrismOptions = () => {
    updateSwitchOutputs();
    onPrismOptionsChange({
      prism_intensity: Number(controls.prismIntensity.value),
      prism_ray_step: Math.max(1, Math.trunc(Number(controls.prismRayStep.value))),
      gobo_ray_diffusion: Number(controls.goboRayDiffusion.value),
      gobo_ray_thickness: Number(controls.goboRayThickness.value),
      link_rotate_with_prism: controls.linkRotateWithPrism.checked,
      force_prism_for_mh: controls.forcePrismForMh.checked,
    });
  };
  [
    controls.prismIntensity,
    controls.prismRayStep,
    controls.goboRayDiffusion,
    controls.goboRayThickness,
    controls.linkRotateWithPrism,
    controls.forcePrismForMh,
  ].forEach((control) => control.addEventListener("change", updatePrismOptions));

  function updateSwitchOutputs() {
    [controls.linkRotateWithPrism, controls.forcePrismForMh, controls.oscEnabled, controls.remoteEnabled].forEach((control) => {
      control.closest(".edit-switch").querySelector("output").textContent =
        control.checked ? "ON" : "OFF";
    });
    controls.oscState.textContent = controls.oscEnabled.checked
      ? localText("Activé", "Enabled")
      : localText("Désactivé", "Disabled");
  }
  window.addEventListener("languagechange", updateSwitchOutputs);
}

function setupDmxUi() {
  const type = document.querySelector("#dmx-interface-type");
  const enabled = document.querySelector("#dmx-enabled");
  const interfaceMessage = document.querySelector("#dmx-interface-message");
  const interfaceState = document.querySelector("#dmx-interface-state");
  const patchBody = document.querySelector("#dmx-patch-entries");
  const patchMessage = document.querySelector("#dmx-patch-message");
  const emptyPatch = document.querySelector("#dmx-empty-patch");
  const goboDialog = document.querySelector("#gobo-dialog");
  const goboDialogFixture = document.querySelector("#gobo-dialog-fixture");
  const goboDialogSlots = document.querySelector("#gobo-dialog-slots");
  const goboDialogMessage = document.querySelector("#gobo-dialog-message");
  const goboApplyIdentical = document.querySelector("#gobo-apply-identical");
  let activeGoboEntryId = null;
  const goboPreviewRevisions = new Map();
  let profiles = [];
  let patch = { schema_version: 1, entries: [] };

  function updateInterfaceFields(announce = false) {
    document.querySelector("#dmx-artnet-settings").hidden = type.value !== "artnet";
    const usbSelected = [
      "open_dmx_usb",
      "enttec_dmx_usb_pro",
    ].includes(type.value);
    document.querySelector("#dmx-usb-settings").hidden = !usbSelected;
    document.querySelector("#dmx-usb-legend").textContent =
      type.value === "enttec_dmx_usb_pro"
        ? "DMX USB Pro"
        : "Open DMX USB";
    const refreshRate = document.querySelector("#dmx-refresh-rate");
    refreshRate.max = usbSelected ? "40" : "44";
    if (Number(refreshRate.value) > Number(refreshRate.max)) {
      refreshRate.value = refreshRate.max;
    }
    enabled.disabled = type.value === "disabled";
    if (enabled.disabled) enabled.checked = false;
    if (announce && type.value === "enttec_dmx_usb_pro") {
      interfaceMessage.textContent = localText(
        "DMX USB Pro sélectionnée · choisissez le port puis testez la connexion.",
        "DMX USB Pro selected · choose the port, then test the connection.",
      );
    } else if (announce && type.value === "open_dmx_usb") {
      interfaceMessage.textContent = localText(
        "Open DMX USB sélectionnée · choisissez le port puis testez la connexion.",
        "Open DMX USB selected · choose the port, then test the connection.",
      );
    }
  }

  async function loadUsbDevices(selectedDevice = "") {
    const select = document.querySelector("#dmx-usb-device");
    try {
      const result = await listOpenDmxUsbDevices();
      select.replaceChildren();
      if (selectedDevice && !result.devices.some((item) => item.device === selectedDevice)) {
        select.add(new Option(`${selectedDevice} (${localText("indisponible", "unavailable")})`, selectedDevice));
      }
      result.devices.forEach((item) => {
        const suffix = item.ftdi ? " · FTDI" : "";
        select.add(new Option(`${item.description} · ${item.device}${suffix}`, item.device));
      });
      if (!select.options.length) {
        select.add(new Option(localText("Aucune interface détectée", "No interface detected"), ""));
      }
      select.value = selectedDevice || result.devices[0]?.device || "";
    } catch (error) {
      interfaceMessage.textContent = error.message;
    }
  }

  async function loadInterface() {
    try {
      const configuration = await getDmxInterface();
      type.value = configuration.interface_type;
      enabled.checked = configuration.enabled;
      setValue("#dmx-refresh-rate", configuration.refresh_rate);
      setValue("#dmx-artnet-host", configuration.artnet_host);
      setValue("#dmx-artnet-port", configuration.artnet_port);
      setValue("#dmx-artnet-net", configuration.artnet_net);
      setValue("#dmx-artnet-subnet", configuration.artnet_subnet);
      setValue("#dmx-artnet-universe", configuration.artnet_universe);
      document.querySelector("#dmx-artnet-broadcast").checked =
        configuration.artnet_broadcast;
      await loadUsbDevices(configuration.usb_device || "");
      updateInterfaceFields();
      await refreshDmxStatus();
      interfaceMessage.textContent = "";
    } catch (error) {
      interfaceMessage.textContent = error.message;
    }
  }

  async function persistInterface() {
    const configuration = interfaceConfiguration();
    try {
      const saved = await saveDmxInterface(configuration);
      try {
        renderInterfaceState(saved);
      } catch (renderError) {
        console.warn("État DMX enregistré mais non rafraîchi", renderError);
      }
      interfaceMessage.textContent = localText(
        "Configuration enregistrée.",
        "Configuration saved.",
      );
      window.dispatchEvent(new Event("dmxconfigurationchange"));
    } catch (error) {
      interfaceMessage.textContent = error.message;
    }
  }

  function interfaceConfiguration() {
    return {
      schema_version: 1,
      interface_type: type.value,
      enabled: enabled.checked,
      refresh_rate: numberValue("#dmx-refresh-rate"),
      artnet_host: value("#dmx-artnet-host"),
      artnet_port: numberValue("#dmx-artnet-port"),
      artnet_broadcast: document.querySelector("#dmx-artnet-broadcast").checked,
      artnet_net: numberValue("#dmx-artnet-net"),
      artnet_subnet: numberValue("#dmx-artnet-subnet"),
      artnet_universe: numberValue("#dmx-artnet-universe"),
      usb_device: value("#dmx-usb-device") || null,
    };
  }

  async function testInterfaceConnection() {
    try {
      const result = await testDmxConnection(interfaceConfiguration());
      const labels = {
        artnet: "Art-Net",
        open_dmx_usb: "Open DMX USB",
        enttec_dmx_usb_pro: "DMX USB Pro",
      };
      if (result.hardware_verification === "protocol_verified") {
        const serial = result.serial_number
          ? ` · S/N ${result.serial_number}`
          : "";
        interfaceMessage.textContent = localText(
          `DMX USB Pro détecté et vérifié · firmware ${result.firmware_version}${serial}.`,
          `DMX USB Pro detected and verified · firmware ${result.firmware_version}${serial}.`,
        );
        return;
      }
      if (result.hardware_verification === "ftdi_compatible") {
        const serial = result.serial_number
          ? ` · S/N ${result.serial_number}`
          : "";
        interfaceMessage.textContent = localText(
          `Interface FTDI compatible Open DMX détectée${serial}.`,
          `Open DMX-compatible FTDI interface detected${serial}.`,
        );
        return;
      }
      interfaceMessage.textContent = localText(
        `Test ${labels[result.interface_type]} réussi · ${result.bytes_sent} octets envoyés.`,
        `${labels[result.interface_type]} test successful · ${result.bytes_sent} bytes sent.`,
      );
    } catch (error) {
      interfaceMessage.textContent = error.message;
    }
  }

  function renderInterfaceState(configuration) {
    const labels = {
      disabled: localText("Désactivée", "Disabled"),
      artnet: "Art-Net",
      open_dmx_usb: "Open DMX USB",
      enttec_dmx_usb_pro: "DMX USB Pro",
    };
    interfaceState.textContent = configuration.enabled
      ? `${labels[configuration.interface_type]} · ${localText("autorisée", "enabled")}`
      : `${labels[configuration.interface_type]} · ${localText("inactive", "inactive")}`;
    if (configuration.enabled) {
      interfaceState.classList.add("active");
    } else {
      interfaceState.classList.remove("active");
    }
  }

  async function refreshDmxStatus() {
    const status = await getDmxStatus();
    const labels = {
      disabled: localText("Désactivée", "Disabled"),
      artnet: "Art-Net",
      open_dmx_usb: "Open DMX USB",
      enttec_dmx_usb_pro: "DMX USB Pro",
    };
    if (status.connected) {
      interfaceState.textContent = status.output_active
        ? `${labels[status.interface_type]} · ${localText("émission active", "output active")}`
        : `${labels[status.interface_type]} · ${localText("connecté", "connected")} · blackout`;
    } else {
      interfaceState.textContent = status.enabled
        ? `${labels[status.interface_type]} · ${localText("autorisée", "enabled")}`
        : `${labels[status.interface_type]} · ${localText("inactive", "inactive")}`;
    }
    interfaceState.classList.toggle("active", status.connected);
    return status;
  }

  async function loadPatching() {
    try {
      const [loadedProfiles, loadedPatch] = await Promise.all([
        listFixtureProfiles(),
        getDmxPatch(),
      ]);
      profiles = loadedProfiles;
      patch = loadedPatch;
      renderPatch();
      patchMessage.textContent = "";
    } catch (error) {
      patchMessage.textContent = error.message;
    }
  }

  async function importRekordboxPatch() {
    if (patch.entries.length && !window.confirm(
      localText(
        "Remplacer le patch DMX actuel par le lieu actif de Rekordbox ?",
        "Replace the current DMX patch with the active Rekordbox venue?",
      ),
    )) return;
    patchMessage.textContent = localText(
      "Import du patch Rekordbox…",
      "Importing Rekordbox patch…",
    );
    try {
      const result = await importRekordboxDmxPatch();
      patch = result.patch;
      profiles = await listFixtureProfiles();
      renderPatch();
      const ignored = result.unsupported_fixture_ids.length
        ? localText(
          ` · ${result.unsupported_fixture_ids.length} cible(s) non simulée(s) désactivée(s)`,
          ` · ${result.unsupported_fixture_ids.length} unsupported target(s) disabled`,
        )
        : "";
      patchMessage.textContent = localText(
        `${result.fixture_count} appareils importés depuis « ${result.venue_name} »`
          + ` · ${result.profile_count} profils · ${result.universe_count} univers`,
        `${result.fixture_count} fixtures imported from “${result.venue_name}”`
          + ` · ${result.profile_count} profiles · ${result.universe_count} universes`,
      ) + ignored;
    } catch (error) {
      patchMessage.textContent = localText(
        `Import Rekordbox impossible : ${error.message}`,
        `Unable to import Rekordbox patch: ${error.message}`,
      );
    }
  }

  function renderPatch() {
    const displayedEntries = [...patch.entries].sort(
      (left, right) =>
        left.universe - right.universe
        || left.address - right.address
        || left.entry_id.localeCompare(right.entry_id),
    );
    patchBody.replaceChildren(...displayedEntries.map((entry) => {
      const row = document.createElement("tr");
      const profile = profiles.find((item) => item.profile_id === entry.profile_id);
      row.append(
        fixtureCell(entry),
        cell(`${profile?.model || entry.profile_id} / ${entry.mode}`),
        cell(String(entry.universe)),
        cell(String(entry.address)),
        cell(String(entry.channel_count)),
      );
      const enabledCell = document.createElement("td");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = entry.enabled;
      checkbox.addEventListener("change", async () => {
        const previous = entry.enabled;
        entry.enabled = checkbox.checked;
        checkbox.disabled = true;
        try {
          patch = await saveDmxPatch(patch);
          renderPatch();
          window.dispatchEvent(new Event("dmxpatchchange"));
          patchMessage.textContent = localText(
            "Visibilité 3D mise à jour.",
            "3D visibility updated.",
          );
        } catch (error) {
          entry.enabled = previous;
          renderPatch();
          patchMessage.textContent = error.message;
        }
      });
      enabledCell.append(checkbox);
      const actionCell = document.createElement("td");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "dmx-remove";
      remove.textContent = localText("Supprimer", "Remove");
      remove.addEventListener("click", () => {
        patch.entries = patch.entries.filter(
          (item) => item.entry_id !== entry.entry_id,
        );
        renderPatch();
      });
      if (profile?.gobo_wheels?.length) {
        const gobos = document.createElement("button");
        gobos.type = "button";
        gobos.className = "dmx-gobo-open";
        gobos.textContent = "Gobo";
        gobos.addEventListener("click", () => openGoboDialog(entry.entry_id));
        actionCell.append(gobos);
      }
      actionCell.append(remove);
      row.append(enabledCell, actionCell);
      return row;
    }));
    emptyPatch.hidden = patch.entries.length > 0;
  }

  async function openGoboDialog(entryId) {
    try {
      patch = await saveDmxPatch(patch);
      renderPatch();
      const entry = patch.entries.find((item) => item.entry_id === entryId);
      const profile = profiles.find((item) => item.profile_id === entry?.profile_id);
      if (!entry || !profile?.gobo_wheels?.length) return;
      activeGoboEntryId = entry.entry_id;
      goboDialogFixture.textContent =
        `${entry.display_name || patchFixtureLabel(entry.fixture_id)} · ${profile.manufacturer} ${profile.model}`;
      goboApplyIdentical.checked = Boolean(entry.gobo_apply_to_identical);
      renderGoboApplyIdentical();
      renderGoboSlots(entry, profile);
      goboDialogMessage.textContent = "";
      goboDialog.showModal();
    } catch (error) {
      patchMessage.textContent = error.message;
    }
  }

  function renderGoboSlots(entry, profile) {
    const cards = profile.gobo_wheels.flatMap((wheel) =>
      wheel.slots.map((slot) =>
        goboSlotCard(entry, profile, wheel.wheel, slot)));
    goboDialogSlots.replaceChildren(...cards);
  }

  function goboSlotCard(entry, profile, wheel, slot) {
    const key = `${wheel}:${slot.position}`;
    const card = document.createElement("article");
    card.className = "gobo-slot-card";
    const heading = document.createElement("h3");
    heading.textContent = `${localText("Roue", "Wheel")} ${wheel}`
      + ` · ${localText("Gobo", "Gobo")} ${slot.position}`;
    const preview = document.createElement("div");
    preview.className = "gobo-slot-preview";
    if (entry.gobo_images?.[key]) {
      const image = document.createElement("img");
      image.src = goboImageUrl(
        entry.entry_id,
        wheel,
        slot.position,
        `${entry.gobo_images[key]}-${goboPreviewRevisions.get(
          `${entry.entry_id}:${key}`,
        ) || ""}`,
      );
      image.alt = heading.textContent;
      preview.append(image);
    } else {
      preview.textContent = localText("Aucune image", "No image");
    }
    const actions = document.createElement("div");
    actions.className = "gobo-slot-actions";
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/svg+xml,image/png,image/jpeg,image/webp,.svg";
    input.hidden = true;
    const choose = document.createElement("button");
    choose.type = "button";
    choose.textContent = entry.gobo_images?.[key]
      ? localText("Remplacer", "Replace")
      : localText("Ajouter une image", "Add image");
    choose.addEventListener("click", () => input.click());
    input.addEventListener("change", async () => {
      const file = input.files?.[0];
      if (!file) return;
      try {
        const result = await uploadGoboImage(
          entry.entry_id,
          wheel,
          slot.position,
          file,
        );
        goboPreviewRevisions.set(
          `${entry.entry_id}:${key}`,
          Date.now(),
        );
        entry.gobo_images = result.gobo_images;
        const currentEntry = applyGoboImagesLocally(entry, result.gobo_images);
        renderGoboSlots(currentEntry || entry, profile);
        window.dispatchEvent(new Event("dmxpatchchange"));
        goboDialogMessage.textContent = localText(
          "Image enregistrée.",
          "Image saved.",
        );
      } catch (error) {
        goboDialogMessage.textContent = error.message;
      }
    });
    actions.append(choose, input);
    if (entry.gobo_images?.[key]) {
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger-button";
      remove.textContent = localText("Supprimer", "Remove");
      remove.addEventListener("click", async () => {
        try {
          const result = await deleteGoboImage(
            entry.entry_id,
            wheel,
            slot.position,
          );
          entry.gobo_images = result.gobo_images;
          const currentEntry = applyGoboImagesLocally(entry, result.gobo_images);
          renderGoboSlots(currentEntry || entry, profile);
          window.dispatchEvent(new Event("dmxpatchchange"));
        } catch (error) {
          goboDialogMessage.textContent = error.message;
        }
      });
      actions.append(remove);
    }
    card.append(heading, preview, actions);
    return card;
  }

  function applyGoboImagesLocally(sourceEntry, images) {
    let selected;
    patch.entries.forEach((item) => {
      const matches = item.entry_id === sourceEntry.entry_id
        || (
          sourceEntry.gobo_apply_to_identical
          && item.profile_id === sourceEntry.profile_id
          && item.mode === sourceEntry.mode
        );
      if (matches) item.gobo_images = { ...images };
      if (item.entry_id === sourceEntry.entry_id) selected = item;
    });
    return selected;
  }

  async function persistPatch() {
    try {
      const diagnostic = await validateDmxPatch(patch);
      if (!diagnostic.valid) {
        patchMessage.textContent = diagnostic.errors.join(" · ");
        return;
      }
      patch = await saveDmxPatch(patch);
      renderPatch();
      const currentEntry = patch.entries.find(
        (item) => item.entry_id === activeGoboEntryId,
      );
      const profile = profiles.find(
        (item) => item.profile_id === currentEntry?.profile_id,
      );
      if (currentEntry && profile) renderGoboSlots(currentEntry, profile);
      window.dispatchEvent(new Event("dmxpatchchange"));
      patchMessage.textContent = localText(
        "Patch DMX valide et enregistré.",
        "DMX patch is valid and saved.",
      );
    } catch (error) {
      patchMessage.textContent = error.message;
    }
  }

  type.addEventListener("change", async () => {
    try {
      await disconnectDmx();
      updateInterfaceFields(true);
    } catch (error) {
      updateInterfaceFields(false);
      interfaceMessage.textContent = error.message;
    }
  });
  document.querySelector("#dmx-interface-save").addEventListener(
    "click",
    persistInterface,
  );
  document.querySelector("#dmx-usb-refresh").addEventListener("click", () => {
    loadUsbDevices(value("#dmx-usb-device"));
  });
  document.querySelector("#dmx-test-connection").addEventListener("click", () => {
    testInterfaceConnection();
  });
  document.querySelector("#gobo-dialog-close").addEventListener(
    "click",
    () => goboDialog.close(),
  );
  goboDialog.addEventListener("click", (event) => {
    if (event.target === goboDialog) goboDialog.close();
  });
  goboApplyIdentical.addEventListener("change", async () => {
    const entry = patch.entries.find(
      (item) => item.entry_id === activeGoboEntryId,
    );
    if (!entry) return;
    const identicalEntries = patch.entries.filter(
      (item) =>
        item.profile_id === entry.profile_id
        && item.mode === entry.mode,
    );
    identicalEntries.forEach((item) => {
      item.gobo_apply_to_identical = goboApplyIdentical.checked;
      if (goboApplyIdentical.checked) {
        item.gobo_images = { ...entry.gobo_images };
      }
    });
    renderGoboApplyIdentical();
    try {
      patch = await saveDmxPatch(patch);
      renderPatch();
      goboDialogMessage.textContent = localText(
        "Préférence des appareils identiques enregistrée.",
        "Identical fixtures preference saved.",
      );
    } catch (error) {
      goboDialogMessage.textContent = error.message;
    }
  });

  function renderGoboApplyIdentical() {
    goboApplyIdentical.closest(".edit-switch").querySelector("output").value =
      goboApplyIdentical.checked ? "ON" : "OFF";
  }
  document.querySelector("#dmx-rekordbox-import").addEventListener(
    "click",
    importRekordboxPatch,
  );
  document.querySelector("#dmx-patch-save").addEventListener(
    "click",
    persistPatch,
  );
  document.querySelector("#dmx-patch-clear").addEventListener("click", () => {
    if (!patch.entries.length) {
      patchMessage.textContent = localText(
        "Le patch est déjà vide.",
        "The patch is already empty.",
      );
      return;
    }
    if (!window.confirm(localText(
      "Supprimer toutes les fixtures du patch DMX ?",
      "Remove all fixtures from the DMX patch?",
    ))) return;
    patch.entries = [];
    renderPatch();
    patchMessage.textContent = localText(
      "Toutes les fixtures ont été retirées. Enregistrez le patch pour confirmer.",
      "All fixtures have been removed. Save the patch to confirm.",
    );
  });
  window.addEventListener("languagechange", () => {
    renderPatch();
    refreshDmxStatus().catch(() => {});
  });
  updateInterfaceFields();

  return { loadInterface, loadPatching };

  function fixtureCell(entry) {
    const element = document.createElement("td");
    element.textContent = entry.display_name || patchFixtureLabel(entry.fixture_id);
    return element;
  }
}

function patchFixtureLabel(fixtureId) {
  return fixtureId;
}

function value(selector) {
  return document.querySelector(selector).value;
}

function numberValue(selector) {
  return Number(value(selector));
}

function setValue(selector, nextValue) {
  document.querySelector(selector).value = String(nextValue);
}

function cell(text) {
  const element = document.createElement("td");
  element.textContent = text;
  return element;
}
