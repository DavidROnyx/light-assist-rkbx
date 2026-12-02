import { localText } from "./i18n.js?v=20260814-79";

const MAX_DMX = 255;
const MIN_LIMIT_SPAN = 1;

export function setupMovementTestUi({
  loadRig,
  savePlacement,
  sendTest,
  stopTest,
  onPlacementPreview,
  onTestPreview,
  onTestEnd,
}) {
  const dialog = document.querySelector("#movement-test-dialog");
  const setupDialog = document.querySelector("#setup-dialog");
  const openButton = document.querySelector("#movement-test-open");
  const dragHandle = dialog.querySelector(":scope > article > header");
  const closeButton = document.querySelector("#movement-test-close");
  const saveButton = document.querySelector("#movement-test-save");
  const fixtureSelect = document.querySelector("#movement-test-fixture");
  const commandPad = document.querySelector("#movement-test-pad");
  const commandPoint = commandPad.querySelector(".movement-test-command-point");
  const limitPad = document.querySelector("#movement-test-limit-pad");
  const limitRange = limitPad.querySelector(".movement-test-limit-range");
  const placementPoint = limitPad.querySelector(".movement-test-placement-point");
  const limitHandles = new Map([...limitPad.querySelectorAll("[data-test-limit]")]
    .map((handle) => [handle.dataset.testLimit, handle]));
  const values = document.querySelector("#movement-test-values");
  const limitValues = document.querySelector("#movement-test-limit-values");
  const status = document.querySelector("#movement-test-status");
  const fields = [...dialog.querySelectorAll("[data-movement-placement]")];
  let fixtures = [];
  let placements = [];
  let selectedFixture;
  let placement;
  let savedPlacement;
  let pan = 127;
  let tilt = 127;
  let commandDragging = false;
  let limitDrag;
  let sendTimer;
  let sendInFlight = false;
  let pendingCommand;
  let dragState;

  openButton.addEventListener("click", open);
  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); dialog.close(); });
  dialog.addEventListener("close", release);
  fixtureSelect.addEventListener("change", () => selectFixture(fixtureSelect.value));
  saveButton.addEventListener("click", persistPlacement);

  dragHandle.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest("button, input, select, a")) return;
    const bounds = dialog.getBoundingClientRect();
    dialog.style.width = `${bounds.width}px`;
    dialog.style.height = `${bounds.height}px`;
    dialog.style.inset = "auto";
    dialog.style.left = `${bounds.left}px`;
    dialog.style.top = `${bounds.top}px`;
    dragState = {
      pointerId: event.pointerId,
      offsetX: event.clientX - bounds.left,
      offsetY: event.clientY - bounds.top,
    };
    dragHandle.setPointerCapture(event.pointerId);
    dragHandle.classList.add("dragging");
  });
  dragHandle.addEventListener("pointermove", (event) => {
    if (!dragState || event.pointerId !== dragState.pointerId) return;
    const minVisibleWidth = Math.min(180, dialog.offsetWidth);
    const headerHeight = dragHandle.offsetHeight;
    const left = clamp(
      event.clientX - dragState.offsetX,
      minVisibleWidth - dialog.offsetWidth,
      window.innerWidth - minVisibleWidth,
    );
    const top = clamp(
      event.clientY - dragState.offsetY,
      0,
      Math.max(0, window.innerHeight - headerHeight),
    );
    dialog.style.left = `${left}px`;
    dialog.style.top = `${top}px`;
  });
  const endDrag = (event) => {
    if (!dragState || event.pointerId !== dragState.pointerId) return;
    dragHandle.releasePointerCapture(event.pointerId);
    dragHandle.classList.remove("dragging");
    dragState = undefined;
  };
  dragHandle.addEventListener("pointerup", endDrag);
  dragHandle.addEventListener("pointercancel", endDrag);

  fields.forEach((field) => {
    field.addEventListener("input", () => {
      if (!placement) return;
      setPath(placement, field.dataset.movementPlacement, field.type === "checkbox"
        ? field.checked
        : field.tagName === "SELECT"
          ? field.value
          : Number(field.value));
      onPlacementPreview(placement);
      renderLimits();
    });
  });

  commandPad.addEventListener("pointerdown", (event) => {
    commandDragging = true;
    commandPad.setPointerCapture(event.pointerId);
    updateCommand(event, true);
  });
  commandPad.addEventListener("pointermove", (event) => {
    if (commandDragging) updateCommand(event, true);
  });
  commandPad.addEventListener("pointerup", (event) => {
    if (!commandDragging) return;
    updateCommand(event, true);
    commandDragging = false;
    commandPad.releasePointerCapture(event.pointerId);
    queueCommand(true);
  });
  commandPad.addEventListener("pointercancel", () => { commandDragging = false; });

  limitPad.addEventListener("pointerdown", (event) => {
    const handle = event.target.dataset.testLimit;
    if (!placement || (!handle && event.target !== limitRange)) return;
    const start = svgPoint(limitPad, event);
    limitDrag = handle
      ? { type: "handle", handle }
      : { type: "range", start, limits: placementLimits() };
    limitPad.setPointerCapture(event.pointerId);
    updateLimit(event);
  });
  limitPad.addEventListener("pointermove", (event) => {
    if (limitDrag) updateLimit(event);
  });
  limitPad.addEventListener("pointerup", (event) => {
    if (!limitDrag) return;
    updateLimit(event);
    limitDrag = undefined;
    limitPad.releasePointerCapture(event.pointerId);
  });
  limitPad.addEventListener("pointercancel", () => { limitDrag = undefined; });

  async function open() {
    if (setupDialog?.open) setupDialog.close();
    if (!dialog.open) dialog.show();
    status.value = localText("Chargement…", "Loading…");
    try {
      const rig = await loadRig();
      fixtures = (rig.fixtures || []).filter((fixture) => fixture.fixture_type === "moving_head");
      placements = rig.placements?.fixtures || [];
      fixtureSelect.replaceChildren(...fixtures.map((fixture) =>
        new Option(fixture.label || fixture.fixture_id, fixture.fixture_id)));
      if (!fixtures.length) throw new Error(localText("Aucune lyre active dans le patch DMX.", "No active moving head in the DMX patch."));
      selectFixture(fixtures[0].fixture_id);
      status.value = localText("Test prêt · activez la sortie DMX lorsque nécessaire.", "Test ready · enable DMX output when required.");
    } catch (error) {
      status.value = error.message;
    }
  }

  function selectFixture(fixtureId) {
    selectedFixture = fixtures.find((fixture) => fixture.fixture_id === fixtureId);
    const source = placements.find((item) => item.fixture_id === fixtureId);
    if (!selectedFixture || !source) return;
    fixtureSelect.value = fixtureId;
    placement = structuredClone(source);
    savedPlacement = structuredClone(source);
    pan = clamp(Math.round(placement.pan_center ?? 127), 0, MAX_DMX);
    tilt = clamp(Math.round(placement.tilt_center ?? 127), 0, MAX_DMX);
    refreshFields();
    render();
    onPlacementPreview(placement);
    queueCommand(true);
  }

  function refreshFields() {
    fields.forEach((field) => {
      const value = getPath(placement, field.dataset.movementPlacement);
      if (field.type === "checkbox") field.checked = Boolean(value);
      else field.value = String(value ?? 0);
    });
  }

  function updateCommand(event, transmit) {
    const point = svgPoint(commandPad, event);
    pan = clamp(Math.round(point.x), 0, MAX_DMX);
    tilt = clamp(Math.round(MAX_DMX - point.y), 0, MAX_DMX);
    render();
    onTestPreview({ fixtureId: selectedFixture.fixture_id, pan, tilt });
    if (transmit) queueCommand(false);
  }

  function updateLimit(event) {
    const point = svgPoint(limitPad, event);
    const nextPan = clamp(Math.round(point.x), 0, MAX_DMX);
    const nextTilt = clamp(Math.round(MAX_DMX - point.y), 0, MAX_DMX);
    const limits = placementLimits();
    if (limitDrag.type === "handle") {
      if (limitDrag.handle.includes("w")) placement.pan_limit_min = Math.min(nextPan, limits.panMax - MIN_LIMIT_SPAN);
      else placement.pan_limit_max = Math.max(nextPan, limits.panMin + MIN_LIMIT_SPAN);
      if (limitDrag.handle.includes("n")) placement.tilt_limit_max = Math.max(nextTilt, limits.tiltMin + MIN_LIMIT_SPAN);
      else placement.tilt_limit_min = Math.min(nextTilt, limits.tiltMax - MIN_LIMIT_SPAN);
    } else {
      const startTilt = Math.round(MAX_DMX - limitDrag.start.y);
      const deltaPan = nextPan - Math.round(limitDrag.start.x);
      const deltaTilt = nextTilt - startTilt;
      const width = limitDrag.limits.panMax - limitDrag.limits.panMin;
      const height = limitDrag.limits.tiltMax - limitDrag.limits.tiltMin;
      const panMin = clamp(limitDrag.limits.panMin + deltaPan, 0, MAX_DMX - width);
      const tiltMin = clamp(limitDrag.limits.tiltMin + deltaTilt, 0, MAX_DMX - height);
      placement.pan_limit_min = panMin;
      placement.pan_limit_max = panMin + width;
      placement.tilt_limit_min = tiltMin;
      placement.tilt_limit_max = tiltMin + height;
    }
    renderLimits();
    onPlacementPreview(placement);
    onTestPreview({ fixtureId: selectedFixture.fixture_id, pan, tilt });
  }

  function render() {
    setPoint(commandPoint, pan, MAX_DMX - tilt);
    values.value = `PAN ${pan} · TILT ${tilt} · DIMMER 100 %`;
    renderLimits();
  }

  function renderLimits() {
    if (!placement) return;
    const limits = placementLimits();
    const top = MAX_DMX - limits.tiltMax;
    const bottom = MAX_DMX - limits.tiltMin;
    limitRange.setAttribute("x", limits.panMin);
    limitRange.setAttribute("y", top);
    limitRange.setAttribute("width", limits.panMax - limits.panMin);
    limitRange.setAttribute("height", bottom - top);
    setPoint(limitHandles.get("nw"), limits.panMin, top);
    setPoint(limitHandles.get("ne"), limits.panMax, top);
    setPoint(limitHandles.get("sw"), limits.panMin, bottom);
    setPoint(limitHandles.get("se"), limits.panMax, bottom);
    setPoint(placementPoint, pan, MAX_DMX - tilt);
    limitValues.value = `PAN ${limits.panMin}–${limits.panMax} · TILT ${limits.tiltMin}–${limits.tiltMax}`;
  }

  function placementLimits() {
    return {
      panMin: Math.round(placement.pan_limit_min ?? 0),
      panMax: Math.round(placement.pan_limit_max ?? MAX_DMX),
      tiltMin: Math.round(placement.tilt_limit_min ?? 0),
      tiltMax: Math.round(placement.tilt_limit_max ?? MAX_DMX),
    };
  }

  function queueCommand(immediate) {
    if (!selectedFixture) return;
    pendingCommand = { entry_id: selectedFixture.fixture_id, pan, tilt };
    if (sendTimer) return;
    const delay = immediate ? 0 : 33;
    sendTimer = window.setTimeout(flushCommand, delay);
  }

  async function flushCommand() {
    sendTimer = undefined;
    if (sendInFlight || !pendingCommand) return queueCommand(false);
    const command = pendingCommand;
    pendingCommand = undefined;
    sendInFlight = true;
    try {
      const result = await sendTest(command);
      status.value = result.dmx_connected
        ? localText("Commande envoyée à la vue 3D et à l’interface DMX.", "Command sent to the 3D view and DMX interface.")
        : localText("Vue 3D active · interface DMX non connectée.", "3D view active · DMX interface disconnected.");
    } catch (error) {
      status.value = error.message;
    } finally {
      sendInFlight = false;
      if (pendingCommand) queueCommand(false);
    }
  }

  async function persistPlacement() {
    if (!placement) return;
    try {
      placement = await savePlacement(placement);
      savedPlacement = structuredClone(placement);
      const index = placements.findIndex((item) => item.fixture_id === placement.fixture_id);
      if (index >= 0) placements[index] = structuredClone(placement);
      onPlacementPreview(placement);
      status.value = localText("Paramètres de placement sauvegardés.", "Placement settings saved.");
    } catch (error) {
      status.value = error.message;
    }
  }

  async function release() {
    if (sendTimer) window.clearTimeout(sendTimer);
    sendTimer = undefined;
    pendingCommand = undefined;
    if (savedPlacement) onPlacementPreview(savedPlacement);
    onTestEnd();
    try { await stopTest(); } catch (error) { console.warn(error); }
  }
}

function svgPoint(svg, event) {
  const point = svg.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  return point.matrixTransform(svg.getScreenCTM().inverse());
}

function setPoint(element, x, y) {
  element.setAttribute("cx", x);
  element.setAttribute("cy", y);
}

function getPath(object, path) {
  return path.split(".").reduce((value, part) => value?.[part], object);
}

function setPath(object, path, value) {
  const parts = path.split(".");
  const key = parts.pop();
  const target = parts.reduce((current, part) => current[part], object);
  target[key] = value;
}

function clamp(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value));
}
