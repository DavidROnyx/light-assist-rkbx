const SVG_NS = "http://www.w3.org/2000/svg";

export function setupPlacement2d({
  placements,
  onSelect,
  onPreview,
  onCommit,
  onBeginAction,
  onEndAction,
  fixtureType,
  fixtureLabel,
}) {
  const windowElement = document.querySelector("#placement-2d-window");
  const viewport = document.querySelector(".viewport-wrap");
  const workspace = document.querySelector(".workspace");
  const checkbox = document.querySelector("#placement-2d-enabled");
  const state = document.querySelector("#placement-2d-state");
  const snapEnabled = document.querySelector("#placement-snap-enabled");
  const snapStep = document.querySelector("#placement-snap-step");
  const views = [...document.querySelectorAll("[data-placement-view]")];
  const baseViewBoxes = new Map(views.map((svg) => {
    const box = svg.viewBox.baseVal;
    return [svg, { x: box.x, y: box.y, width: box.width, height: box.height }];
  }));
  let selectedId = placements[0]?.fixture_id;
  let selectedIds = new Set(selectedId ? [selectedId] : []);
  let drag;
  let marquee;

  const alignWindow = () => {
    const bounds = viewport.getBoundingClientRect();
    windowElement.style.left = `${bounds.left}px`;
    windowElement.style.top = `${bounds.top}px`;
    windowElement.style.width = `${bounds.width}px`;
    windowElement.style.height = `${bounds.height}px`;
  };
  new ResizeObserver(alignWindow).observe(viewport);
  new ResizeObserver(() => {
    if (!windowElement.hidden) render();
  }).observe(windowElement);
  new MutationObserver(alignWindow).observe(workspace, {
    attributes: true,
    attributeFilter: ["class"],
  });
  window.addEventListener("resize", alignWindow);

  checkbox.addEventListener("change", () => {
    state.value = checkbox.checked ? "ON" : "OFF";
    setVisible(checkbox.checked);
  });
  snapEnabled.addEventListener("change", render);
  snapStep.addEventListener("change", render);
  document.querySelector("#placement-2d-close").addEventListener("click", () => {
    checkbox.checked = false;
    state.value = "OFF";
    setVisible(false);
  });

  views.forEach((svg) => {
    svg.addEventListener("pointerdown", (event) => {
      const fixtureId = event.target.dataset.fixtureId;
      const additive = event.shiftKey || event.ctrlKey || event.metaKey;
      if (!fixtureId) {
        const start = svgPoint(svg, event);
        marquee = {
          svg,
          view: svg.dataset.placementView,
          start,
          current: start,
          initialSelection: additive ? new Set(selectedIds) : new Set(),
        };
        svg.setPointerCapture(event.pointerId);
        if (!additive) selectedIds.clear();
        render();
        return;
      }
      const nextSelection = new Set(selectedIds);
      if (additive) {
        if (nextSelection.has(fixtureId)) nextSelection.delete(fixtureId);
        else nextSelection.add(fixtureId);
      } else if (!nextSelection.has(fixtureId)) {
        nextSelection.clear();
        nextSelection.add(fixtureId);
      }
      selectedId = fixtureId;
      onSelect(fixtureId);
      selectedIds = nextSelection;
      if (selectedIds.has(fixtureId)) {
        drag = {
          fixtureId,
          fixtureIds: [...selectedIds],
          view: svg.dataset.placementView,
          svg,
          start: svgPoint(svg, event),
          initialPositions: new Map(
            placements
              .filter((item) => selectedIds.has(item.fixture_id))
              .map((item) => [item.fixture_id, { ...item.position }]),
          ),
          historyReady: onBeginAction(),
        };
        svg.setPointerCapture(event.pointerId);
      }
      render();
    });
    svg.addEventListener("pointermove", (event) => {
      if (marquee && marquee.svg === svg) {
        marquee.current = svgPoint(svg, event);
        selectedIds = fixturesInsideMarquee(
          placements,
          marquee.view,
          marquee.start,
          marquee.current,
          marquee.initialSelection,
        );
        render();
        return;
      }
      if (!drag || drag.svg !== svg) return;
      const current = svgPoint(svg, event);
      const primaryPosition = drag.initialPositions.get(drag.fixtureId);
      const primaryPoint = project(primaryPosition, drag.view);
      const snappedPrimary = snappedPoint({
        x: primaryPoint.x + current.x - drag.start.x,
        y: primaryPoint.y + current.y - drag.start.y,
      });
      const delta = {
        x: snappedPrimary.x - primaryPoint.x,
        y: snappedPrimary.y - primaryPoint.y,
      };
      drag.fixtureIds.forEach((fixtureId) => {
        const placement = placements.find((item) => item.fixture_id === fixtureId);
        const initialPosition = drag.initialPositions.get(fixtureId);
        if (!placement || !initialPosition) return;
        const initialPoint = project(initialPosition, drag.view);
        applyPoint(placement.position, drag.view, {
          x: roundOne(initialPoint.x + delta.x),
          y: roundOne(initialPoint.y + delta.y),
        });
        onPreview(placement);
      });
      render();
    });
    const finish = async (event) => {
      if (marquee && marquee.svg === svg) {
        const completedSelection = new Set(selectedIds);
        marquee = undefined;
        svg.releasePointerCapture(event.pointerId);
        selectedId = completedSelection.values().next().value;
        if (selectedId) onSelect(selectedId);
        selectedIds = completedSelection;
        render();
        return;
      }
      if (!drag || drag.svg !== svg) return;
      const currentDrag = drag;
      const movedPlacements = placements.filter((item) =>
        currentDrag.fixtureIds.includes(item.fixture_id));
      drag = undefined;
      svg.releasePointerCapture(event.pointerId);
      await currentDrag.historyReady;
      try {
        for (const placement of movedPlacements) await onCommit(placement);
      } finally {
        await onEndAction();
      }
    };
    svg.addEventListener("pointerup", finish);
    svg.addEventListener("pointercancel", finish);
  });

  function setVisible(visible) {
    windowElement.hidden = !visible;
    if (visible) {
      alignWindow();
      render();
    }
  }

  function select(fixtureId) {
    selectedId = fixtureId;
    selectedIds = new Set(fixtureId ? [fixtureId] : []);
    if (!windowElement.hidden) render();
  }

  function render() {
    const step = snapEnabled.checked ? Number(snapStep.value) : 1;
    views.forEach((svg) => {
      fitSideView(svg);
      renderView(
        svg,
        placements,
        selectedIds,
        step,
        fixtureType,
        fixtureLabel,
      );
      if (marquee?.svg === svg) renderMarquee(svg, marquee.start, marquee.current);
    });
  }

  function fitSideView(svg) {
    if (svg.dataset.placementView === "top") return;
    const base = baseViewBoxes.get(svg);
    const rootFontSize = Number.parseFloat(
      getComputedStyle(document.documentElement).fontSize,
    );
    const scale = rootFontSize * 11 / base.height;
    const width = Math.max(base.width, svg.clientWidth / scale);
    const height = Math.max(base.height, svg.clientHeight / scale);
    const centerX = base.x + base.width / 2;
    const centerY = base.y + base.height / 2;
    svg.setAttribute(
      "viewBox",
      `${centerX - width / 2} ${centerY - height / 2} ${width} ${height}`,
    );
  }

  function snappedPoint(point) {
    if (!snapEnabled.checked) return point;
    const step = Number(snapStep.value);
    return {
      x: roundOne(Math.round(point.x / step) * step),
      y: roundOne(Math.round(point.y / step) * step),
    };
  }

  render();
  return { render, select };
}

function renderView(
  svg,
  placements,
  selectedIds,
  gridStep,
  fixtureType,
  fixtureLabel,
) {
  const view = svg.dataset.placementView;
  svg.replaceChildren(createGrid(svg.viewBox.baseVal, gridStep));
  placements.forEach((placement) => {
    const point = project(placement.position, view);
    const type = fixtureType(placement.fixture_id);
    const marker = type === "truss" || type === "dj_stand"
      ? createScenicMarker(placement, point, view, type)
      : document.createElementNS(SVG_NS, "circle");
    if (type !== "truss" && type !== "dj_stand") {
      marker.setAttribute("cx", point.x);
      marker.setAttribute("cy", point.y);
      marker.setAttribute("r", ".22");
    }
    marker.dataset.fixtureId = placement.fixture_id;
    marker.classList.add("placement-fixture", type);
    if (selectedIds.has(placement.fixture_id)) marker.classList.add("selected");
    svg.append(marker);
    const label = document.createElementNS(SVG_NS, "text");
    label.setAttribute("x", point.x);
    label.setAttribute("y", point.y - .34);
    label.classList.add("placement-label");
    label.textContent = fixtureLabel(placement.fixture_id);
    svg.append(label);
  });
}

function fixturesInsideMarquee(placements, view, start, current, initialSelection) {
  const minX = Math.min(start.x, current.x);
  const maxX = Math.max(start.x, current.x);
  const minY = Math.min(start.y, current.y);
  const maxY = Math.max(start.y, current.y);
  const selected = new Set(initialSelection);
  placements.forEach((placement) => {
    const point = project(placement.position, view);
    if (point.x >= minX && point.x <= maxX && point.y >= minY && point.y <= maxY) {
      selected.add(placement.fixture_id);
    }
  });
  return selected;
}

function renderMarquee(svg, start, current) {
  const rectangle = document.createElementNS(SVG_NS, "rect");
  rectangle.setAttribute("x", Math.min(start.x, current.x));
  rectangle.setAttribute("y", Math.min(start.y, current.y));
  rectangle.setAttribute("width", Math.abs(current.x - start.x));
  rectangle.setAttribute("height", Math.abs(current.y - start.y));
  rectangle.classList.add("placement-selection-marquee");
  svg.append(rectangle);
}

function createScenicMarker(placement, point, view, type) {
  if (type === "dj_stand") {
    const marker = document.createElementNS(SVG_NS, "rect");
    const rotation = placement.mounting_rotation ?? { x: 0, y: 0, z: 0 };
    marker.setAttribute("x", point.x - 1.6);
    marker.setAttribute("y", point.y - .36);
    marker.setAttribute("width", "3.2");
    marker.setAttribute("height", ".72");
    marker.setAttribute("rx", ".08");
    const angle = view === "top" ? -rotation.y : view === "front" ? -rotation.z : -rotation.x;
    marker.setAttribute("transform", `rotate(${angle} ${point.x} ${point.y})`);
    return marker;
  }
  const marker = document.createElementNS(SVG_NS, "line");
  const length = placement.beam_length ?? 3;
  const rotation = placement.mounting_rotation ?? { x: 0, y: 0, z: 0 };
  const angleDegrees = view === "top"
    ? -rotation.y
    : view === "front"
      ? -rotation.z
      : -rotation.x;
  const angle = angleDegrees * Math.PI / 180;
  const dx = Math.cos(angle) * length / 2;
  const dy = Math.sin(angle) * length / 2;
  marker.setAttribute("x1", point.x - dx);
  marker.setAttribute("y1", point.y - dy);
  marker.setAttribute("x2", point.x + dx);
  marker.setAttribute("y2", point.y + dy);
  return marker;
}

function createGrid(viewBox, step) {
  const group = document.createElementNS(SVG_NS, "g");
  const startX = Math.ceil(viewBox.x / step) * step;
  const startY = Math.ceil(viewBox.y / step) * step;
  for (let value = startX; value <= viewBox.x + viewBox.width; value += step) {
    group.append(line(value, viewBox.y, value, viewBox.y + viewBox.height, Math.abs(value) < 1e-6, isMinor(value)));
  }
  for (let value = startY; value <= viewBox.y + viewBox.height; value += step) {
    group.append(line(viewBox.x, value, viewBox.x + viewBox.width, value, Math.abs(value) < 1e-6, isMinor(value)));
  }
  return group;
}

function line(x1, y1, x2, y2, axis, minor) {
  const element = document.createElementNS(SVG_NS, "line");
  element.setAttribute("x1", x1);
  element.setAttribute("y1", y1);
  element.setAttribute("x2", x2);
  element.setAttribute("y2", y2);
  element.classList.add(axis ? "placement-axis" : "placement-grid");
  if (!axis && minor) element.classList.add("minor");
  return element;
}

function isMinor(value) {
  return Math.abs(value - Math.round(value)) > 1e-6;
}

function project(position, view) {
  if (view === "top") return { x: position.x, y: -position.z };
  if (view === "front") return { x: position.x, y: -position.y };
  return { x: position.z, y: -position.y };
}

function applyPoint(position, view, point) {
  if (view === "top") {
    position.x = point.x;
    position.z = -point.y;
  } else if (view === "front") {
    position.x = point.x;
    position.y = -point.y;
  } else {
    position.z = point.x;
    position.y = -point.y;
  }
}

function svgPoint(svg, event) {
  const point = svg.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  return point.matrixTransform(svg.getScreenCTM().inverse());
}

function roundOne(value) {
  return Math.round((value + Number.EPSILON) * 10) / 10;
}
