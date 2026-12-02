import { localText } from "./i18n.js?v=20260807-49";

const SVG_NS = "http://www.w3.org/2000/svg";

export function setupMacroEditor({ listFixtures, loadDocument, saveDocument, loadGroups, saveGroups, createMovementPreset, loadPalette, loadMacroPalette, seek, onIsolationChange }) {
  const tr = (french, english, spanish) => localText(french, english, spanish);
  const panel = document.querySelector("#macro-editor-dialog");
  const application = document.querySelector(".application");
  const fixtureSelect = document.querySelector("#macro-editor-fixture");
  const treePanel = document.querySelector("#macro-editor-tree-panel");
  const fixtureList = document.querySelector("#macro-editor-fixture-list");
  const categoryList = document.querySelector("#macro-editor-category-list");
  const allFixtures = document.querySelector("#macro-editor-all-fixtures");
  const groupList = document.querySelector("#macro-editor-group-list");
  const groupAvailability = document.querySelector("#macro-editor-group-availability");
  const removeGroups = document.querySelector("#macro-editor-group-remove");
  const groupName = document.querySelector("#macro-editor-group-name");
  const confirmGroup = document.querySelector("#macro-editor-group-confirm");
  const selectionOverview = document.querySelector("#macro-editor-selection-overview");
  const timeline = document.querySelector("#macro-editor-timeline");
  const inspector = document.querySelector("#macro-editor-inspector");
  const status = document.querySelector("#macro-editor-status");
  const saveButton = document.querySelector("#macro-editor-save");
  const undoButton = document.querySelector("#macro-editor-undo");
  const redoButton = document.querySelector("#macro-editor-redo");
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
  let pendingGroupId;

  const translateControls = () => {
    undoButton.textContent = tr("Annuler", "Undo", "Deshacer");
    redoButton.textContent = tr("Rétablir", "Redo", "Rehacer");
    saveButton.textContent = tr("Appliquer à tous", "Apply all", "Aplicar a todos");
  };
  translateControls();

  const clone = (value) => structuredClone(value);
  const snap = (value) => {
    const step = Number(document.querySelector("#macro-editor-snap").value);
    return step ? Math.round(value / step) * step : value;
  };
  const number = (value) => Number.parseFloat(value);
  const displayLabel = (fixtureId) => fixtures.find(
    (fixture) => fixture.fixture_id === fixtureId,
  )?.patch_label || fixtureShortLabel(fixtureId);
  const markDirty = () => {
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
    [fixtures, groups] = await Promise.all([listFixtures(), loadGroups()]);
    fixtureSelect.replaceChildren(...fixtures.map((fixture) => {
      const option = document.createElement("option");
      option.value = fixture.fixture_id;
      option.textContent = displayLabel(fixture.fixture_id);
      return option;
    }));
    selectedFixtureIds.clear();
    selectedGroupIds.clear();
    pendingGroupId = undefined;
    groupName.hidden = true;
    confirmGroup.hidden = true;
    renderFixtureFilters();
    renderGroups();
    panel.hidden = false;
    treePanel.hidden = false;
    application.classList.add("macro-editing");
    panel.classList.remove("collapsed");
    notifyLayoutChange();
    if (fixtures.length) await load(fixtures[0].fixture_id);
    await refreshSelectedDocuments();
  }

  async function refreshActiveMacro() {
    if (panel.hidden) return;
    const request = ++macroRefreshRequest;
    const previousReference = model?.fixture_id || fixtureSelect.value;
    const previousSelection = new Set(selectedFixtureIds);
    const [nextFixtures, nextGroups, bankPalette] = await Promise.all([
      listFixtures(),
      loadGroups(),
      loadMacroPalette().catch(() => ({ palette: [] })),
    ]);
    if (request !== macroRefreshRequest || panel.hidden) return;
    fixtures = nextFixtures;
    groups = nextGroups;
    macroColourPalette = bankPalette.palette || [];
    selectedDocuments.clear();
    selectedGroupIds.clear();
    selectedFixtureIds.clear();
    fixtures.forEach((fixture) => {
      if (previousSelection.has(fixture.fixture_id)) {
        selectedFixtureIds.add(fixture.fixture_id);
      }
    });
    fixtureSelect.replaceChildren(...fixtures.map((fixture) => {
      const option = document.createElement("option");
      option.value = fixture.fixture_id;
      option.textContent = displayLabel(fixture.fixture_id);
      return option;
    }));
    renderFixtureFilters();
    renderGroups();
    const reference = fixtures.some((fixture) =>
      fixture.fixture_id === previousReference)
      ? previousReference
      : fixtures[0]?.fixture_id;
    if (!reference) {
      model = undefined;
      timeline.replaceChildren();
      selectionOverview.replaceChildren();
      renderInspector();
      return;
    }
    fixtureSelect.value = reference;
    await load(reference);
    if (request !== macroRefreshRequest) return;
    await refreshSelectedDocuments();
  }

  async function load(fixtureId) {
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
    document.querySelectorAll("[data-editor-section]").forEach((section) => section.classList.remove("contextual"));
    saveButton.disabled = true;
    undoButton.disabled = true;
    redoButton.disabled = true;
    status.textContent = `${displayLabel(model.fixture_id)} · ${model.duration} beats`;
    render();
    renderSelectionOverview();
    onIsolationChange({
      enabled: isolateInput.checked,
      fixtureId: model.fixture_id,
      editorOpen: true,
    });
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
      inspector.textContent = tr(
        "Sélectionnez au moins une fixture pour afficher ses timelines.",
        "Select at least one fixture to display its timelines.",
        "Seleccione al menos un dispositivo para mostrar sus líneas de tiempo.",
      );
      return;
    }
    const optionalAvailability = updateOptionalTrackVisibility();
    const duration = number(model.duration);
    const width = 1200;
    const labelWidth = 110;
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
      svg.append(text(8, top + height / 2 + 4, label, "track-label"));
      svg.append(element("rect", { x: labelWidth, y: top, width: plotWidth, height, class: "macro-track" }));
    });
    const points = model.brightness;
    if (openSections.includes("brightness")) {
      const bottom = tops.brightness + 65;
      const path = points.map((point, index) => `${index ? "L" : "M"} ${x(point.x)} ${bottom - number(point.y ?? 0) * 60}`).join(" ");
      svg.append(element("path", { d: path, class: "brightness-curve" }));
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
      setupBrightnessMarquee(svg, points, x, beat, bottom, tops.brightness, plotWidth);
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

  function setupBrightnessMarquee(svg, points, x, beat, bottom, top, plotWidth) {
    svg.addEventListener("pointerdown", (event) => {
      if (!event.target.classList.contains("macro-track")) return;
      const start = localPoint(svg, event);
      if (start.x < 110 || start.x > 110 + plotWidth || start.y < top || start.y > top + 70) return;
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
        const boundedX = Math.max(110, Math.min(110 + plotWidth, current.x));
        rectangle.setAttribute("x", Math.min(start.x, boundedX));
        rectangle.setAttribute("width", Math.abs(boundedX - start.x));
      };
      const finish = (endEvent) => {
        const current = localPoint(svg, endEvent);
        const boundedX = Math.max(110, Math.min(110 + plotWidth, current.x));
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
    deleteButton.disabled = !selection;
    copyButton.disabled = !selection;
    pasteButton.disabled = !clipboard;
    if (!selection) { inspector.textContent = tr("Sélectionnez un point ou un bloc pour modifier ses valeurs.", "Select a point or block to edit its values.", "Seleccione un punto o bloque para editar sus valores."); return; }
    if ((selection.indices?.length || 1) > 1) {
      inspector.textContent = tr(
        `${selection.indices.length} éléments sélectionnés.`,
        `${selection.indices.length} selected items.`,
        `${selection.indices.length} elementos seleccionados.`,
      );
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
      ["Circle", "Line", "Square", "Diamond", "Lissajous"].forEach((name) => {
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
    fields.forEach((field) => {
      const label = document.createElement("label");
      label.textContent = fieldLabel(field);
      const input = document.createElement("input");
      const textual = selection.kind === "movement" && ["pattern", "direction", "type"].includes(field);
      input.type = textual ? "text" : "number";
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
      label.append(input); inspector.append(label);
    });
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
  document.querySelector("#macro-editor-close").addEventListener("click", () => {
    hideContextMenu();
    panel.hidden = true;
    treePanel.hidden = true;
    application.classList.remove("macro-editing");
    onIsolationChange({ enabled: false, fixtureId: undefined, editorOpen: false });
    notifyLayoutChange();
  });
  isolateInput.addEventListener("change", () => {
    isolateState.value = isolateInput.checked ? "ON" : "OFF";
    onIsolationChange({
      enabled: isolateInput.checked,
      fixtureId: model?.fixture_id,
      editorOpen: !panel.hidden,
    });
  });
  document.querySelectorAll("[data-editor-section]").forEach((section) => {
    section.addEventListener("toggle", () => { if (model) render(); });
  });
  fixtureSelect.addEventListener("change", () => load(fixtureSelect.value).catch((error) => { status.textContent = error.message; }));
  allFixtures.addEventListener("change", () => {
    selectedFixtureIds.clear();
    if (allFixtures.checked) fixtures.forEach((fixture) =>
      selectedFixtureIds.add(fixture.fixture_id));
    selectedGroupIds.clear();
    renderFixtureFilters();
    renderGroups();
    updateSelectionStatus();
    refreshSelectedDocuments();
  });
  document.querySelector("#macro-editor-group-add").addEventListener("click", assignFixturesToNextGroup);
  confirmGroup.addEventListener("click", confirmGroupAssignment);
  removeGroups.addEventListener("click", clearSelectedGroups);
  groupName.addEventListener("keydown", (event) => {
    if (event.key === "Enter") confirmGroupAssignment();
    if (event.key === "Escape") {
      pendingGroupId = undefined;
      groupName.hidden = true;
      confirmGroup.hidden = true;
    }
  });
  undoButton.addEventListener("click", () => restore(history, future));
  redoButton.addEventListener("click", () => restore(future, history));
  saveButton.addEventListener("click", async () => {
    try {
      const targets = selectedFixtureIds.size ? [...selectedFixtureIds] : [model.fixture_id];
      const results = [];
      for (const fixtureId of targets) {
        const document = clone(model);
        document.fixture_id = fixtureId;
        results.push(await saveDocument(fixtureId, document));
      }
      model = results[targets.indexOf(fixtureSelect.value)] || results[0];
      results.forEach((document) => selectedDocuments.set(document.fixture_id, document));
      history = []; future = []; saveButton.disabled = true; undoButton.disabled = true; redoButton.disabled = true;
      status.textContent = tr(
        `Modifications appliquées à ${targets.length} appareil(s).`,
        `Changes applied to ${targets.length} fixture(s).`,
        `Cambios aplicados a ${targets.length} dispositivo(s).`,
      );
      window.dispatchEvent(new CustomEvent("macroeditorchange")); render();
    } catch (error) { status.textContent = error.message; }
  });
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
    if (!line || !model) return;
    const position = 110 + playhead / number(model.duration) * 1070;
    line.setAttribute("x1", position); line.setAttribute("x2", position);
  });
  window.addEventListener("macroscenechange", () => {
    refreshActiveMacro().catch((error) => { status.textContent = error.message; });
  });
  window.addEventListener("macrofixturepick", (event) => {
    const fixtureId = event.detail?.fixtureId;
    if (panel.hidden || !fixtures.some((fixture) => fixture.fixture_id === fixtureId)) return;
    if (selectedFixtureIds.has(fixtureId)) selectedFixtureIds.delete(fixtureId);
    else selectedFixtureIds.add(fixtureId);
    selectedGroupIds.clear();
    renderFixtureFilters();
    renderGroups();
    updateSelectionStatus();
    refreshSelectedDocuments();
  });
  window.addEventListener("languagechange", () => {
    if (panel.hidden) return;
    translateControls();
    renderFixtureFilters();
    renderGroups();
    updateSelectionStatus();
    render();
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
    const categories = [...new Set(fixtures.map((fixture) =>
      fixtureGroup(fixture.fixture_id)))].sort();
    categoryList.replaceChildren(...categories.map((category) => checkboxLabel(
      groupLabel(category),
      fixtures.filter((fixture) => fixtureGroup(fixture.fixture_id) === category)
        .every((fixture) => selectedFixtureIds.has(fixture.fixture_id)),
      (checked) => {
        fixtures.filter((fixture) => fixtureGroup(fixture.fixture_id) === category)
          .forEach((fixture) => {
            if (checked) selectedFixtureIds.add(fixture.fixture_id);
            else selectedFixtureIds.delete(fixture.fixture_id);
          });
        selectedGroupIds.clear();
        renderFixtureFilters();
        renderGroups();
        updateSelectionStatus();
        refreshSelectedDocuments();
      },
      "color-adjust-category",
    )));
    fixtureList.replaceChildren(...fixtures.map((fixture) => checkboxLabel(
      fixture.fixture_id,
      selectedFixtureIds.has(fixture.fixture_id),
      (checked) => {
        if (checked) selectedFixtureIds.add(fixture.fixture_id);
        else selectedFixtureIds.delete(fixture.fixture_id);
        selectedGroupIds.clear();
        renderFixtureFilters();
        renderGroups();
        updateSelectionStatus();
        refreshSelectedDocuments();
      },
      "macro-fixture-item",
    )));
    allFixtures.checked = fixtures.length > 0
      && selectedFixtureIds.size === fixtures.length;
    allFixtures.indeterminate = selectedFixtureIds.size > 0
      && selectedFixtureIds.size < fixtures.length;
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
    for (let index = 1; index <= 8; index += 1) {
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
    groupList.replaceChildren(...Array.from({ length: 8 }, (_, index) => {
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
    groupAvailability.textContent = [...availableGroups.values()]
      .some((group) => group.fixture_ids.length === 0)
      ? ""
      : tr("Aucun groupe disponible", "No group available", "No hay grupos disponibles");
    removeGroups.disabled = selectedGroupIds.size === 0;
  }

  function assignFixturesToNextGroup() {
    const emptyGroup = [...groupMap().values()]
      .find((group) => group.fixture_ids.length === 0);
    if (!emptyGroup) {
      groupAvailability.textContent = tr("Aucun groupe disponible", "No group available", "No hay grupos disponibles");
      return;
    }
    if (!selectedFixtureIds.size) {
      groupAvailability.textContent = tr("Sélectionnez au moins une fixture.", "Select at least one fixture.", "Seleccione al menos un dispositivo.");
      return;
    }
    pendingGroupId = emptyGroup.group_id;
    groupName.value = "";
    groupName.placeholder = emptyGroup.group_id;
    groupName.hidden = false;
    confirmGroup.hidden = false;
    groupName.focus();
  }

  function confirmGroupAssignment() {
    const name = groupName.value.trim();
    if (!pendingGroupId || !name) {
      groupAvailability.textContent = tr("Saisissez un nom de groupe.", "Enter a group name.", "Introduzca un nombre de grupo.");
      groupName.focus();
      return;
    }
    const group = groupMap().get(pendingGroupId);
    group.name = name;
    group.fixture_ids = [...selectedFixtureIds];
    selectedFixtureIds.clear();
    pendingGroupId = undefined;
    groupName.hidden = true;
    confirmGroup.hidden = true;
    renderFixtureFilters();
    renderGroups();
    refreshSelectedDocuments();
    persistGroups();
  }

  function clearSelectedGroups() {
    if (!selectedGroupIds.size) return;
    const availableGroups = groupMap();
    selectedGroupIds.forEach((groupId) => {
      availableGroups.get(groupId).fixture_ids = [];
      availableGroups.get(groupId).name = "";
    });
    selectedGroupIds.clear();
    selectedFixtureIds.clear();
    renderFixtureFilters();
    renderGroups();
    refreshSelectedDocuments();
    persistGroups();
  }

  async function persistGroups() {
    try {
      groups = await saveGroups(groups);
    } catch (error) {
      groupAvailability.textContent = error.message;
    }
  }

  function updateSelectionStatus() {
    status.textContent = tr(
      `${selectedFixtureIds.size} appareil(s) sélectionné(s) · référence ${displayLabel(fixtureSelect.value)}`,
      `${selectedFixtureIds.size} selected fixture(s) · reference ${displayLabel(fixtureSelect.value)}`,
      `${selectedFixtureIds.size} dispositivo(s) seleccionado(s) · referencia ${displayLabel(fixtureSelect.value)}`,
    );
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
    render();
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
        fixtureSelect.value = fixtureId;
        load(fixtureId).catch((error) => { status.textContent = error.message; });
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
      row.style.gridTemplateColumns = `4.5rem repeat(${tracks.length}, minmax(6rem, 1fr))`;
      row.style.minWidth = `${4.5 + tracks.length * 6.35}rem`;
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
function groupLabel(group) { return ({ mh: "MH", par: "PAR", bar: "BAR", strobe: "STR", mirrorball: "MB", effect: "FX", laser: "LAS" })[group] || group.toUpperCase(); }
function fixtureShortLabel(fixtureId) {
  const simple = fixtureId.endsWith("-simple");
  const canonical = fixtureId.replace(/-simple$/, "");
  const match = canonical.match(/^(.*)-(\d+)$/);
  const group = match ? match[1] : canonical;
  const index = match ? match[2] : "";
  return `${groupLabel(group)}${index ? ` ${index}` : ""}${simple ? " S" : ""}`;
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
    direction: ["Direction", "Direction", "Dirección"],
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
    if (/line/i.test(block.pattern)) { px = index / 32 - 1; py = 0; }
    else if (/lissajous/i.test(block.pattern)) { px = Math.sin(2 * t + Math.PI / 2); py = Math.sin(3 * t); }
    else if (/square|squar/i.test(block.pattern)) {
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
  if (/lissajous/i.test(pattern)) return "Lissajous";
  if (/diamond/i.test(pattern)) return "Diamond";
  if (/square|squar/i.test(pattern)) return "Square";
  if (/line/i.test(pattern)) return "Line";
  return "Circle";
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
