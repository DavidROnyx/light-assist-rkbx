import { localText } from "./i18n.js?v=20260807-49";
import { renderFixtureActivity } from "./fixture-activity.js?v=20260811-7";

const SVG_NS = "http://www.w3.org/2000/svg";
const FIXTURE_CATEGORY_ORDER = ["BAR", "PAR", "MH", "MIRRORBALL", "EFFECT", "STROBE"];
const FIXTURE_GROUP_COUNT = 16;

export function setupMacroEditor({ listFixtures, loadDocument, saveDocument, loadGroups, loadPlacements, createMovementPreset, loadPalette, loadMacroPalette, seek, onIsolationChange }) {
  const tr = (french, english, spanish) => localText(french, english, spanish);
  const panel = document.querySelector("#macro-editor-dialog");
  const application = document.querySelector(".application");
  const fixtureSelect = document.querySelector("#macro-editor-fixture");
  const treePanel = document.querySelector("#macro-editor-tree-panel");
  const overviewPanel = document.querySelector("#macro-editor-overview-panel");
  const fixtureActivity = document.querySelector("#macro-editor-fixture-activity");
  const groupList = document.querySelector("#macro-editor-group-list");
  const selectionOverview = document.querySelector("#macro-editor-selection-overview");
  const timeline = document.querySelector("#macro-editor-timeline");
  const inspector = document.querySelector("#macro-editor-inspector");
  const status = document.querySelector("#macro-editor-status");
  const dirtyStatus = document.querySelector("#macro-editor-dirty-status");
  const saveButton = document.querySelector("#macro-editor-save");
  const undoButton = document.querySelector("#macro-editor-undo");
  const redoButton = document.querySelector("#macro-editor-redo");
  const closeButton = document.querySelector("#macro-editor-close");
  const deleteButton = document.querySelector("#macro-editor-delete");
  const copyButton = document.querySelector("#macro-editor-copy");
  const pasteButton = document.querySelector("#macro-editor-paste");
  const contextMenu = document.querySelector("#macro-editor-context-menu");
  const contextCopyButton = document.querySelector("#macro-editor-context-copy");
  const contextPasteButton = document.querySelector("#macro-editor-context-paste");
  const contextDeleteButton = document.querySelector("#macro-editor-context-delete");
  const contextAddButtons = [...document.querySelectorAll("[data-context-add]")];
  const isolateInput = document.querySelector("#macro-editor-isolate");
  const isolateState = document.querySelector("#macro-editor-isolate-state");
  let model;
  let history = [];
  let future = [];
  let selection;
  let playhead = 0;
  let fixtures = [];
  let groups = [];
  let placements = [];
  const selectedFixtureIds = new Set();
  const selectedGroupIds = new Set();
  const selectedDocuments = new Map();
  let overviewRequest = 0;
  let macroRefreshRequest = 0;
  let colourPalette = [];
  let macroColourPalette = [];
  let clipboard;
  let contextPasteBeat;
  let brightnessSelectionRange;
  let intensityEffect;
  let intensityEffects = [];
  let appliedIntensityEffects;
  let loadedIntensityWaveform;
  let intensityEditMode = false;
  let intensityInspectorOpen = false;
  let intensityClearPending = false;
  let appliedIntensityClearAll = false;
  let dirty = false;
  const familyPropagation = new Map();
  const brightnessPropagation = { phaseBeats: 0, shiftDirection: "right" };

  const translateControls = () => {
    undoButton.textContent = tr("Annuler", "Undo", "Deshacer");
    redoButton.textContent = tr("Rétablir", "Redo", "Rehacer");
    closeButton.textContent = tr(
      "Quitter l’éditeur de macro",
      "Exit macro editor",
      "Salir del editor de macros",
    );
    saveButton.textContent = tr("Appliquer à tous", "Apply all", "Aplicar a todos");
  };
  translateControls();

  const clone = (value) => structuredClone(value);
  const snap = (value) => {
    const step = Number(document.querySelector("#macro-editor-snap").value);
    return step ? Math.round(value / step) * step : value;
  };
  const number = (value) => Number.parseFloat(value);
  const sourceFixtureId = (referenceId) => fixtures.find((fixture) =>
    fixture.instances?.some((instance) => instance.instance_id === referenceId)
  )?.fixture_id || referenceId;
  const preferredReference = (fixtureId) => fixtureId;
  const displayLabel = (referenceId) => fixtureShortLabel(sourceFixtureId(referenceId));
  const notifyIsolationChange = () => onIsolationChange({
    enabled: isolateInput.checked,
    fixtureIds: [...selectedFixtureIds],
    editorOpen: !panel.hidden,
  });
  const renderFixtureSelect = (selectedReference) => {
    const categories = new Map();
    fixtures.forEach((fixture) => {
      const category = fixture.category
        || groupLabel(fixtureGroup(fixture.fixture_id));
      if (!categories.has(category)) categories.set(category, []);
      categories.get(category).push(fixture);
    });
    const orderedCategories = [...categories.entries()].sort(([left], [right]) => {
      const leftIndex = FIXTURE_CATEGORY_ORDER.indexOf(left);
      const rightIndex = FIXTURE_CATEGORY_ORDER.indexOf(right);
      return (leftIndex < 0 ? FIXTURE_CATEGORY_ORDER.length : leftIndex)
        - (rightIndex < 0 ? FIXTURE_CATEGORY_ORDER.length : rightIndex)
        || left.localeCompare(right);
    });
    fixtureSelect.replaceChildren(...orderedCategories.map(([category, categoryFixtures]) => {
      const group = document.createElement("optgroup");
      group.label = category;
      group.append(...categoryFixtures.map((fixture) => {
        const option = document.createElement("option");
        option.value = fixture.fixture_id;
        option.textContent = fixtureShortLabel(fixture.fixture_id);
        return option;
      }));
      return group;
    }));
    const selectedFixtureId = sourceFixtureId(selectedReference);
    if (selectedFixtureId && fixtures.some(
      (fixture) => fixture.fixture_id === selectedFixtureId,
    )) fixtureSelect.value = selectedFixtureId;
  };
  const setDirty = (next) => {
    dirty = next;
    panel.classList.toggle("has-unsaved-changes", dirty);
    dirtyStatus.hidden = !dirty;
    dirtyStatus.textContent = dirty
      ? tr("Modifications non appliquées", "Unapplied changes", "Cambios no aplicados")
      : "";
  };
  const markDirty = () => {
    setDirty(true);
    saveButton.disabled = false;
    undoButton.disabled = history.length === 0;
    redoButton.disabled = future.length === 0;
  };
  const changed = () => {
    markDirty();
    render();
  };
  const checkpoint = () => {
    history.push(clone(model));
    if (history.length > 50) history.shift();
    future = [];
  };

  async function open() {
    translateControls();
    const [settings, bankPalette] = await Promise.all([
      colourPalette.length
        ? Promise.resolve({ palette: colourPalette })
        : loadPalette().catch(() => ({ palette: [] })),
      loadMacroPalette().catch(() => ({ palette: [] })),
    ]);
    colourPalette = settings.palette || [];
    macroColourPalette = bankPalette.palette || [];
    const placementProfile = await loadPlacements().catch(() => ({ fixtures: [] }));
    [fixtures, groups] = await Promise.all([listFixtures(), loadGroups()]);
    placements = placementProfile.fixtures || [];
    renderFixtureSelect();
    selectedFixtureIds.clear();
    selectedGroupIds.clear();
    renderFixtureFilters();
    renderGroups();
    panel.hidden = false;
    treePanel.hidden = false;
    overviewPanel.hidden = false;
    application.classList.add("macro-editing");
    panel.classList.remove("collapsed");
    notifyLayoutChange();
    if (fixtures.length) await load(preferredReference(fixtures[0].fixture_id));
    await refreshSelectedDocuments();
  }

  async function refreshActiveMacro() {
    if (panel.hidden) return;
    const request = ++macroRefreshRequest;
    const previousReference = fixtureSelect.value || model?.fixture_id;
    const previousSelection = new Set(selectedFixtureIds);
    // Les groupes et la palette ne dépendent pas de la macro chargée. Ils sont
    // déjà disponibles depuis l'ouverture de l'éditeur : ne pas les relire ici
    // évite deux accès disque et une reconstruction inutile à chaque phase.
    const nextFixtures = await listFixtures();
    if (request !== macroRefreshRequest || panel.hidden) return;
    fixtures = nextFixtures;
    selectedDocuments.clear();
    selectedGroupIds.clear();
    selectedFixtureIds.clear();
    fixtures.forEach((fixture) => {
      if (previousSelection.has(fixture.fixture_id)) {
        selectedFixtureIds.add(fixture.fixture_id);
      }
    });
    renderFixtureSelect(previousReference);
    renderFixtureFilters();
    renderGroups();
    const reference = fixtures.some((fixture) =>
      fixture.fixture_id === sourceFixtureId(previousReference))
      ? sourceFixtureId(previousReference)
      : preferredReference(fixtures[0]?.fixture_id);
    if (!reference) {
      model = undefined;
      timeline.replaceChildren();
      selectionOverview.replaceChildren();
      renderInspector();
      return;
    }
    fixtureSelect.value = reference;
    // Charge une seule fois, et en parallèle, la référence et toutes les
    // fixtures qui alimentent les mini-timelines. load() réutilisera ce cache.
    const documentIds = [...new Set([
      sourceFixtureId(reference),
      ...selectedFixtureIds,
    ].filter(Boolean))];
    const documents = await Promise.all(documentIds.map(async (fixtureId) => [
      fixtureId,
      await loadDocument(fixtureId),
    ]));
    if (request !== macroRefreshRequest || panel.hidden) return;
    documents.forEach(([fixtureId, document]) => {
      selectedDocuments.set(fixtureId, document);
    });
    await load(reference);
  }

  async function load(referenceId) {
    const fixtureId = sourceFixtureId(referenceId);
    const resolvedReference = preferredReference(fixtureId);
    status.textContent = tr("Chargement…", "Loading…", "Cargando…");
    model = selectedDocuments.get(fixtureId) || await loadDocument(fixtureId);
    model.movements ||= [];
    model.rotations ||= [];
    model.gobos ||= [];
    selectedDocuments.set(fixtureId, model);
    history = [];
    future = [];
    selection = undefined;
    brightnessSelectionRange = undefined;
    intensityEffect = undefined;
    intensityEffects = [];
    appliedIntensityEffects = undefined;
    loadedIntensityWaveform = undefined;
    intensityClearPending = false;
    appliedIntensityClearAll = false;
    intensityInspectorOpen = false;
    intensityEditMode = false;
    timeline.classList.remove("intensity-editing");
    document.querySelectorAll("[data-editor-section]").forEach((section) => section.classList.remove("contextual"));
    saveButton.disabled = true;
    setDirty(false);
    undoButton.disabled = true;
    redoButton.disabled = true;
    status.textContent = `${displayLabel(resolvedReference)} · ${model.duration} beats`;
    fixtureSelect.value = resolvedReference;
    render();
    renderSelectionOverview();
    notifyIsolationChange();
  }

  function render() {
    timeline.replaceChildren();
    inspector.replaceChildren();
    if (!model) return;
    if (!selectedFixtureIds.size) {
      selection = undefined;
      brightnessSelectionRange = undefined;
      selectionOverview.replaceChildren();
      deleteButton.disabled = true;
      copyButton.disabled = true;
      pasteButton.disabled = !clipboard;
      const emptySelectionMessage = document.createElement("p");
      emptySelectionMessage.textContent = tr(
        "Sélectionnez au moins une fixture pour afficher ses timelines.",
        "Select at least one fixture to display its timelines.",
        "Seleccione al menos un dispositivo para mostrar sus líneas de tiempo.",
      );
      inspector.append(emptySelectionMessage);
      return;
    }
    const optionalAvailability = updateOptionalTrackVisibility();
    const duration = number(model.duration);
    const width = 1200;
    const labelWidth = 70;
    const plotWidth = width - labelWidth - 20;
    const openSections = [...document.querySelectorAll("[data-editor-section]")]
      .filter((section) => section.open && !section.hidden)
      .map((section) => section.dataset.editorSection);
    const tops = {};
    let nextTop = 30;
    openSections.forEach((kind) => {
      tops[kind] = nextTop;
      nextTop += trackHeight(kind) + 15;
    });
    const svgHeight = Math.max(80, nextTop);
    const svg = element("svg", { viewBox: `0 0 ${width} ${svgHeight}`, role: "img" });
    const definitions = element("defs", {});
    svg.append(definitions);
    const x = (beat) => labelWidth + number(beat) / duration * plotWidth;
    const beat = (pixel) => Math.max(0, Math.min(duration, (pixel - labelWidth) / plotWidth * duration));
    for (let value = 0; value <= Math.ceil(duration); value += 1) {
      svg.append(element("line", { x1: x(value), x2: x(value), y1: 20, y2: svgHeight - 5, class: "macro-grid" }));
      svg.append(text(x(value) + 3, 16, value));
    }
    [["brightness", kindLabel("brightness")], ["colour", kindLabel("colour")], ["strobe", kindLabel("strobe")], ["movement", kindLabel("movement")], ["rotate", kindLabel("rotate")], ["gobo", kindLabel("gobo")]]
      .filter(([kind]) => openSections.includes(kind))
      .forEach(([kind, label]) => {
      const top = tops[kind];
      const height = trackHeight(kind);
      svg.append(text(labelWidth - 8, top + height / 2 + 4, label, "track-label"));
      svg.append(element("rect", { x: labelWidth, y: top, width: plotWidth, height, class: `macro-track ${kind === "brightness" ? "brightness-track" : ""}` }));
    });
    const points = intensityClearPending ? [] : model.brightness;
    if (openSections.includes("brightness")) {
      const bottom = tops.brightness + 65;
      const path = points.map((point, index) => `${index ? "L" : "M"} ${x(point.x)} ${bottom - number(point.y ?? 0) * 60}`).join(" ");
      svg.append(element("path", { d: path, class: "brightness-curve" }));
      intensityEffects.forEach((effect) => {
        const preview = intensityWaveformSegmentPoints(duration, effect, 0);
        const previewPath = preview.map((point, index) =>
          `${index ? "L" : "M"} ${x(point.x)} ${bottom - number(point.y) * 60}`
        ).join(" ");
        svg.append(element("path", { d: previewPath, class: "brightness-effect-preview" }));
      });
      if (selection?.kind === "brightness" && brightnessSelectionRange) {
        svg.append(element("rect", {
          x: x(brightnessSelectionRange.start),
          y: tops.brightness,
          width: Math.max(0, x(brightnessSelectionRange.end) - x(brightnessSelectionRange.start)),
          height: 70,
          class: "macro-selection-marquee persisted",
        }));
      }
      points.forEach((point, index) => {
      const node = element("circle", { cx: x(point.x), cy: bottom - number(point.y ?? 0) * 60, r: 5, class: `${selected("brightness", index)} brightness-point` });
      draggable(node, (event) => {
        const p = localPoint(svg, event);
        point.x = String(snap(beat(p.x)));
        point.y = String(Math.max(0, Math.min(1, (bottom - p.y) / 60)).toFixed(3)).replace(/0+$/, "").replace(/\.$/, "");
        node.setAttribute("cx", x(point.x));
        node.setAttribute("cy", bottom - number(point.y ?? 0) * 60);
        svg.querySelector(".brightness-curve").setAttribute(
          "d",
          points.map((current, currentIndex) =>
            `${currentIndex ? "L" : "M"} ${x(current.x)} ${bottom - number(current.y ?? 0) * 60}`
          ).join(" "),
        );
      }, (event) => { setSelection("brightness", index, event.shiftKey || event.ctrlKey || event.metaKey); });
      attachContextMenu(node, "brightness", index, svg, beat);
      svg.append(node);
      });
      setupBrightnessMarquee(svg, points, x, beat, bottom, tops.brightness, plotWidth, labelWidth);
    }
    if (openSections.includes("colour")) drawBlocks(svg, model.colours, "colour", tops.colour + 3, trackHeight("colour") - 6, x, beat, (block, index) => colourBlockFill(definitions, `editor-colour-${index}`, block));
    if (openSections.includes("strobe")) drawBlocks(svg, model.strobes, "strobe", tops.strobe + 3, trackHeight("strobe") - 6, x, beat, () => "#e6edf7");
    if (openSections.includes("movement")) drawBlocks(svg, collectionFor(model, "movement"), "movement", tops.movement + 3, trackHeight("movement") - 6, x, beat, () => "#9167d8");
    if (openSections.includes("rotate")) drawBlocks(svg, collectionFor(model, "rotate"), "rotate", tops.rotate + 3, trackHeight("rotate") - 6, x, beat, () => "#43b7a9");
    if (openSections.includes("gobo")) drawBlocks(svg, collectionFor(model, "gobo"), "gobo", tops.gobo + 3, trackHeight("gobo") - 6, x, beat, () => "#d89b43");
    svg.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      const point = localPoint(svg, event);
      const kind = openSections.find((candidate) =>
        point.y >= tops[candidate]
        && point.y <= tops[candidate] + trackHeight(candidate));
      const canCopy = Boolean(kind && selection?.kind === kind);
      showContextMenu(event, canCopy, snap(beat(point.x)), kind);
    });
    svg.append(element("line", { id: "macro-editor-playhead", x1: x(playhead), x2: x(playhead), y1: 20, y2: svgHeight - 5, class: "macro-playhead" }));
    svg.addEventListener("dblclick", (event) => {
      playhead = snap(beat(localPoint(svg, event).x));
      seek(playhead); render();
    });
    timeline.append(svg);
    renderInspector();
    selectedDocuments.set(model.fixture_id, model);
    renderSelectionOverview(optionalAvailability);
  }

  function updateOptionalTrackVisibility() {
    const selectedFixtures = fixtures.filter((fixture) =>
      selectedFixtureIds.has(fixture.fixture_id));
    const availability = {
      movement: selectedFixtures.some((fixture) =>
        fixture.capabilities?.position === true),
      rotate: selectedFixtures.some((fixture) =>
        fixture.capabilities?.rotate === true),
      gobo: selectedFixtures.some((fixture) =>
        fixture.capabilities?.gobo === true),
    };
    if (selection?.kind in availability && !availability[selection.kind]) {
      selection = undefined;
      brightnessSelectionRange = undefined;
    }
    Object.entries(availability).forEach(([kind, available]) => {
      const section = document.querySelector(`[data-editor-section="${kind}"]`);
      if (section) section.hidden = !available;
      const addButton = document.querySelector(`#macro-editor-add-${kind}`);
      if (addButton) addButton.hidden = !available;
    });
    return availability;
  }

  function drawBlocks(svg, blocks, kind, y, height, x, beat, fill) {
    blocks.forEach((block, index) => {
      const node = element("rect", { x: x(block.xleft), y, width: Math.max(3, x(block.xright) - x(block.xleft)), height, rx: 5, fill: fill(block, index), class: selected(kind, index) });
      let origin;
      draggable(node, (event) => {
        if (!origin) origin = { pointer: localPoint(svg, event).x, left: number(block.xleft), right: number(block.xright) };
        const delta = beat(localPoint(svg, event).x) - beat(origin.pointer);
        const duration = origin.right - origin.left;
        const left = Math.max(0, Math.min(number(model.duration) - duration, snap(origin.left + delta)));
        block.xleft = String(left);
        block.xright = String(left + duration);
      }, (event) => { origin = undefined; setSelection(kind, index, event.shiftKey || event.ctrlKey || event.metaKey); });
      attachContextMenu(node, kind, index, svg, beat);
      svg.append(node);
      if (selected(kind, index).includes("selected")) {
        [["xleft", x(block.xleft)], ["xright", x(block.xright)]].forEach(([edge, position]) => {
          const handle = element("circle", { cx: position, cy: y + height / 2, r: 7, class: "macro-resize-handle" });
          draggable(handle, (event) => {
            const value = snap(beat(localPoint(svg, event).x));
            if (edge === "xleft" && value < number(block.xright)) block.xleft = String(value);
            if (edge === "xright" && value > number(block.xleft)) block.xright = String(value);
          }, () => { setSelection(kind, index); });
          svg.append(handle);
        });
      }
    });
  }

  function setupBrightnessMarquee(svg, points, x, beat, bottom, top, plotWidth, labelWidth) {
    svg.addEventListener("pointerdown", (event) => {
      if (event.target.classList.contains("brightness-point")) return;
      const start = localPoint(svg, event);
      if (start.x < labelWidth || start.x > labelWidth + plotWidth || start.y < top || start.y > top + 70) return;
      event.preventDefault();
      const additive = event.shiftKey || event.ctrlKey || event.metaKey;
      const rectangle = element("rect", {
        x: start.x, y: top, width: 0, height: 70,
        class: "macro-selection-marquee",
      });
      svg.append(rectangle);
      svg.setPointerCapture(event.pointerId);
      const move = (nextEvent) => {
        const current = localPoint(svg, nextEvent);
        const boundedX = Math.max(labelWidth, Math.min(labelWidth + plotWidth, current.x));
        rectangle.setAttribute("x", Math.min(start.x, boundedX));
        rectangle.setAttribute("width", Math.abs(boundedX - start.x));
      };
      const finish = (endEvent) => {
        const current = localPoint(svg, endEvent);
        const boundedX = Math.max(labelWidth, Math.min(labelWidth + plotWidth, current.x));
        if (Math.abs(boundedX - start.x) < 3) {
          selection = undefined;
          brightnessSelectionRange = undefined;
          intensityInspectorOpen = true;
          loadedIntensityWaveform = clone(model.brightness || []);
          if (intensityEditMode) initialiseIntensityEffect(0);
          rectangle.remove();
          svg.removeEventListener("pointermove", move);
          svg.releasePointerCapture(endEvent.pointerId);
          render();
          return;
        }
        const minX = Math.min(start.x, boundedX);
        const maxX = Math.max(start.x, boundedX);
        const minY = top;
        const maxY = top + 70;
        const indices = points.map((point, index) => ({
          index,
          px: x(point.x),
          py: bottom - number(point.y ?? 0) * 60,
        })).filter((point) =>
          point.px >= minX && point.px <= maxX
          && point.py >= minY && point.py <= maxY)
          .map((point) => point.index);
        const combined = additive && selection?.kind === "brightness"
          ? new Set(selection.indices || [selection.index])
          : new Set();
        indices.forEach((index) => combined.add(index));
        selection = combined.size
          ? { kind: "brightness", index: [...combined][0], indices: [...combined] }
          : undefined;
        brightnessSelectionRange = combined.size
          ? { start: beat(minX), end: beat(maxX) }
          : undefined;
        svg.removeEventListener("pointermove", move);
        svg.releasePointerCapture(endEvent.pointerId);
        render();
      };
      svg.addEventListener("pointermove", move);
      svg.addEventListener("pointerup", finish, { once: true });
      svg.addEventListener("pointercancel", finish, { once: true });
    });
  }

  function setSelection(kind, index, additive = false) {
    intensityInspectorOpen = false;
    intensityEffect = undefined;
    intensityEffects = [];
    brightnessSelectionRange = undefined;
    const indices = additive && selection?.kind === kind
      ? new Set(selection.indices || [selection.index])
      : new Set();
    if (additive && indices.has(index)) indices.delete(index);
    else indices.add(index);
    selection = indices.size
      ? { kind, index: [...indices][0], indices: [...indices] }
      : undefined;
    document.querySelectorAll("[data-editor-section]").forEach((section) => {
      const contextual = section.dataset.editorSection === selection?.kind;
      section.classList.toggle("contextual", contextual);
      if (contextual) section.open = true;
    });
  }
  function selected(kind, index) {
    const indices = selection?.indices || [selection?.index];
    return selection?.kind === kind && indices.includes(index)
      ? "macro-item selected"
      : "macro-item";
  }

  function attachContextMenu(node, kind, index, svg, beat) {
    node.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const targetBeat = snap(beat(localPoint(svg, event).x));
      const currentIndices = selection?.kind === kind
        ? selection.indices || [selection.index]
        : [];
      if (!currentIndices.includes(index)) {
        setSelection(kind, index);
        render();
      }
      showContextMenu(event, true, targetBeat, kind);
    });
  }

  function showContextMenu(event, canCopy, pasteBeat, kind) {
    contextPasteBeat = Math.max(0, Math.min(number(model?.duration), pasteBeat));
    contextCopyButton.disabled = !canCopy;
    contextDeleteButton.disabled = !canCopy;
    contextPasteButton.disabled = !clipboard;
    contextAddButtons.forEach((button) => {
      button.hidden = button.dataset.contextAdd !== kind;
    });
    contextMenu.hidden = false;
    const width = contextMenu.offsetWidth;
    const height = contextMenu.offsetHeight;
    contextMenu.style.left = `${Math.max(8, Math.min(event.clientX, window.innerWidth - width - 8))}px`;
    contextMenu.style.top = `${Math.max(8, Math.min(event.clientY, window.innerHeight - height - 8))}px`;
  }

  function hideContextMenu() {
    contextMenu.hidden = true;
  }

  function renderInspector() {
    inspector.classList.toggle("movement-fields", selection?.kind === "movement");
    inspector.classList.toggle("macro-intensity-effect-inspector", Boolean(intensityEffect));
    deleteButton.disabled = !selection;
    copyButton.disabled = !selection;
    pasteButton.disabled = !clipboard;
    if (intensityInspectorOpen && !intensityEditMode) {
      renderIntensityInspectorLanding();
      return;
    }
    if (intensityEffect) {
      renderIntensityEffectInspector();
      return;
    }
    if (!selection) {
      const selectionMessage = document.createElement("p");
      selectionMessage.textContent = tr(
        "Cliquez dans une piste ou sélectionnez un point/bloc.",
        "Click a track or select a point/block.",
        "Haga clic en una pista o seleccione un punto/bloque.",
      );
      inspector.append(selectionMessage);
      return;
    }
    if (selection.kind === "brightness" && selectedFixtureIds.size > 1) {
      inspector.append(brightnessPropagationSection());
    }
    if ((selection.indices?.length || 1) > 1) {
      const multipleSelectionMessage = document.createElement("p");
      multipleSelectionMessage.textContent = tr(
        `${selection.indices.length} éléments sélectionnés.`,
        `${selection.indices.length} selected items.`,
        `${selection.indices.length} elementos seleccionados.`,
      );
      inspector.append(multipleSelectionMessage);
      if (selection.kind !== "brightness" || selectedFixtureIds.size <= 1) {
        inspector.append(inspectorApplyActions());
      }
      return;
    }
    const collection = collectionFor(model, selection.kind);
    const item = collection[selection.index];
    if (!item) return;
    const fields = fieldsFor(selection.kind);
    const heading = document.createElement("strong");
    heading.textContent = `${kindLabel(selection.kind)} ${selection.index + 1}`;
    inspector.append(heading);
    if (selection.kind === "colour") inspector.append(colourPaletteEditor(item));
    if (selection.kind === "gobo") inspector.append(goboPaletteEditor(item));
    if (selection.kind === "strobe") inspector.append(strobeSliderEditor(item));
    if (selection.kind === "movement") {
      inspector.append(movementPreview(item));
      const presetLabel = document.createElement("label");
      presetLabel.textContent = tr("Preset", "Preset", "Preajuste");
      const preset = document.createElement("select");
      ["Circle", "Eight", "Line", "Line2", "Diamond", "Square", "SquareChoppy", "Leaf", "Lissajous"].forEach((name) => {
        const option = document.createElement("option"); option.value = name; option.textContent = name; preset.append(option);
      });
      preset.value = normalisedMovementPattern(item.pattern);
      preset.addEventListener("change", async () => {
        checkpoint();
        try {
          Object.assign(item, await createMovementPreset(preset.value, item));
          changed();
        } catch (error) {
          status.textContent = error.message;
        }
      });
      presetLabel.append(preset); inspector.append(presetLabel);
    }
    const advancedMovementFields = new Set(["frequency_x", "frequency_y", "phase_x", "phase_y"]);
    const advancedMovement = selection.kind === "movement"
      ? documentNode("details", "macro-movement-advanced")
      : undefined;
    const advancedMovementContent = selection.kind === "movement"
      ? documentNode("div", "macro-movement-advanced-content")
      : undefined;
    if (advancedMovement) {
      const summary = document.createElement("summary");
      summary.textContent = tr("Réglages avancés du motif", "Advanced pattern settings", "Ajustes avanzados del patrón");
      advancedMovement.append(summary, advancedMovementContent);
    }
    fields.forEach((field) => {
      const label = document.createElement("label");
      label.textContent = fieldLabel(field);
      const movementChoices = selection.kind === "movement" ? {
        pattern: ["Circle", "Eight", "Line", "Line2", "Diamond", "Square", "SquareChoppy", "Leaf", "Lissajous"],
        direction: ["Forward", "Backward"],
        type: ["Loop", "PingPong", "SingleShot"],
      }[field] : undefined;
      const input = document.createElement(movementChoices ? "select" : "input");
      if (movementChoices) movementChoices.forEach((value) => input.append(new Option(value, value)));
      const textual = selection.kind === "movement" && ["pattern", "direction", "type"].includes(field);
      if (!movementChoices) input.type = textual ? "text" : "number";
      input.step = field.includes("colour") || field === "type" ? "1" : "0.001";
      input.value = item[field] ?? "";
      input.addEventListener("change", () => {
        checkpoint();
        const integer = field.includes("colour") || (field === "type" && selection.kind === "brightness") || ["width", "height", "offset_x", "offset_y", "round_angle", "offset_angle", "period_time", "frequency_x", "frequency_y", "phase_x", "phase_y", "goboindex"].includes(field);
        item[field] = ["relative", "start_angle"].includes(field) && input.value === ""
          ? null
          : integer ? Number(input.value) : input.value;
        changed();
      });
      label.append(input);
      if (advancedMovementFields.has(field)) advancedMovementContent.append(label);
      else inspector.append(label);
    });
    if (advancedMovementContent?.childElementCount) inspector.append(advancedMovement);
    if (selection.kind !== "brightness") {
      const propagationSection = documentNode("div", "macro-propagation-section");
      propagationSection.append(propagationControls(selection.kind));
      propagationSection.append(inspectorApplyActions());
      inspector.append(propagationSection);
    } else if (selectedFixtureIds.size <= 1) {
      inspector.append(inspectorApplyActions());
    }
  }

  function inspectorApplyActions(includeCurrent = true) {
    const actions = documentNode("div", "macro-inspector-object-actions");
    if (includeCurrent) {
      const apply = documentNode("button", "primary");
      apply.type = "button";
      apply.textContent = tr("Apply", "Apply", "Aplicar");
      apply.disabled = !dirty;
      apply.addEventListener("click", applyCurrentChanges);
      actions.append(apply);
    }
    if (selectedFixtureIds.size > 1) actions.append(saveButton);
    return actions;
  }

  async function applyCurrentChanges() {
    if (!model || !dirty) return;
    try {
      const saved = await saveDocument(model.fixture_id, clone(model));
      model = saved;
      selectedDocuments.set(saved.fixture_id, saved);
      history = [];
      future = [];
      undoButton.disabled = true;
      redoButton.disabled = true;
      setDirty(false);
      saveButton.disabled = selectedFixtureIds.size < 2;
      status.textContent = tr(
        `Modifications appliquées à ${displayLabel(saved.fixture_id)}.`,
        `Changes applied to ${displayLabel(saved.fixture_id)}.`,
        `Cambios aplicados a ${displayLabel(saved.fixture_id)}.`,
      );
      window.dispatchEvent(new CustomEvent("macroeditorchange"));
      render();
    } catch (error) {
      markDirty();
      status.textContent = error.message;
    }
  }

  function renderIntensityEffectInspector() {
    const heading = documentNode("strong");
    heading.textContent = `${tr("Dimmer FX", "Dimmer FX", "FX de dimmer")} ${intensityEffects.length + 1}`;
    const hint = documentNode("small");
    hint.textContent = tr(
      "Génère une modulation d’intensité synchronisée aux beats.",
      "Generates beat-synchronised intensity modulation.",
      "Genera una modulación de intensidad sincronizada con los beats.",
    );
    const waveforms = documentNode("div", "macro-waveform-choices");
    [
      ["square", tr("Créneau", "Square", "Cuadrada")],
      ["sine", tr("Sinusoïde", "Sine", "Senoidal")],
      ["ramp-down", tr("Ramp Down", "Ramp Down", "Rampa descendente")],
      ["ramp-up", tr("Ramp Up", "Ramp Up", "Rampa ascendente")],
    ].forEach(([value, label]) => {
      const button = documentNode("button", "macro-waveform-choice");
      button.type = "button";
      button.classList.toggle("active", intensityEffect.waveform === value);
      button.append(waveformIcon(value), document.createTextNode(label));
      if (value === "ramp-down") button.title = tr("Attaque instantanée · extinction progressive", "Snap attack · slow decay");
      if (value === "ramp-up") button.title = tr("Montée progressive · extinction instantanée", "Slow attack · snap release");
      button.addEventListener("click", () => updateIntensityEffect("waveform", value));
      waveforms.append(button);
    });
    inspector.append(heading, hint, intensityEditButton(true));
    if (selectedFixtureIds.size > 1) inspector.append(brightnessPropagationSection(false));
    inspector.append(waveforms);
    inspector.append(
      intensityNumberField("startBeat", tr("Beat de départ", "Start beat", "Beat inicial"), 0, number(model.duration), 0.25),
      intensityNumberField("cycleBeats", tr("Durée du cycle (beats)", "Cycle length (beats)", "Duración del ciclo (beats)"), 0.25, number(model.duration), 0.25),
      intensityNumberField("repeats", tr("Répétitions", "Repeats", "Repeticiones"), 1, 64, 1),
      intensityPercentField("minimum", tr("Intensité minimale", "Minimum intensity", "Intensidad mínima")),
      intensityPercentField("maximum", tr("Intensité maximale", "Maximum intensity", "Intensidad máxima")),
    );
    const loopLabel = documentNode("label", "macro-intensity-checkbox");
    const loop = document.createElement("input");
    loop.type = "checkbox";
    loop.checked = intensityEffect.loop;
    loop.addEventListener("change", () => updateIntensityEffect("loop", loop.checked));
    loopLabel.append(document.createTextNode(tr("Boucle jusqu’à la fin", "Loop to end", "Bucle hasta el final")), loop);
    inspector.append(loopLabel);
    const actions = documentNode("div", "macro-intensity-effect-actions");
    const clear = documentNode("button", "danger-button");
    clear.type = "button";
    clear.textContent = tr("Tout effacer", "Clear all", "Borrar todo");
    clear.addEventListener("click", clearAllIntensityPoints);
    const add = documentNode("button");
    add.type = "button";
    add.textContent = tr("Add", "Add", "Añadir");
    add.addEventListener("click", addIntensityEffect);
    const apply = documentNode("button", "primary");
    apply.type = "button";
    apply.textContent = tr("Apply", "Apply", "Aplicar");
    apply.addEventListener("click", applyIntensityEffects);
    actions.append(clear, add, apply);
    inspector.append(actions);
  }

  function renderIntensityInspectorLanding() {
    const heading = documentNode("strong");
    heading.textContent = tr("Intensité / Dimmer", "Intensity / Dimmer", "Intensidad / Dimmer");
    const hint = documentNode("small");
    hint.textContent = tr(
      "Ouvrez le mode édition pour créer des effets d’intensité.",
      "Open edit mode to create intensity effects.",
      "Abra el modo edición para crear efectos de intensidad.",
    );
    inspector.append(heading, hint, intensityEditButton(false));
    if (selectedFixtureIds.size > 1) inspector.append(brightnessPropagationSection(false));
  }

  function intensityEditButton(active) {
    const button = documentNode("button", `macro-intensity-mode${active ? " active" : ""}`);
    button.type = "button";
    button.setAttribute("aria-pressed", String(active));
    button.textContent = active
      ? tr("Quitter l’édition d’intensité", "Exit intensity edit", "Salir de edición de intensidad")
      : tr("Éditer l’intensité", "Edit intensity", "Editar intensidad");
    button.addEventListener("click", () => setIntensityEditMode(!active));
    return button;
  }

  function setIntensityEditMode(enabled) {
    intensityEditMode = enabled;
    timeline.classList.toggle("intensity-editing", enabled);
    if (enabled) {
      initialiseIntensityEffect(0);
      loadedIntensityWaveform ||= clone(model.brightness || []);
    }
    else {
      intensityEffect = undefined;
      intensityEffects = [];
    }
    render();
  }

  function initialiseIntensityEffect(startBeat) {
    intensityEffect = {
      waveform: "sine",
      startBeat,
      cycleBeats: 4,
      repeats: 1,
      loop: false,
      minimum: 0,
      maximum: 1,
    };
    intensityEffects = [];
  }

  function intensityNumberField(field, labelText, min, max, step) {
    const label = document.createElement("label");
    label.textContent = labelText;
    const input = document.createElement("input");
    input.type = "number";
    input.min = String(min);
    input.max = String(max);
    input.step = String(step);
    input.value = String(intensityEffect[field]);
    input.addEventListener(field === "phaseBeats" ? "input" : "change", () => {
      const value = Math.max(min, Math.min(max, number(input.value)));
      updateIntensityEffect(field, field === "repeats" ? Math.round(value) : value);
    });
    label.append(input);
    return label;
  }

  function intensityPercentField(field, labelText) {
    const label = document.createElement("label");
    label.textContent = labelText;
    const value = intensityEffect[field] ?? (field === "minimum" ? 0 : 1);
    const input = document.createElement("input");
    input.type = "number";
    input.min = "0";
    input.max = "100";
    input.step = "1";
    input.value = String(Math.round(value * 100));
    input.addEventListener("change", () => {
      const percentage = Math.max(0, Math.min(100, number(input.value))) / 100;
      const minimum = field === "minimum"
        ? Math.min(percentage, intensityEffect.maximum ?? 1)
        : intensityEffect.minimum ?? 0;
      const maximum = field === "maximum"
        ? Math.max(percentage, intensityEffect.minimum ?? 0)
        : intensityEffect.maximum ?? 1;
      intensityEffect.minimum = minimum;
      intensityEffect.maximum = maximum;
      render();
    });
    const suffix = documentNode("span", "macro-intensity-percent-suffix");
    suffix.textContent = "%";
    label.append(input, suffix);
    return label;
  }

  function updateIntensityEffect(field, value) {
    intensityEffect[field] = value;
    if (
      ["phaseBeats", "shiftDirection"].includes(field)
      && (loadedIntensityWaveform !== undefined
        || appliedIntensityEffects !== undefined
        || appliedIntensityClearAll)
    ) {
      markDirty();
      status.textContent = tr(
        "Propagation modifiée · Apply all pour redistribuer sans changer la timeline.",
        "Chase changed · Apply all to redistribute without changing the timeline.",
        "Propagación modificada · Apply all para redistribuir sin cambiar la timeline.",
      );
    }
    if (field === "waveform") render();
  }

  function propagationControls(kind, state = familyPropagation.get(kind)) {
    const propagation = kind === "brightness"
      ? brightnessPropagation
      : (state || { phaseBeats: 0, shiftDirection: "right" });
    if (!state) familyPropagation.set(kind, propagation);
    const container = documentNode("div", "macro-propagation-controls");
    const directionLabel = document.createElement("label");
    directionLabel.textContent = kind === "movement"
      ? tr("Sens du déphasage", "Phase direction", "Dirección de fase")
      : tr("Glissement timeline", "Timeline shift", "Desplazamiento timeline");
    const direction = document.createElement("select");
    const directionChoices = [
      ["right", tr("Vers la droite", "To the right", "Hacia la derecha")],
      ["left", tr("Vers la gauche", "To the left", "Hacia la izquierda")],
    ];
    if (kind === "brightness") directionChoices.push(
      ["center-out", tr("Centre → extérieur", "Center → out", "Centro → exterior")],
      ["outside-in", tr("Extérieur → centre", "Out → center", "Exterior → centro")],
    );
    directionChoices.forEach(([value, label]) => direction.append(new Option(label, value)));
    direction.value = propagation.shiftDirection || "right";
    direction.addEventListener("change", () => {
      propagation.shiftDirection = direction.value;
      markDirty();
    });
    directionLabel.append(direction);
    container.append(directionLabel);
    const offsetLabel = document.createElement("label");
    offsetLabel.textContent = kind === "movement"
      ? tr("Déphasage par fixture (°)", "Fixture phase offset (°)", "Desfase por fixture (°)")
      : tr("Retard par fixture (beats)", "Fixture delay (beats)", "Retardo por fixture (beats)");
    const offset = document.createElement("input");
    offset.type = "number";
    offset.min = "0";
    offset.max = kind === "movement" ? "360" : String(number(model.duration));
    offset.step = kind === "movement" ? "1" : "0.25";
    offset.value = String(propagation.phaseBeats || 0);
    offset.addEventListener("input", () => {
      const maximum = kind === "movement" ? 360 : number(model.duration);
      const value = Math.max(0, Math.min(maximum, number(offset.value) || 0));
      propagation.phaseBeats = value;
      markDirty();
    });
    offsetLabel.append(offset);
    container.append(offsetLabel);
    return container;
  }

  function brightnessPropagationSection(includeCurrent = true) {
    const section = documentNode("div", "macro-propagation-section macro-propagation-section-primary");
    section.append(propagationControls("brightness", brightnessPropagation));
    section.append(inspectorApplyActions(includeCurrent));
    return section;
  }

  function addIntensityEffect() {
    if (!intensityEffect) return;
    const nextRange = intensityEffectRange(number(model.duration), intensityEffect);
    intensityEffects = intensityEffects.filter((effect) => {
      const range = intensityEffectRange(number(model.duration), effect);
      return Math.abs(range.start - nextRange.start) > 1e-6
        || Math.abs(range.end - nextRange.end) > 1e-6;
    });
    intensityEffects.push(clone(intensityEffect));
    const next = clone(intensityEffect);
    next.startBeat = Math.min(
      number(model.duration),
      number(intensityEffect.startBeat)
        + number(intensityEffect.cycleBeats)
          * (intensityEffect.loop ? 1 : Math.max(1, number(intensityEffect.repeats))),
    );
    intensityEffect = next;
    render();
  }

  async function applyIntensityEffects() {
    if (!intensityEffects.length && !intensityClearPending) {
      status.textContent = tr(
        "Utilisez Add pour mémoriser le waveform dans la timeline.",
        "Use Add to store the waveform in the timeline.",
        "Use Add para guardar la waveform en la timeline.",
      );
      return;
    }
    checkpoint();
    appliedIntensityEffects = clone(intensityEffects);
    appliedIntensityClearAll = intensityClearPending;
    const sourcePoints = intensityClearPending
      ? [{ x: "0", y: "0", type: 1 }, { x: model.duration, y: "0", type: 3 }]
      : model.brightness;
    model.brightness = mergeIntensityWaveformSegments(
      sourcePoints,
      number(model.duration),
      appliedIntensityEffects,
      0,
    );
    model.brightness_xleft = "0";
    model.brightness_xright = model.duration;
    loadedIntensityWaveform = clone(model.brightness);
    intensityEffects = [];
    intensityClearPending = false;
    markDirty();
    render();
    try {
      const saved = await saveDocument(model.fixture_id, clone(model));
      model = saved;
      selectedDocuments.set(saved.fixture_id, saved);
      loadedIntensityWaveform = clone(saved.brightness || []);
      history = [];
      future = [];
      undoButton.disabled = true;
      redoButton.disabled = true;
      setDirty(false);
      // Apply all reste utilisable pour propager la courbe sauvegardée avec
      // le sens et le déphasage sélectionnés.
      saveButton.disabled = selectedFixtureIds.size < 2;
      status.textContent = tr(
        "Intensité appliquée et sauvegardée.",
        "Intensity applied and saved.",
        "Intensidad aplicada y guardada.",
      );
      window.dispatchEvent(new CustomEvent("macroeditorchange"));
      render();
    } catch (error) {
      markDirty();
      status.textContent = error.message;
    }
  }

  function clearAllIntensityPoints() {
    intensityClearPending = true;
    intensityEffects = [];
    appliedIntensityEffects = undefined;
    loadedIntensityWaveform = undefined;
    render();
  }

  function restore(from, to) {
    if (!from.length) return;
    to.push(clone(model));
    model = from.pop();
    selection = undefined;
    brightnessSelectionRange = undefined;
    document.querySelectorAll("[data-editor-section]").forEach((section) => section.classList.remove("contextual"));
    changed();
  }

  function copySelection() {
    if (!model || !selection) return;
    const collection = collectionFor(model, selection.kind);
    const indices = selection.indices || [selection.index];
    const items = indices
      .filter((index) => collection[index])
      .map((index) => clone(collection[index]));
    if (!items.length) return;
    clipboard = { kind: selection.kind, items };
    pasteButton.disabled = false;
    status.textContent = tr(
      `${items.length} élément(s) copié(s).`,
      `${items.length} item(s) copied.`,
      `${items.length} elemento(s) copiado(s).`,
    );
  }

  function pasteClipboard(targetBeat = playhead) {
    if (!model || !clipboard?.items.length) return;
    checkpoint();
    const collection = collectionFor(model, clipboard.kind);
    const startField = clipboard.kind === "brightness" ? "x" : "xleft";
    const endField = clipboard.kind === "brightness" ? "x" : "xright";
    const sourceStart = Math.min(...clipboard.items.map((item) => number(item[startField])));
    const sourceEnd = Math.max(...clipboard.items.map((item) => number(item[endField])));
    const span = sourceEnd - sourceStart;
    const macroDuration = number(model.duration);
    const latestStart = Math.max(0, macroDuration - span);
    const targetStart = Math.max(0, Math.min(latestStart, snap(targetBeat)));
    const offset = targetStart - sourceStart;
    const inserted = clipboard.items.map((source) => {
      const item = clone(source);
      if (clipboard.kind === "brightness") {
        item.x = String(Math.max(0, Math.min(
          macroDuration,
          snap(number(item.x) + offset),
        )));
      } else {
        item.xleft = String(Math.max(0, Math.min(
          macroDuration,
          snap(number(item.xleft) + offset),
        )));
        item.xright = String(Math.max(0, Math.min(
          macroDuration,
          snap(number(item.xright) + offset),
        )));
      }
      collection.push(item);
      return item;
    });
    collection.sort((left, right) =>
      number(left[startField]) - number(right[startField]));
    const indices = inserted.map((item) => collection.indexOf(item));
    selection = {
      kind: clipboard.kind,
      index: indices[0],
      indices,
    };
    brightnessSelectionRange = undefined;
    status.textContent = tr(
      `${inserted.length} élément(s) collé(s) à ${targetStart} beat.`,
      `${inserted.length} item(s) pasted at beat ${targetStart}.`,
      `${inserted.length} elemento(s) pegado(s) en el beat ${targetStart}.`,
    );
    changed();
  }

  document.querySelector("#macro-editor-open").addEventListener("click", () => open().catch((error) => { status.textContent = error.message; }));
  window.addEventListener("fixturegroupschange", () => refreshActiveMacro().catch((error) => { status.textContent = error.message; }));
  document.querySelector("#macro-editor-close").addEventListener("click", () => {
    if (!confirmDiscardChanges()) return;
    hideContextMenu();
    panel.hidden = true;
    treePanel.hidden = true;
    overviewPanel.hidden = true;
    application.classList.remove("macro-editing");
    onIsolationChange({ enabled: false, fixtureIds: [], editorOpen: false });
    notifyLayoutChange();
  });
  isolateInput.addEventListener("change", () => {
    isolateState.value = isolateInput.checked ? "ON" : "OFF";
    notifyIsolationChange();
  });
  document.querySelectorAll("[data-editor-section]").forEach((section) => {
    section.addEventListener("toggle", () => { if (model) render(); });
  });
  document.querySelectorAll("[data-macro-editor-section]").forEach((section) => {
    const toggle = section.querySelector(".macro-editor-dock-section-toggle");
    toggle.addEventListener("click", () => {
      const collapsed = section.classList.toggle("collapsed");
      toggle.setAttribute("aria-expanded", String(!collapsed));
      notifyLayoutChange();
    });
  });
  fixtureSelect.addEventListener("change", () => {
    const nextReference = fixtureSelect.value;
    if (!confirmDiscardChanges()) {
      fixtureSelect.value = preferredReference(model?.fixture_id);
      return;
    }
    selectedDocuments.delete(model?.fixture_id);
    load(nextReference).catch((error) => { status.textContent = error.message; });
  });
  undoButton.addEventListener("click", () => restore(history, future));
  redoButton.addEventListener("click", () => restore(future, history));
  saveButton.addEventListener("click", async () => {
    try {
      const selectedTargets = selectedFixtureIds.size ? [...selectedFixtureIds] : [model.fixture_id];
      const referenceId = sourceFixtureId(fixtureSelect.value) || model.fixture_id;
      const referenceIntensityWaveform = loadedIntensityWaveform !== undefined
        ? loadedIntensityWaveform
        : selection?.kind === "brightness"
          ? clone(model.brightness || [])
          : undefined;
      const intensityPropagationActive = referenceIntensityWaveform !== undefined
        || appliedIntensityEffects !== undefined
        || appliedIntensityClearAll;
      const targets = intensityPropagationActive
        && ["center-out", "outside-in"].includes(brightnessPropagation.shiftDirection)
        ? orderIntensityTargets(selectedTargets, brightnessPropagation.shiftDirection)
        : [...selectedTargets];
      const displayedModel = clone(model);
      const results = [];
      for (const [fixtureIndex, fixtureId] of targets.entries()) {
        const currentTarget = fixtureId === model.fixture_id
          ? model
          : (selectedDocuments.get(fixtureId) || await loadDocument(fixtureId));
        const document = clone(currentTarget);
        document.fixture_id = fixtureId;
        if (referenceIntensityWaveform !== undefined) {
          const phaseBeats = Number(brightnessPropagation.phaseBeats) || 0;
          const shiftSign = brightnessPropagation.shiftDirection === "left" ? -1 : 1;
          document.brightness = phaseShiftIntensityWaveform(
            referenceIntensityWaveform,
            number(document.duration),
            fixtureIndex * phaseBeats * shiftSign,
          );
          document.brightness_xleft = "0";
          document.brightness_xright = document.duration;
        } else if (appliedIntensityEffects !== undefined || appliedIntensityClearAll) {
          const phaseBeats = Number(brightnessPropagation.phaseBeats) || 0;
          const shiftDirection = brightnessPropagation.shiftDirection || "right";
          const effects = (appliedIntensityEffects || []).map((effect) => ({
            ...effect,
            phaseBeats,
            shiftDirection,
          }));
          const sourcePoints = appliedIntensityClearAll
            ? [{ x: "0", y: "0", type: 1 }, { x: document.duration, y: "0", type: 3 }]
            : document.brightness;
          document.brightness = mergeIntensityWaveformSegments(
            sourcePoints,
            number(document.duration),
            effects,
            fixtureIndex,
          );
          document.brightness_xleft = "0";
          document.brightness_xright = document.duration;
        } else if (selection?.kind) {
          replaceContextCollection(document, model, selection.kind);
          const propagation = familyPropagation.get(selection.kind);
          const shift = fixtureIndex * Number(propagation?.phaseBeats || 0)
            * (propagation?.shiftDirection === "left" ? -1 : 1);
          if (shift && selection.kind === "movement") {
            phaseShiftMovements(document, shift);
          } else if (shift) {
            shiftContextCollection(document, selection.kind, shift);
          }
        }
        results.push(await saveDocument(fixtureId, document));
      }
      const appliedPhasedIntensity = loadedIntensityWaveform !== undefined
        || appliedIntensityEffects !== undefined
        || appliedIntensityClearAll;
      model = appliedPhasedIntensity
        ? displayedModel
        : (results[targets.indexOf(referenceId)] || results[0]);
      results.forEach((document) => selectedDocuments.set(document.fixture_id, document));
      if (appliedPhasedIntensity) selectedDocuments.set(model.fixture_id, model);
      history = []; future = []; saveButton.disabled = true; undoButton.disabled = true; redoButton.disabled = true; setDirty(false);
      status.textContent = tr(
        `Modifications appliquées à ${targets.length} appareil(s).`,
        `Changes applied to ${targets.length} fixture(s).`,
        `Cambios aplicados a ${targets.length} dispositivo(s).`,
      );
      window.dispatchEvent(new CustomEvent("macroeditorchange")); render();
    } catch (error) { status.textContent = error.message; }
  });

  function orderIntensityTargets(targets, direction) {
    if (direction === "selection") return [...targets];
    const positionsByFixture = new Map();
    placements.forEach((placement) => {
      const fixtureId = sourceFixtureId(placement.fixture_id);
      const x = Number(placement.position?.x);
      if (!fixtureId || !Number.isFinite(x)) return;
      const values = positionsByFixture.get(fixtureId) || [];
      values.push(x);
      positionsByFixture.set(fixtureId, values);
    });
    const positioned = targets.map((fixtureId, selectionIndex) => {
      const values = positionsByFixture.get(fixtureId) || [];
      const x = values.length
        ? values.reduce((total, value) => total + value, 0) / values.length
        : 0;
      return { fixtureId, selectionIndex, x };
    });
    const xs = positioned.map(({ x }) => x);
    const selectionCenter = xs.length
      ? (Math.min(...xs) + Math.max(...xs)) / 2
      : 0;
    positioned.sort((left, right) => {
      let comparison = 0;
      if (direction === "right-left") comparison = right.x - left.x;
      else if (direction === "center-out") {
        comparison = Math.abs(left.x - selectionCenter) - Math.abs(right.x - selectionCenter);
      } else if (direction === "outside-in") {
        comparison = Math.abs(right.x - selectionCenter) - Math.abs(left.x - selectionCenter);
      }
      else comparison = left.x - right.x;
      return comparison || left.x - right.x || left.selectionIndex - right.selectionIndex;
    });
    return positioned.map(({ fixtureId }) => fixtureId);
  }

  function replaceContextCollection(target, source, kind) {
    const property = {
      colour: "colours",
      strobe: "strobes",
      movement: "movements",
      rotate: "rotations",
      gobo: "gobos",
    }[kind];
    if (property) target[property] = clone(source[property] || []);
  }

  function shiftContextCollection(document, kind, offsetBeats) {
    const duration = number(document.duration);
    const blocks = collectionFor(document, kind);
    const shifted = blocks.flatMap((block) => shiftIntervalBlock(block, duration, offsetBeats));
    const property = { colour: "colours", strobe: "strobes", movement: "movements", rotate: "rotations", gobo: "gobos" }[kind];
    if (property) document[property] = shifted;
  }

  function phaseShiftMovements(document, offsetDegrees) {
    document.movements = (document.movements || []).map((block) => ({
      ...block,
      offset_angle: normaliseDegrees(number(block.offset_angle) + Number(offsetDegrees)),
    }));
  }
  function addBrightnessPoint(at = number(model.duration) / 2) {
    if (!model) return;
    checkpoint();
    const point = {
      x: String(Math.max(0, Math.min(number(model.duration), snap(at)))),
      y: "0.5",
      type: 2,
    };
    model.brightness.push(point);
    model.brightness.sort((a, b) => number(a.x) - number(b.x));
    setSelection("brightness", model.brightness.indexOf(point));
    changed();
  }
  document.querySelector("#macro-editor-add-point").addEventListener("click", () => addBrightnessPoint());
  document.querySelector("#macro-editor-add-colour").addEventListener("click", () => addBlock("colour"));
  document.querySelector("#macro-editor-add-strobe").addEventListener("click", () => addBlock("strobe"));
  document.querySelector("#macro-editor-add-movement").addEventListener("click", () => addBlock("movement"));
  document.querySelector("#macro-editor-add-rotate").addEventListener("click", () => addBlock("rotate"));
  document.querySelector("#macro-editor-add-gobo").addEventListener("click", () => addBlock("gobo"));
  copyButton.addEventListener("click", copySelection);
  pasteButton.addEventListener("click", pasteClipboard);
  contextCopyButton.addEventListener("click", () => {
    copySelection();
    hideContextMenu();
  });
  contextPasteButton.addEventListener("click", () => {
    pasteClipboard(contextPasteBeat);
    hideContextMenu();
  });
  contextDeleteButton.addEventListener("click", () => {
    if (deleteSelection()) hideContextMenu();
  });
  contextAddButtons.forEach((button) => button.addEventListener("click", () => {
    if (button.dataset.contextAdd === "brightness") addBrightnessPoint(contextPasteBeat);
    else addBlock(button.dataset.contextAdd, contextPasteBeat);
    hideContextMenu();
  }));
  document.addEventListener("pointerdown", (event) => {
    if (!contextMenu.hidden && !contextMenu.contains(event.target)) hideContextMenu();
  });
  document.addEventListener("contextmenu", (event) => event.preventDefault());
  window.addEventListener("blur", hideContextMenu);
  window.addEventListener("resize", hideContextMenu);
  function deleteSelection() {
    if (!selection) return false;
    const collection = collectionFor(model, selection.kind);
    const indices = selection.indices || [selection.index];
    if (selection.kind === "brightness" && collection.length - indices.length < 2) {
      status.textContent = tr(
        "La courbe doit conserver au moins deux points.",
        "The curve must keep at least two points.",
        "La curva debe conservar al menos dos puntos.",
      );
      return false;
    }
    checkpoint();
    [...indices].sort((left, right) => right - left).forEach((index) => collection.splice(index, 1));
    selection = undefined;
    brightnessSelectionRange = undefined;
    document.querySelectorAll("[data-editor-section]").forEach((section) => section.classList.remove("contextual"));
    changed();
    return true;
  }
  deleteButton.addEventListener("click", deleteSelection);
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideContextMenu();
    if (panel.hidden || !(event.ctrlKey || event.metaKey)) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName)) return;
    if (event.key.toLowerCase() === "z") {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.shiftKey) restore(future, history);
      else restore(history, future);
    } else if (event.key.toLowerCase() === "c") {
      event.preventDefault();
      copySelection();
    } else if (event.key.toLowerCase() === "v") {
      event.preventDefault();
      pasteClipboard();
    }
  });
  window.addEventListener("playbackframe", (event) => {
    playhead = Number(event.detail?.time_beats || 0);
    const line = document.querySelector("#macro-editor-playhead");
    if (line && model) {
      const position = 110 + playhead / number(model.duration) * 1070;
      line.setAttribute("x1", position); line.setAttribute("x2", position);
    }
    document.querySelectorAll(".macro-overview-playhead").forEach((miniPlayhead) => {
      const duration = Math.max(number(miniPlayhead.dataset.duration), 0.001);
      const position = Math.max(0, Math.min(240, playhead / duration * 240));
      miniPlayhead.setAttribute("x1", position);
      miniPlayhead.setAttribute("x2", position);
    });
  });
  window.addEventListener("macroscenechange", (event) => {
    if (event.detail?.source === "macro-editor") return;
    if (!confirmDiscardChanges()) return;
    refreshActiveMacro().catch((error) => { status.textContent = error.message; });
  });

  function confirmDiscardChanges() {
    if (!dirty) return true;
    const confirmed = window.confirm(tr(
      "Des modifications ne sont pas appliquées. Voulez-vous les abandonner ?",
      "Some changes have not been applied. Do you want to discard them?",
      "Hay cambios sin aplicar. ¿Desea descartarlos?",
    ));
    if (confirmed) setDirty(false);
    return confirmed;
  }
  window.addEventListener("macrofixturepick", (event) => {
    const fixtureId = event.detail?.fixtureId;
    if (panel.hidden || !fixtures.some((fixture) => fixture.fixture_id === fixtureId)) return;
    if (selectedFixtureIds.has(fixtureId)) selectedFixtureIds.delete(fixtureId);
    else selectedFixtureIds.add(fixtureId);
    selectedGroupIds.clear();
    renderFixtureFilters();
    renderGroups();
    updateSelectionStatus();
    load(event.detail?.instanceId || preferredReference(fixtureId))
      .then(refreshSelectedDocuments)
      .catch((error) => { status.textContent = error.message; });
  });
  window.addEventListener("languagechange", () => {
    if (panel.hidden) return;
    translateControls();
    renderFixtureFilters();
    renderGroups();
    updateSelectionStatus();
    setDirty(dirty);
    render();
  });
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    event.preventDefault();
  });

  function addBlock(kind, startAt = 0) {
    if (!model) return;
    checkpoint();
    const macroDuration = number(model.duration);
    const start = Math.max(0, Math.min(Math.max(0, macroDuration - 1), snap(startAt)));
    const end = Math.min(start + 1, macroDuration);
    const defaults = {
      colour: { xleft: String(start), xright: String(end), colourleft: -1, colourright: -1 },
      strobe: { xleft: String(start), xright: String(end), strobeleft: "1", stroberight: "1" },
      movement: { xleft: String(start), xright: String(end), pattern: "Circle", width: 50, height: 50, offset_x: 127, offset_y: 127, round_angle: 0, offset_angle: 0, period_time: 2000, frequency_x: 2, frequency_y: 3, phase_x: 90, phase_y: 0, type: "Loop", direction: "Forward", relative: null, start_angle: null },
      rotate: { xleft: String(start), xright: String(end), rotateleft: "0.5", rotateright: "0.5" },
      gobo: { xleft: String(start), xright: String(end), goboindex: 10 },
    };
    const block = defaults[kind];
    const collection = collectionFor(model, kind);
    collection.push(block); setSelection(kind, collection.length - 1); changed();
  }

  function colourPaletteEditor(block) {
    const editor = documentNode("div", "macro-colour-palette");
    let activeField = "colourleft";
    const previews = documentNode("div", "macro-colour-previews");
    [[tr("Couleur gauche", "Left color", "Color izquierdo"), "colourleft"], [tr("Couleur droite", "Right color", "Color derecho"), "colourright"]].forEach(([label, field]) => {
      const preview = documentNode("div", "macro-colour-preview");
      const swatch = documentNode("span", "macro-colour-preview-swatch");
      swatch.style.backgroundColor = colourCss(block[field]);
      const caption = documentNode("span"); caption.textContent = label;
      preview.append(swatch, caption); previews.append(preview);
    });
    const separator = documentNode("hr", "macro-colour-separator");
    const choices = documentNode("div", "macro-colour-choices");
    const bankTitle = documentNode("strong", "macro-colour-palette-title");
    bankTitle.textContent = tr(
      "Couleurs du groupe",
      "Group colors",
      "Colores del grupo",
    );
    const bankPalette = documentNode("div", "macro-colour-swatches");
    const gradientTitle = documentNode("strong", "macro-colour-palette-title");
    gradientTitle.textContent = tr("Gradient", "Gradient", "Gradiente");
    const palette = documentNode("div", "macro-colour-swatches");
    const wheelSeparator = documentNode("hr", "macro-colour-separator");
    const wheelTitle = documentNode("strong", "macro-colour-palette-title");
    wheelTitle.textContent = tr("Roue de couleurs", "Color wheel", "Rueda de colores");
    const wheelPalette = documentNode("div", "macro-colour-wheel-swatches");
    const choiceButtons = [];
    const refreshChoice = () => {
      choiceButtons.forEach((button) => button.classList.toggle("active", button.dataset.field === activeField));
      editor.querySelectorAll(".macro-colour-swatch").forEach((button) => button.classList.toggle(
        "selected", button.dataset.hex === colourCss(block[activeField]).toUpperCase(),
      ));
    };
    [[tr("Changer couleur gauche", "Change left color", "Cambiar color izquierdo"), "colourleft"], [tr("Changer couleur droite", "Change right color", "Cambiar color derecho"), "colourright"]].forEach(([label, field]) => {
      const button = documentNode("button", "macro-colour-choice");
      button.type = "button"; button.textContent = label; button.dataset.field = field;
      button.addEventListener("click", () => { activeField = field; refreshChoice(); });
      choiceButtons.push(button); choices.append(button);
    });
    macroColourPalette.forEach((hex) => {
      const button = documentNode("button", "macro-colour-swatch");
      button.type = "button";
      button.title = hex;
      button.dataset.hex = hex.toUpperCase();
      button.style.backgroundColor = hex;
      button.addEventListener("click", () => {
        checkpoint();
        block[activeField] = hexToSignedColour(hex);
        changed();
      });
      bankPalette.append(button);
    });
    if (!macroColourPalette.length) {
      const empty = documentNode("span", "macro-colour-wheel-empty");
      empty.textContent = tr(
        "Aucune couleur utilisée dans le groupe.",
        "No color is used in the group.",
        "No se utiliza ningún color en el grupo.",
      );
      bankPalette.append(empty);
    }
    colourPalette.forEach((hex) => {
      const button = documentNode("button", "macro-colour-swatch");
      button.type = "button"; button.title = hex; button.dataset.hex = hex.toUpperCase();
      button.style.backgroundColor = hex;
      button.addEventListener("click", () => {
        checkpoint(); block[activeField] = hexToSignedColour(hex); changed();
      });
      palette.append(button);
    });
    const selectedIds = selectedFixtureIds.size
      ? selectedFixtureIds
      : new Set([model.fixture_id]);
    const wheelColours = fixtures
      .filter((fixture) => selectedIds.has(fixture.fixture_id))
      .flatMap((fixture) => fixture.colour_wheel || [])
      .filter((colour, index, colours) =>
        colours.findIndex((candidate) => candidate.hex === colour.hex) === index);
    wheelColours.forEach((colour) => {
      const button = documentNode("button", "macro-colour-swatch macro-colour-wheel-swatch");
      button.type = "button";
      button.title = colour.name || colour.hex;
      button.dataset.hex = colour.hex.toUpperCase();
      button.style.backgroundColor = colour.hex;
      button.addEventListener("click", () => {
        checkpoint();
        block[activeField] = hexToSignedColour(colour.hex);
        changed();
      });
      wheelPalette.append(button);
    });
    if (!wheelColours.length) {
      const empty = documentNode("span", "macro-colour-wheel-empty");
      empty.textContent = tr(
        "Aucune couleur de roue disponible.",
        "No color-wheel color available.",
        "No hay colores de rueda disponibles.",
      );
      wheelPalette.append(empty);
    }
    editor.append(
      previews,
      separator,
      choices,
      bankTitle,
      bankPalette,
      gradientTitle,
      palette,
      wheelSeparator,
      wheelTitle,
      wheelPalette,
    );
    refreshChoice();
    return editor;
  }

  function strobeSliderEditor(block) {
    const editor = documentNode("div", "macro-strobe-sliders");
    [
      ["strobeleft", tr("Strobe gauche", "Left strobe", "Estrobo izquierdo")],
      ["stroberight", tr("Strobe droit", "Right strobe", "Estrobo derecho")],
    ].forEach(([field, caption]) => {
      const label = document.createElement("label");
      const title = documentNode("span", "macro-strobe-label");
      title.textContent = caption;
      const output = documentNode("output", "macro-strobe-value");
      const input = document.createElement("input");
      input.type = "range";
      input.min = "0";
      input.max = "100";
      input.step = "1";
      input.value = String(Math.round(Math.max(0, Math.min(1, number(block[field]))) * 100));
      output.value = `${input.value} %`;
      let checkpointed = false;
      const prepareChange = () => {
        if (checkpointed) return;
        checkpoint();
        checkpointed = true;
      };
      input.addEventListener("pointerdown", prepareChange);
      input.addEventListener("keydown", prepareChange);
      input.addEventListener("input", () => {
        prepareChange();
        block[field] = String(Number(input.value) / 100);
        output.value = `${input.value} %`;
        markDirty();
      });
      input.addEventListener("change", () => {
        checkpointed = false;
        renderSelectionOverview();
      });
      label.append(title, output, input);
      editor.append(label);
    });
    return editor;
  }

  function goboPaletteEditor(block) {
    const container = documentNode("div", "macro-gobo-grid");
    const fixture = fixtures.find((candidate) =>
      candidate.fixture_id === model.fixture_id);
    const choices = fixture?.gobos || [];
    if (!choices.length) {
      const message = documentNode("p", "macro-gobo-empty");
      message.textContent = tr(
        "Aucun gobo défini dans le profil matériel.",
        "No gobo is defined in the hardware profile.",
        "No hay ningún gobo definido en el perfil del dispositivo.",
      );
      container.append(message);
      return container;
    }
    choices.forEach((choice) => {
      const button = documentNode("button", "macro-gobo-choice");
      button.type = "button";
      button.title = choice.label;
      button.setAttribute("aria-label", choice.label);
      const selectedValue = Math.floor(Number(block.goboindex) / 10) * 10;
      button.classList.toggle("selected", selectedValue === Number(choice.value));
      if (choice.image_url) {
        const image = document.createElement("img");
        image.src = choice.image_url;
        image.alt = choice.label;
        button.append(image);
      } else {
        button.textContent = choice.label;
      }
      button.addEventListener("click", () => {
        checkpoint();
        block.goboindex = Number(choice.value);
        changed();
      });
      container.append(button);
    });
    return container;
  }

  function renderFixtureFilters() {
    renderFixtureActivity(
      fixtureActivity,
      fixtures.map((fixture) => ({ ...fixture, label: displayLabel(fixture.fixture_id) })),
      selectedFixtureIds,
      (selected) => {
        selectedFixtureIds.clear();
        selected.forEach((fixtureId) => selectedFixtureIds.add(fixtureId));
        selectedGroupIds.clear();
        renderFixtureFilters();
        renderGroups();
        updateSelectionStatus();
        refreshSelectedDocuments();
      },
    );
  }

  function checkboxLabel(text, checked, onChange, className = "") {
    const label = document.createElement("label");
    if (className) label.className = className;
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = checked;
    checkbox.addEventListener("change", () => onChange(checkbox.checked));
    label.append(checkbox, document.createTextNode(text));
    return label;
  }

  function groupMap() {
    const result = new Map(groups.map((group) => [group.group_id, group]));
    for (let index = 1; index <= FIXTURE_GROUP_COUNT; index += 1) {
      const groupId = `G${index}`;
      if (!result.has(groupId)) {
        result.set(groupId, { group_id: groupId, name: "", fixture_ids: [] });
      }
    }
    groups = [...result.values()].sort((left, right) =>
      left.group_id.localeCompare(right.group_id));
    return result;
  }

  function renderGroups() {
    const availableGroups = groupMap();
    groupList.replaceChildren(...Array.from({ length: FIXTURE_GROUP_COUNT }, (_, index) => {
      const groupId = `G${index + 1}`;
      const group = availableGroups.get(groupId);
      const button = document.createElement("button");
      button.type = "button";
      const name = document.createElement("strong");
      name.textContent = group.name || groupId;
      const count = document.createElement("span");
      count.textContent = String(group.fixture_ids.length);
      button.append(name, count);
      button.disabled = group.fixture_ids.length === 0;
      if (button.disabled) selectedGroupIds.delete(groupId);
      button.classList.toggle("active", selectedGroupIds.has(groupId));
      button.addEventListener("click", () => {
        if (selectedGroupIds.has(groupId)) {
          selectedGroupIds.delete(groupId);
          group.fixture_ids.forEach((fixtureId) => selectedFixtureIds.delete(fixtureId));
        } else {
          selectedGroupIds.add(groupId);
          group.fixture_ids.forEach((fixtureId) => selectedFixtureIds.add(fixtureId));
        }
        renderFixtureFilters();
        renderGroups();
        updateSelectionStatus();
        refreshSelectedDocuments();
      });
      return button;
    }));
  }

  function updateSelectionStatus() {
    status.textContent = tr(
      `${selectedFixtureIds.size} appareil(s) sélectionné(s) · référence ${displayLabel(fixtureSelect.value)}`,
      `${selectedFixtureIds.size} selected fixture(s) · reference ${displayLabel(fixtureSelect.value)}`,
      `${selectedFixtureIds.size} dispositivo(s) seleccionado(s) · referencia ${displayLabel(fixtureSelect.value)}`,
    );
    notifyIsolationChange();
  }

  async function refreshSelectedDocuments() {
    const request = ++overviewRequest;
    const ids = [...selectedFixtureIds];
    const loaded = await Promise.all(ids.map(async (fixtureId) => {
      if (fixtureId === model?.fixture_id) return [fixtureId, model];
      if (selectedDocuments.has(fixtureId)) return [fixtureId, selectedDocuments.get(fixtureId)];
      return [fixtureId, await loadDocument(fixtureId)];
    })).catch((error) => {
      status.textContent = error.message;
      return [];
    });
    if (request !== overviewRequest) return;
    selectedDocuments.clear();
    loaded.forEach(([fixtureId, document]) => selectedDocuments.set(fixtureId, document));
    if (ids.length && !selectedFixtureIds.has(model?.fixture_id)) {
      await load(preferredReference(ids[0]));
      if (request !== overviewRequest) return;
    } else {
      render();
    }
  }

  function renderSelectionOverview(optionalAvailability = updateOptionalTrackVisibility()) {
    selectionOverview.replaceChildren();
    const tracks = [
      [tr("Int.", "Int.", "Int."), "brightness"],
      [tr("Coul.", "Color", "Color"), "colour"],
      ["Str.", "strobe"],
      ...(optionalAvailability.movement ? [["Pos.", "movement"]] : []),
      ...(optionalAvailability.rotate ? [["Rot.", "rotate"]] : []),
      ...(optionalAvailability.gobo ? [["Gob.", "gobo"]] : []),
    ];
    [...selectedFixtureIds].forEach((fixtureId) => {
      const document = selectedDocuments.get(fixtureId);
      if (!document) return;
      const row = documentNode("div", "macro-overview-row");
      row.classList.toggle("active", fixtureId === model?.fixture_id);
      row.tabIndex = 0;
      const selectOverviewRow = () => {
        load(preferredReference(fixtureId)).catch((error) => { status.textContent = error.message; });
      };
      row.addEventListener("click", selectOverviewRow);
      row.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        selectOverviewRow();
      });
      const reference = documentNode("button", "macro-overview-reference");
      reference.type = "button";
      reference.textContent = displayLabel(fixtureId);
      reference.addEventListener("click", (event) => {
        event.stopPropagation();
        selectOverviewRow();
      });
      row.style.gridTemplateColumns = `3.5rem repeat(${tracks.length}, minmax(0, 1fr))`;
      row.style.minWidth = "0";
      row.append(reference, ...tracks.map(([label, kind]) =>
        overviewTrack(label, document, kind)));
      selectionOverview.append(row);
    });
  }

  function overviewTrack(label, document, kind) {
    const container = documentNode("div", "macro-overview-track");
    const caption = documentNode("span");
    caption.textContent = label;
    const svg = element("svg", { viewBox: "0 0 240 34", preserveAspectRatio: "none" });
    const definitions = element("defs", {}); svg.append(definitions);
    const duration = Math.max(number(document.duration), 0.001);
    const ox = (value) => number(value) / duration * 240;
    if (kind === "brightness") {
      svg.append(element("path", {
        d: document.brightness.map((point, index) => `${index ? "L" : "M"} ${ox(point.x)} ${32 - number(point.y ?? 0) * 28}`).join(" "),
        class: "brightness-curve",
      }));
    } else {
      const blocks = collectionFor(document, kind);
      const blockX = (value) => 2 + number(value) / duration * 236;
      blocks.forEach((block) => {
        const left = blockX(block.xleft);
        const right = blockX(block.xright);
        svg.append(element("rect", {
          x: left + 1, y: 5,
          width: Math.max(1, right - left - 2), height: 24,
          rx: 3, ry: 3,
          fill: kind === "colour" ? colourBlockFill(definitions, `overview-${kind}-${Math.random().toString(36).slice(2)}`, block) : ({ strobe: "#e6edf7", movement: "#9167d8", rotate: "#43b7a9", gobo: "#d89b43" })[kind],
        }));
      });
    }
    const miniPlayhead = element("line", {
      x1: Math.max(0, Math.min(240, playhead / duration * 240)),
      x2: Math.max(0, Math.min(240, playhead / duration * 240)),
      y1: 0,
      y2: 34,
      class: "macro-overview-playhead",
    });
    miniPlayhead.dataset.duration = String(duration);
    svg.append(miniPlayhead);
    container.append(caption, svg);
    return container;
  }

  function notifyLayoutChange() {
    requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }

  function draggable(node, move, start) {
    node.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault(); checkpoint(); start(event); node.setPointerCapture(event.pointerId);
      const onMove = (next) => { move(next); markDirty(); };
      node.addEventListener("pointermove", onMove);
      node.addEventListener("pointerup", () => { node.removeEventListener("pointermove", onMove); render(); }, { once: true });
    });
  }
}

function fixtureGroup(fixtureId) { return fixtureId.replace(/-simple$/, "").replace(/-\d+$/, ""); }
function groupLabel(group) { return ({ mh: "MH", par: "PAR", bar: "BAR", strobe: "STROBE", mirrorball: "BALL", effect: "EFFECT", laser: "EFFECT" })[group] || group.toUpperCase(); }
function fixtureShortLabel(fixtureId) {
  const simple = fixtureId.endsWith("-simple");
  const canonical = fixtureId.replace(/-simple$/, "");
  const match = canonical.match(/^(.*)-(\d+)$/);
  const group = match ? match[1] : canonical;
  const index = match ? match[2] : "";
  return `${groupLabel(group)}${index ? ` ${index}` : ""}${simple ? " (S)" : ""}`;
}
function collectionFor(document, kind) {
  return ({ brightness: document.brightness, colour: document.colours, strobe: document.strobes, movement: document.movements, rotate: document.rotations, gobo: document.gobos })[kind] || [];
}
function trackHeight(kind) { return kind === "brightness" ? 70 : 35; }
function kindLabel(kind) {
  return {
    brightness: localText("Intensité", "Intensity", "Intensidad"),
    colour: localText("Couleur", "Color", "Color"),
    strobe: localText("Strobe", "Strobe", "Estrobo"),
    movement: localText("Mouvement", "Movement", "Movimiento"),
    rotate: localText("Rotation", "Rotation", "Rotación"),
    gobo: localText("Gobo", "Gobo", "Gobo"),
  }[kind] || kind;
}
function fieldLabel(field) {
  const labels = {
    x: ["Temps", "Time", "Tiempo"],
    y: ["Valeur", "Value", "Valor"],
    type: ["Type", "Type", "Tipo"],
    strobeleft: ["Strobe gauche", "Left strobe", "Estrobo izquierdo"],
    stroberight: ["Strobe droit", "Right strobe", "Estrobo derecho"],
    pattern: ["Forme", "Pattern", "Forma"],
    width: ["Largeur", "Width", "Anchura"],
    height: ["Hauteur", "Height", "Altura"],
    offset_x: ["Décalage X", "X offset", "Desplazamiento X"],
    offset_y: ["Décalage Y", "Y offset", "Desplazamiento Y"],
    round_angle: ["Angle arrondi", "Round angle", "Ángulo redondeado"],
    offset_angle: ["Décalage angulaire", "Angle offset", "Desplazamiento angular"],
    period_time: ["Période", "Period", "Período"],
    frequency_x: ["Fréquence X", "X frequency", "Frecuencia X"],
    frequency_y: ["Fréquence Y", "Y frequency", "Frecuencia Y"],
    phase_x: ["Phase X", "X phase", "Fase X"],
    phase_y: ["Phase Y", "Y phase", "Fase Y"],
    direction: ["Sens du parcours", "Path direction", "Dirección del recorrido"],
    relative: ["Relatif", "Relative", "Relativo"],
    start_angle: ["Angle initial", "Start angle", "Ángulo inicial"],
    rotateleft: ["Rotation gauche", "Left rotation", "Rotación izquierda"],
    rotateright: ["Rotation droite", "Right rotation", "Rotación derecha"],
  };
  const label = labels[field];
  return label ? localText(...label) : field;
}
function fieldsFor(kind) {
  return {
    brightness: ["x", "y", "type"],
    colour: [],
    strobe: [],
    movement: ["pattern", "width", "height", "offset_x", "offset_y", "round_angle", "offset_angle", "period_time", "frequency_x", "frequency_y", "phase_x", "phase_y", "type", "direction", "relative", "start_angle"],
    rotate: ["rotateleft", "rotateright"],
    gobo: [],
  }[kind];
}
function movementPreview(block) {
  const container = documentNode("div", "movement-preview");
  const svg = element("svg", { viewBox: "0 0 160 100", role: "img", "aria-label": `Aperçu ${block.pattern}` });
  const points = [];
  for (let index = 0; index <= 64; index += 1) {
    const t = index / 64 * Math.PI * 2;
    let px = Math.cos(t); let py = Math.sin(t);
    const pattern = normalisedMovementPattern(block.pattern);
    if (pattern === "Line") { px = index / 32 - 1; py = 0; }
    else if (pattern === "Line2") { px = 1 - index / 32; py = px; }
    else if (pattern === "Eight") { px = Math.sin(t); py = Math.sin(2 * t); }
    else if (pattern === "Leaf") { px = Math.sign(Math.sin(t)) * Math.sqrt(Math.abs(Math.sin(t))); py = Math.sin(2 * t); }
    else if (/lissajous/i.test(block.pattern)) { px = Math.sin(2 * t + Math.PI / 2); py = Math.sin(3 * t); }
    else if (pattern === "SquareChoppy") {
      const positions = [[-1, -1], [0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0]];
      [px, py] = positions[Math.floor((index / 64) * 8) % 8];
    } else if (pattern === "Square") {
      const side = Math.floor(index / 16) % 4; const progress = index % 16 / 16;
      [[-1 + 2 * progress, -1], [1, -1 + 2 * progress], [1 - 2 * progress, 1], [-1, 1 - 2 * progress]].forEach((value, candidate) => { if (candidate === side) [px, py] = value; });
    } else if (/diamond/i.test(block.pattern)) { px = Math.cos(t); py = Math.sin(t); const scale = Math.abs(px) + Math.abs(py); px /= scale; py /= scale; }
    points.push(`${80 + px * Number(block.width) * .6},${50 + py * Number(block.height) * .35}`);
  }
  svg.append(element("polyline", { points: points.join(" "), class: "movement-preview-path" }));
  container.append(svg);
  return container;
}
function normalisedMovementPattern(pattern) {
  if (/squarechoppy/i.test(pattern)) return "SquareChoppy";
  if (/lissajous/i.test(pattern)) return "Lissajous";
  if (/eight/i.test(pattern)) return "Eight";
  if (/leaf/i.test(pattern)) return "Leaf";
  if (/diamond/i.test(pattern)) return "Diamond";
  if (/square|squar/i.test(pattern)) return "Square";
  if (/line2/i.test(pattern)) return "Line2";
  if (/line/i.test(pattern)) return "Line";
  return "Circle";
}

function waveformIcon(waveform) {
  const svg = element("svg", { viewBox: "0 0 100 36", "aria-hidden": "true" });
  const samples = waveform === "square" ? 16 : 48;
  const points = [];
  for (let index = 0; index <= samples; index += 1) {
    const phase = index / samples;
    points.push(`${(phase * 96 + 2).toFixed(2)},${(33 - waveformValue(waveform, phase, index === samples) * 30).toFixed(2)}`);
  }
  svg.append(element("polyline", { points: points.join(" "), class: "macro-waveform-icon-path" }));
  return svg;
}

function intensityWaveformPoints(macroDuration, effect, fixtureIndex) {
  const duration = Math.max(0.001, Number(macroDuration));
  const start = Math.max(0, Math.min(duration, Number(effect.startBeat) || 0));
  const cycleBeats = Math.max(0.0625, Number(effect.cycleBeats) || 1);
  const repetitions = effect.loop
    ? Math.max(1, Math.ceil((duration - start) / cycleBeats))
    : Math.max(1, Math.round(Number(effect.repeats) || 1));
  const end = Math.min(duration, start + repetitions * cycleBeats);
  const phaseBeats = Number(effect.phaseBeats) || 0;
  const phaseOffset = fixtureIndex * phaseBeats / cycleBeats
    * (effect.shiftDirection === "left" ? 1 : -1);
  const samplesPerCycle = effect.waveform === "sine" ? 8 : 4;
  const values = [];
  if (start > 0) values.push([0, 0], [start, 0]);
  for (let cycle = 0; cycle < repetitions; cycle += 1) {
    for (let sample = 0; sample <= samplesPerCycle; sample += 1) {
      const beat = start + (cycle + sample / samplesPerCycle) * cycleBeats;
      if (beat > end + 1e-9) break;
      const phase = sample / samplesPerCycle + phaseOffset;
      const minimum = Math.max(0, Math.min(1, Number(effect.minimum ?? 0)));
      const maximum = Math.max(minimum, Math.min(1, Number(effect.maximum ?? 1)));
      const unitValue = waveformValue(
        effect.waveform,
        phase,
        sample === samplesPerCycle,
      );
      values.push([beat, minimum + (maximum - minimum) * unitValue]);
    }
  }
  if (end < duration) values.push([end, 0], [duration, 0]);
  if (!values.length) values.push([0, 0], [duration, 0]);
  const points = values.map(([x, y]) => ({
    x: decimalString(x),
    y: decimalString(Math.max(0, Math.min(1, y))),
    type: 2,
  }));
  points[0].type = 1;
  points[points.length - 1].type = 3;
  return points;
}

function intensityWaveformSegmentPoints(macroDuration, effect, fixtureIndex) {
  const duration = Math.max(0.001, Number(macroDuration));
  const start = Math.max(0, Math.min(duration, Number(effect.startBeat) || 0));
  const cycleBeats = Math.max(0.0625, Number(effect.cycleBeats) || 1);
  const repetitions = effect.loop
    ? Math.max(1, Math.ceil((duration - start) / cycleBeats))
    : Math.max(1, Math.round(Number(effect.repeats) || 1));
  const end = Math.min(duration, start + repetitions * cycleBeats);
  return intensityWaveformPoints(duration, effect, fixtureIndex)
    .filter((point) => Number(point.x) >= start && Number(point.x) <= end);
}

function intensityEffectRange(macroDuration, effect) {
  const duration = Math.max(0.001, Number(macroDuration));
  const start = Math.max(0, Math.min(duration, Number(effect.startBeat) || 0));
  const cycleBeats = Math.max(0.0625, Number(effect.cycleBeats) || 1);
  const repetitions = effect.loop
    ? Math.max(1, Math.ceil((duration - start) / cycleBeats))
    : Math.max(1, Math.round(Number(effect.repeats) || 1));
  return {
    start,
    end: effect.loop
      ? duration
      : Math.min(duration, start + repetitions * cycleBeats),
  };
}

function mergeIntensityWaveformSegments(existingPoints, macroDuration, effects, fixtureIndex) {
  const duration = Math.max(0.001, Number(macroDuration));
  let points = existingPoints.map((point) => ({ ...point }));
  [...effects]
    .sort((left, right) => Number(left.startBeat) - Number(right.startBeat))
    .forEach((effect) => {
      const start = Math.max(0, Math.min(duration, Number(effect.startBeat) || 0));
      const cycleBeats = Math.max(0.0625, Number(effect.cycleBeats) || 1);
      const repetitions = effect.loop
        ? Math.max(1, Math.ceil((duration - start) / cycleBeats))
        : Math.max(1, Math.round(Number(effect.repeats) || 1));
      const end = Math.min(duration, start + repetitions * cycleBeats);
      points = points.filter((point) => Number(point.x) < start || Number(point.x) > end);
      points.push(...intensityWaveformSegmentPoints(duration, effect, fixtureIndex));
    });
  points.sort((left, right) => Number(left.x) - Number(right.x));
  if (points.length < 2) points.push({ x: decimalString(duration), y: "0", type: 3 });
  points.forEach((point) => { point.type = 2; });
  points[0].type = 1;
  points[points.length - 1].type = 3;
  return points;
}

function phaseShiftIntensityWaveform(points, macroDuration, offsetBeats) {
  const duration = Math.max(0.001, Number(macroDuration));
  const source = [...points]
    .map((point, index) => ({
      index,
      x: Number(point.x),
      y: Math.max(0, Math.min(1, Number(point.y) || 0)),
    }))
    .filter((point) => Number.isFinite(point.x))
    .sort((left, right) => left.x - right.x || left.index - right.index);
  if (source.length < 2) return cloneIntensityPoints(points);
  const offset = Number(offsetBeats) || 0;
  const normalise = (beat) => ((beat % duration) + duration) % duration;
  const wrappedOffset = normalise(offset);
  if (wrappedOffset < 1e-9 || duration - wrappedOffset < 1e-9) {
    return cloneIntensityPoints(points);
  }
  const valuesAt = (beat) => {
    const position = normalise(beat);
    const exact = source.filter((point) => Math.abs(point.x - position) < 1e-9);
    if (exact.length) {
      // Plusieurs points au même beat codent un saut vertical. Le premier est
      // la valeur d'arrivée et le dernier la valeur de départ.
      return { before: exact[0].y, after: exact[exact.length - 1].y };
    }
    const leftIndex = source.findLastIndex((point) => point.x < position);
    const left = source[Math.max(0, leftIndex)];
    const right = source.find((point) => point.x > position);
    if (!right || right.x === left.x) return { before: left.y, after: left.y };
    const ratio = (position - left.x) / (right.x - left.x);
    const value = left.y + (right.y - left.y) * ratio;
    return { before: value, after: value };
  };
  const boundary = valuesAt(-wrappedOffset);
  const shifted = source
    .map((point) => ({ ...point, shiftedX: normalise(point.x + wrappedOffset) }))
    .filter((point) => point.shiftedX > 1e-9 && point.shiftedX < duration - 1e-9)
    .sort((left, right) => {
      const positionDelta = left.shiftedX - right.shiftedX;
      if (Math.abs(positionDelta) > 1e-9) return positionDelta;
      // At the cyclic seam, x=duration is the end of the preceding period
      // and must be drawn before x=0, the start of the next one. Keeping the
      // opposite order turns a vertical sawtooth edge into a spurious V.
      const sourceDelta = right.x - left.x;
      return Math.abs(sourceDelta) > 1e-9 ? sourceDelta : left.index - right.index;
    })
    .map((point) => ({
      x: decimalString(point.shiftedX),
      y: decimalString(point.y),
      type: 2,
    }));
  shifted.unshift({ x: "0", y: decimalString(boundary.after), type: 1 });
  shifted.push({
    x: decimalString(duration),
    y: decimalString(boundary.before),
    type: 3,
  });
  shifted[0].type = 1;
  shifted[shifted.length - 1].type = 3;
  return shifted;
}

function shiftIntervalBlock(block, duration, offsetBeats) {
  const safeDuration = Math.max(0.001, Number(duration));
  const start = Number(block.xleft) || 0;
  const end = Number(block.xright) || start;
  const span = Math.max(0, end - start);
  if (span >= safeDuration) return [{ ...block, xleft: "0", xright: decimalString(safeDuration) }];
  const shiftedStart = ((start + Number(offsetBeats)) % safeDuration + safeDuration) % safeDuration;
  const shiftedEnd = shiftedStart + span;
  if (shiftedEnd <= safeDuration) {
    return [{ ...block, xleft: decimalString(shiftedStart), xright: decimalString(shiftedEnd) }];
  }
  return [
    { ...block, xleft: decimalString(shiftedStart), xright: decimalString(safeDuration) },
    { ...block, xleft: "0", xright: decimalString(shiftedEnd - safeDuration) },
  ];
}

function cloneIntensityPoints(points) {
  return points.map((point) => ({ ...point }));
}

function waveformValue(waveform, phase, preferCycleEnd = false) {
  const value = ((phase % 1) + 1) % 1;
  if (waveform === "square") return value < 0.5 ? 1 : 0;
  const atPositiveCycleBoundary = preferCycleEnd
    && phase > 0
    && (value < 1e-9 || 1 - value < 1e-9);
  if (waveform === "ramp-down") return atPositiveCycleBoundary ? 0 : 1 - value;
  if (waveform === "ramp-up") return atPositiveCycleBoundary ? 1 : value;
  return (1 - Math.cos(value * Math.PI * 2)) / 2;
}

function decimalString(value) {
  return Number(value).toFixed(6).replace(/0+$/u, "").replace(/\.$/u, "") || "0";
}

function normaliseDegrees(value) {
  return ((Math.round(Number(value)) % 360) + 360) % 360;
}

function element(name, attributes) { const node = document.createElementNS(SVG_NS, name); Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value)); return node; }
function documentNode(name, className = "") { const node = document.createElement(name); if (className) node.className = className; return node; }
function text(x, y, value, className = "") { const node = element("text", { x, y, class: className }); node.textContent = value; return node; }
function localPoint(svg, event) { const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY; return point.matrixTransform(svg.getScreenCTM().inverse()); }
function colourCss(value) { return `#${(Number(value) & 0xffffff).toString(16).padStart(6, "0")}`; }
function colourBlockFill(definitions, id, block) {
  const left = colourCss(block.colourleft);
  const right = colourCss(block.colourright);
  if (left === right) return left;
  const gradient = element("linearGradient", { id, x1: "0%", x2: "100%", y1: "0%", y2: "0%" });
  gradient.append(
    element("stop", { offset: "0%", "stop-color": left }),
    element("stop", { offset: "100%", "stop-color": right }),
  );
  definitions.append(gradient);
  return `url(#${id})`;
}
function hexToSignedColour(hex) {
  const unsigned = Number.parseInt(`ff${hex.replace("#", "")}`, 16);
  return unsigned > 0x7fffffff ? unsigned - 0x100000000 : unsigned;
}
