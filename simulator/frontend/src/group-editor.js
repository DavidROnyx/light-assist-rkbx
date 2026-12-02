import { localText } from "./i18n.js?v=20260802-41";

export function setupGroupEditor({
  loadAssignments,
  publishAssignments,
  getGroupScenes,
}) {
  const workspace = document.querySelector(".workspace");
  const panel = document.querySelector("#group-editor-panel");
  const open = document.querySelector("#group-editor-open");
  const close = document.querySelector("#group-editor-close");
  const intensity = document.querySelector("#group-editor-intensity");
  const mood = document.querySelector("#group-editor-mood");
  const sources = document.querySelector("#group-editor-sources");
  const targets = document.querySelector("#group-editor-targets");
  const publish = document.querySelector("#group-editor-publish");
  const restore = document.querySelector("#group-editor-restore");
  const message = document.querySelector("#group-editor-message");
  let payload;
  let pending = new Map();

  function setOpen(visible) {
    panel.hidden = !visible;
    workspace.classList.toggle("group-editor-open", visible);
    if (visible) {
      workspace.classList.add("panel-hidden");
      document.querySelector("#dmx-dimmer-close")?.click();
      window.dispatchEvent(new CustomEvent("leftpanelopen", {
        detail: { panel: "group-editor" },
      }));
      load();
    }
    window.dispatchEvent(new Event("resize"));
  }

  async function load() {
    publish.disabled = true;
    restore.disabled = true;
    message.textContent = localText(
      "Chargement des affectations…",
      "Loading assignments…",
    );
    try {
      payload = await loadAssignments();
      pending = new Map();
      renderFilters();
      render();
      restore.disabled = false;
      message.textContent = "";
    } catch (error) {
      payload = undefined;
      sources.replaceChildren();
      targets.replaceChildren();
      message.textContent = localText(
        error.message,
        "Unable to load the local Rekordbox macro.db3 file.",
      );
    }
  }

  function renderFilters() {
    const group = getGroupScenes();
    const preferredIntensity = group[0]?.intensity || "";
    const preferredMood = group[0]?.mood || "";
    intensity.replaceChildren(
      ...payload.intensities.map((value) => new Option(value, value)),
    );
    mood.replaceChildren(
      ...payload.moods.map((value) => new Option(value, value)),
    );
    if (payload.intensities.includes(preferredIntensity)) {
      intensity.value = preferredIntensity;
    }
    if (payload.moods.includes(preferredMood)) mood.value = preferredMood;
  }

  function render() {
    renderSources();
    renderTargets();
    publish.disabled = pending.size === 0;
  }

  function renderSources() {
    const cards = getGroupScenes().map((scene) => {
      const card = document.createElement("div");
      const macroId = Number(scene.macro_id);
      card.className = "group-editor-card";
      card.draggable = Number.isInteger(macroId);
      card.innerHTML = `<strong></strong><small></small>`;
      card.querySelector("strong").textContent = scene.phase || scene.name;
      card.querySelector("small").textContent =
        `${scene.macro_id} · ${scene.name}`;
      if (!card.draggable) {
        card.title = localText(
          "Cette macro ne possède pas d’identifiant Rekordbox numérique.",
          "This macro does not have a numeric Rekordbox ID.",
        );
      }
      card.addEventListener("dragstart", (event) => {
        event.dataTransfer.effectAllowed = "copy";
        event.dataTransfer.setData("application/x-rekordbox-macro", JSON.stringify({
          macro_id: macroId,
          macro_name: scene.phase || scene.name,
        }));
      });
      return card;
    });
    sources.replaceChildren(...cards);
    if (!cards.length) {
      sources.textContent = localText(
        "Aucune macro dans le groupe courant.",
        "No macro in the current group.",
      );
    }
  }

  function renderTargets() {
    const assignments = filteredAssignments();
    const cards = assignments.map((assignment) => {
      const key = assignmentKey(assignment);
      const selected = pending.get(key);
      const card = document.createElement("div");
      card.className = "group-editor-card group-editor-target";
      card.classList.toggle("pending", Boolean(selected));
      card.innerHTML = `<strong></strong><small></small>`;
      card.querySelector("strong").textContent =
        assignment.initial_macro_name || `Phase ${assignment.phase}`;
      card.querySelector("small").textContent = selected
        ? `${localText("Nouveau", "New")}: ${selected.macro_name} · #${selected.macro_id}`
        : `${localText("Actuel", "Current")}: ${assignment.macro_name} · #${assignment.macro_id}`;
      card.addEventListener("dragover", (event) => {
        if (!event.dataTransfer.types.includes("application/x-rekordbox-macro")) {
          return;
        }
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
        card.classList.add("drag-over");
      });
      card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
      card.addEventListener("drop", (event) => {
        event.preventDefault();
        card.classList.remove("drag-over");
        const macro = JSON.parse(
          event.dataTransfer.getData("application/x-rekordbox-macro"),
        );
        pending.set(key, { assignment, ...macro });
        renderTargets();
        publish.disabled = false;
      });
      return card;
    });
    targets.replaceChildren(...cards);
    if (!cards.length) {
      targets.textContent = localText(
        "Aucune affectation pour cette combinaison.",
        "No assignment for this combination.",
      );
    }
  }

  async function save() {
    publish.disabled = true;
    message.textContent = localText(
      "Enregistrement dans Rekordbox…",
      "Saving to Rekordbox…",
    );
    try {
      const result = await publishAssignments(
        [...pending.values()].map(({ assignment, macro_id }) => ({
          macro_pattern_id: assignment.macro_pattern_id,
          phase: assignment.phase,
          macro_id,
          initial_macro_id: assignment.initial_macro_id,
        })),
      );
      await load();
      message.textContent = localText(
        `${result.assignments_updated} affectation(s) enregistrée(s). Sauvegarde : ${result.backup_path}`,
        `${result.assignments_updated} assignment(s) saved. Backup: ${result.backup_path}`,
      );
    } catch (error) {
      publish.disabled = false;
      message.textContent = `${localText(
        "Impossible d’enregistrer les affectations dans Rekordbox",
        "Unable to save assignments to Rekordbox",
      )}: ${error.message}`;
    }
  }

  async function restoreDefaults() {
    const assignments = filteredAssignments().filter(
      (item) => item.macro_id !== item.initial_macro_id,
    );
    if (!assignments.length) {
      message.textContent = localText(
        "Les affectations affichées utilisent déjà les valeurs par défaut.",
        "The displayed assignments already use the defaults.",
      );
      return;
    }
    if (!window.confirm(localText(
      `Restaurer ${assignments.length} affectation(s) Rekordbox pour ${intensity.value} / ${mood.value} ?`,
      `Restore ${assignments.length} Rekordbox assignment(s) for ${intensity.value} / ${mood.value}?`,
    ))) return;
    restore.disabled = true;
    publish.disabled = true;
    message.textContent = localText(
      "Restauration des valeurs Rekordbox…",
      "Restoring Rekordbox defaults…",
    );
    try {
      const result = await publishAssignments(assignments.map((assignment) => ({
        macro_pattern_id: assignment.macro_pattern_id,
        phase: assignment.phase,
        macro_id: assignment.initial_macro_id,
        initial_macro_id: assignment.initial_macro_id,
      })));
      await load();
      message.textContent = localText(
        `${result.assignments_updated} affectation(s) restaurée(s). Sauvegarde : ${result.backup_path}`,
        `${result.assignments_updated} assignment(s) restored. Backup: ${result.backup_path}`,
      );
    } catch (error) {
      message.textContent = localText(
        error.message,
        "Unable to restore Rekordbox defaults.",
      );
    } finally {
      restore.disabled = false;
    }
  }

  function filteredAssignments() {
    return payload?.assignments.filter((item) =>
      item.intensity === intensity.value && item.mood === mood.value) || [];
  }

  open.addEventListener("click", () => setOpen(true));
  close.addEventListener("click", () => setOpen(false));
  intensity.addEventListener("change", renderTargets);
  mood.addEventListener("change", renderTargets);
  publish.addEventListener("click", save);
  restore.addEventListener("click", restoreDefaults);
  document.querySelector("#placement-panel-show").addEventListener(
    "click",
    () => setOpen(false),
  );
  document.querySelector("#dmx-dimmer-open").addEventListener(
    "click",
    () => setOpen(false),
  );
  window.addEventListener("languagechange", () => {
    if (payload) render();
  });
}

function assignmentKey(assignment) {
  return `${assignment.macro_pattern_id}:${assignment.phase}`;
}
