const MAX_DMX = 255;
const MIN_SPAN = 1;

export function setupPanTiltLimits({ onChange, onPreview, onPreviewEnd }) {
  const svg = document.querySelector("#pan-tilt-limit-editor");
  const range = svg.querySelector(".limit-range");
  const handles = new Map(
    [...svg.querySelectorAll("[data-limit-handle]")]
      .map((handle) => [handle.dataset.limitHandle, handle]),
  );
  const point = svg.querySelector(".limit-test-point");
  const positionLabel = svg.querySelector(".limit-position-label");
  const positionLabelBox = positionLabel.querySelector("rect");
  const positionLabelText = positionLabel.querySelector("text");
  const values = document.querySelector("#pan-tilt-limit-values");
  const applyAll = document.querySelector("#pan-tilt-apply-all");
  let placement;
  let placementId;
  let testPan = 127;
  let testTilt = 127;
  let drag;

  svg.addEventListener("pointerdown", (event) => {
    if (!placement) return;
    const handle = event.target.dataset.limitHandle;
    if (handle) drag = { type: "handle", handle };
    else if (event.target === point) drag = { type: "point" };
    else if (event.target === range) {
      const position = svgPoint(svg, event);
      drag = {
        type: "range",
        start: position,
        limits: limitsFromPlacement(placement),
      };
    } else return;
    svg.setPointerCapture(event.pointerId);
    if (drag.type === "point") positionLabel.removeAttribute("hidden");
    updateDrag(event);
  });
  svg.addEventListener("pointermove", (event) => {
    if (drag) updateDrag(event);
  });
  svg.addEventListener("pointerup", async (event) => {
    if (!drag) return;
    const changedLimits = drag.type !== "point";
    updateDrag(event);
    drag = undefined;
    positionLabel.setAttribute("hidden", "");
    svg.releasePointerCapture(event.pointerId);
    onPreviewEnd();
    if (changedLimits) await onChange(
      limitsFromPlacement(placement),
      applyAll.checked,
    );
  });
  svg.addEventListener("pointercancel", () => {
    if (!drag) return;
    drag = undefined;
    positionLabel.setAttribute("hidden", "");
    onPreviewEnd();
  });
  applyAll.addEventListener("change", async () => {
    if (!placement || !applyAll.checked) return;
    await onChange(limitsFromPlacement(placement), true);
  });

  function setPlacement(nextPlacement) {
    placement = nextPlacement;
    if (!placement) return;
    const limits = limitsFromPlacement(placement);
    if (placement.fixture_id !== placementId) {
      placementId = placement.fixture_id;
      testPan = Math.round(placement.pan_center ?? 127);
      testTilt = Math.round(placement.tilt_center ?? 127);
    }
    testPan = clamp(testPan, limits.panMin, limits.panMax);
    testTilt = clamp(testTilt, limits.tiltMin, limits.tiltMax);
    render();
  }

  function previewCenter() {
    if (!placement) return;
    const limits = limitsFromPlacement(placement);
    testPan = clamp(
      Math.round(placement.pan_center ?? 127),
      limits.panMin,
      limits.panMax,
    );
    testTilt = clamp(
      Math.round(placement.tilt_center ?? 127),
      limits.tiltMin,
      limits.tiltMax,
    );
    render();
  }

  function setCurrentPosition(pan, tilt) {
    if (!placement || drag) return;
    const limits = limitsFromPlacement(placement);
    const nextPan = clamp(Math.round(pan), limits.panMin, limits.panMax);
    const nextTilt = clamp(Math.round(tilt), limits.tiltMin, limits.tiltMax);
    if (nextPan === testPan && nextTilt === testTilt) return;
    testPan = nextPan;
    testTilt = nextTilt;
    render();
  }

  function updateDrag(event) {
    const position = svgPoint(svg, event);
    const pan = clamp(Math.round(position.x), 0, MAX_DMX);
    const tilt = clamp(Math.round(MAX_DMX - position.y), 0, MAX_DMX);
    const limits = limitsFromPlacement(placement);
    if (drag.type === "point") {
      testPan = clamp(pan, limits.panMin, limits.panMax);
      testTilt = clamp(tilt, limits.tiltMin, limits.tiltMax);
      onPreview(testPan, testTilt);
    } else if (drag.type === "handle") {
      if (drag.handle.includes("w")) {
        placement.pan_limit_min = Math.min(pan, limits.panMax - MIN_SPAN);
      } else {
        placement.pan_limit_max = Math.max(pan, limits.panMin + MIN_SPAN);
      }
      if (drag.handle.includes("n")) {
        placement.tilt_limit_max = Math.max(tilt, limits.tiltMin + MIN_SPAN);
      } else {
        placement.tilt_limit_min = Math.min(tilt, limits.tiltMax - MIN_SPAN);
      }
      constrainTestPoint();
    } else {
      const deltaPan = pan - Math.round(drag.start.x);
      const startTilt = Math.round(MAX_DMX - drag.start.y);
      const deltaTilt = tilt - startTilt;
      const width = drag.limits.panMax - drag.limits.panMin;
      const height = drag.limits.tiltMax - drag.limits.tiltMin;
      const panMin = clamp(
        drag.limits.panMin + deltaPan,
        0,
        MAX_DMX - width,
      );
      const tiltMin = clamp(
        drag.limits.tiltMin + deltaTilt,
        0,
        MAX_DMX - height,
      );
      placement.pan_limit_min = panMin;
      placement.pan_limit_max = panMin + width;
      placement.tilt_limit_min = tiltMin;
      placement.tilt_limit_max = tiltMin + height;
      constrainTestPoint();
    }
    render();
  }

  function constrainTestPoint() {
    const limits = limitsFromPlacement(placement);
    testPan = clamp(testPan, limits.panMin, limits.panMax);
    testTilt = clamp(testTilt, limits.tiltMin, limits.tiltMax);
    onPreview(testPan, testTilt);
  }

  function render() {
    const limits = limitsFromPlacement(placement);
    const top = MAX_DMX - limits.tiltMax;
    const bottom = MAX_DMX - limits.tiltMin;
    range.setAttribute("x", limits.panMin);
    range.setAttribute("y", top);
    range.setAttribute("width", limits.panMax - limits.panMin);
    range.setAttribute("height", bottom - top);
    setPoint(handles.get("nw"), limits.panMin, top);
    setPoint(handles.get("ne"), limits.panMax, top);
    setPoint(handles.get("sw"), limits.panMin, bottom);
    setPoint(handles.get("se"), limits.panMax, bottom);
    setPoint(point, testPan, MAX_DMX - testTilt);
    renderPositionLabel();
    values.value = `PAN ${limits.panMin}–${limits.panMax} · TILT ${limits.tiltMin}–${limits.tiltMax}`;
  }

  function renderPositionLabel() {
    const labelY = Math.max(7, MAX_DMX - testTilt - 19);
    const text = `PAN ${testPan} · TILT ${testTilt}`;
    const width = Math.max(90, text.length * 5.8);
    const labelX = clamp(testPan, width / 2 + 2, MAX_DMX - width / 2 - 2);
    positionLabelText.textContent = text;
    positionLabelText.setAttribute("x", labelX);
    positionLabelText.setAttribute("y", labelY);
    positionLabelBox.setAttribute("x", labelX - width / 2);
    positionLabelBox.setAttribute("y", labelY - 8);
    positionLabelBox.setAttribute("width", width);
    positionLabelBox.setAttribute("height", 16);
  }

  return { setPlacement, previewCenter, setCurrentPosition };
}

function limitsFromPlacement(placement) {
  return {
    panMin: Math.round(placement.pan_limit_min ?? 0),
    panMax: Math.round(placement.pan_limit_max ?? MAX_DMX),
    tiltMin: Math.round(placement.tilt_limit_min ?? 0),
    tiltMax: Math.round(placement.tilt_limit_max ?? MAX_DMX),
  };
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

function clamp(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value));
}
