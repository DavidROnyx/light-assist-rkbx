import { t } from "./i18n.js?v=20260802-41";
import { setupPanTiltLimits } from "./pan-tilt-limits.js?v=20260725-4";

export function setupPlacementUi({
  placements,
  onSelect,
  onChange,
  onPreview,
  onMode,
  onEditMode,
  onLoadProfile,
  onSaveProfile,
  onAddTruss,
  onRemoveTruss,
  onAddDjStand,
  onRemoveDjStand,
  onMovementPreview,
  onMovementPreviewEnd,
  onBeginAction,
  onEndAction,
  fixtureType,
  fixtureLabel,
}) {
  const panel = document.querySelector("#placement-panel");
  const workspace = document.querySelector(".workspace");
  const select = document.querySelector("#fixture-select");
  const fields = [...panel.querySelectorAll("[data-placement]")];
  const status = document.querySelector("#placement-status");
  const modes = [...panel.querySelectorAll("[data-gizmo]")];
  const profileFile = document.querySelector("#placement-profile-file");
  const movingHeadParameters = document.querySelector("#moving-head-parameters");
  const mirrorballParameters = document.querySelector("#mirrorball-parameters");
  const strobeParameters = document.querySelector("#strobe-parameters");
  const trussParameters = document.querySelector("#truss-parameters");
  const beamProperties = panel.querySelector(".beam-properties");
  const prismProperties = [...panel.querySelectorAll(".prism-property")];
  const removeTruss = document.querySelector("#truss-remove");
  const removeDjStand = document.querySelector("#dj-stand-remove");
  const rotationWarning = document.querySelector("#rotation-warning");
  let selected;
  let activeMode = "translate";
  const panTiltLimits = setupPanTiltLimits({
    onPreview: (pan, tilt) => {
      if (fixtureType(selected?.fixture_id) === "moving_head") {
        onMovementPreview(selected.fixture_id, pan, tilt);
      }
    },
    onPreviewEnd: () => {
      if (fixtureType(selected?.fixture_id) === "moving_head") {
        onMovementPreviewEnd(selected.fixture_id);
      }
    },
    onChange: persistMovementLimits,
  });

  document.querySelector("#placement-panel-hide").addEventListener("click", () => {
    workspace.classList.add("panel-hidden");
    onEditMode(false, selected?.fixture_id, activeMode);
    window.dispatchEvent(new Event("resize"));
  });
  document.querySelector("#placement-panel-show").addEventListener("click", () => {
    workspace.classList.remove("panel-hidden");
    onEditMode(true, selected?.fixture_id, activeMode);
    window.dispatchEvent(new Event("resize"));
  });

  fields
    .filter((field) =>
      field.dataset.placement.startsWith("mounting_rotation.")
      || field.dataset.placement.startsWith("beam_orientation."))
    .forEach(addAngleStepper);

  function populateFixtureSelect() {
    const ordered = [...placements].sort((left, right) =>
      fixtureLabel(left.fixture_id).localeCompare(
        fixtureLabel(right.fixture_id),
        undefined,
        { numeric: true, sensitivity: "base" },
      ));
    const visible = ordered.filter((placement) => !placement.hidden);
    const hidden = ordered.filter((placement) => placement.hidden);
    const nodes = visible.map((placement) =>
      new Option(fixtureLabel(placement.fixture_id), placement.fixture_id));
    if (hidden.length) {
      const hiddenGroup = document.createElement("optgroup");
      hiddenGroup.label = "Hidden";
      hiddenGroup.className = "fixture-hidden-group";
      hiddenGroup.append(...hidden.map((placement) => {
        const option = new Option(
          fixtureLabel(placement.fixture_id),
          placement.fixture_id,
        );
        option.className = "fixture-hidden-option";
        return option;
      }));
      nodes.push(hiddenGroup);
    }
    select.replaceChildren(...nodes);
  }

  populateFixtureSelect();

  function selectFixture(fixtureId) {
    selected = placements.find((item) => item.fixture_id === fixtureId);
    if (!selected) return;
    const type = fixtureType(fixtureId);
    select.value = fixtureId;
    movingHeadParameters.hidden = type !== "moving_head";
    prismProperties.forEach((property) => {
      property.hidden = type !== "moving_head";
    });
    mirrorballParameters.hidden = type !== "mirrorball";
    strobeParameters.hidden = type !== "strobe";
    const isTruss = type === "truss";
    const isDjStand = type === "dj_stand";
    const hasBeam = !isTruss && !isDjStand && type !== "strobe";
    removeTruss.hidden = !isTruss;
    removeDjStand.hidden = !isDjStand;
    trussParameters.hidden = !isTruss;
    beamProperties.hidden = !hasBeam;
    panTiltLimits.setPlacement(type === "moving_head" ? selected : undefined);
    refreshFields();
    onSelect(fixtureId, activeMode);
  }

  function refreshFields() {
    if (!selected) return;
    fields.forEach((field) => {
      const value = getPath(selected, field.dataset.placement);
      if (field.type === "checkbox") {
        field.checked = value;
        const output = field.closest(".edit-switch")?.querySelector("output");
        if (output) output.value = value ? "ON" : "OFF";
      }
      else if (field.dataset.placement.startsWith("position.")) {
        field.value = Number(value).toFixed(1);
      } else {
        field.value = String(Math.round(Number(value)));
      }
      refreshRangeOutput(field);
    });
    refreshRotationWarning();
  }

  function refreshRotationWarning() {
    if (!selected) return;
    const order = selected.mounting_rotation_order ?? "XYZ";
    const middleAxis = order[1].toLowerCase();
    const middleAngle = Number(selected.mounting_rotation[middleAxis]);
    const distance = Math.abs(Math.abs(middleAngle) % 180 - 90);
    rotationWarning.hidden = distance > 0.5;
    rotationWarning.textContent = rotationWarning.hidden
      ? ""
      : t("eulerLock", { first: order[0], last: order[2] });
  }

  async function persistField(field) {
    if (!selected) return;
    const value = field.type === "checkbox"
      ? field.checked
      : field.dataset.placement === "mounting_rotation_order"
        ? field.value
      : field.dataset.placement.startsWith("position.")
        ? Number(field.value)
        : Math.round(Number(field.value));
    if (isPrismSetting(field)) {
      const targets = placements.filter((item) =>
        fixtureType(item.fixture_id) === "moving_head");
      try {
        for (const target of targets) {
          setPath(target, field.dataset.placement, value);
          const saved = await onChange(target);
          const index = placements.findIndex(
            (item) => item.fixture_id === saved.fixture_id,
          );
          placements[index] = saved;
        }
        selected = placements.find(
          (item) => item.fixture_id === selected.fixture_id,
        );
        refreshFields();
        status.textContent = t("placementSaved");
      } catch (error) {
        status.textContent = error.message;
      }
      return;
    }
    setPath(selected, field.dataset.placement, value);
    if (field.type === "checkbox") {
      const output = field.closest(".edit-switch")?.querySelector("output");
      if (output) output.value = value ? "ON" : "OFF";
    }
    try {
      selected = await onChange(selected);
      const index = placements.findIndex((item) => item.fixture_id === selected.fixture_id);
      placements[index] = selected;
      if (field.dataset.placement === "hidden") {
        populateFixtureSelect();
        select.value = selected.fixture_id;
      }
      onSelect(selected.fixture_id, activeMode);
      if (field.dataset.placement === "pan_center"
        || field.dataset.placement === "tilt_center") {
        panTiltLimits.previewCenter();
      }
      status.textContent = t("placementSaved");
    } catch (error) {
      status.textContent = error.message;
    }
  }

  async function persistMovementLimits(limits, applyToAll) {
    if (!selected) return;
    const targets = applyToAll
      ? placements.filter((placement) =>
        fixtureType(placement.fixture_id) === "moving_head")
      : [selected];
    try {
      await onBeginAction();
      for (const target of targets) {
        Object.assign(target, {
          pan_limit_min: limits.panMin,
          pan_limit_max: limits.panMax,
          tilt_limit_min: limits.tiltMin,
          tilt_limit_max: limits.tiltMax,
        });
        const saved = await onChange(target);
        const index = placements.findIndex(
          (placement) => placement.fixture_id === saved.fixture_id,
        );
        placements[index] = saved;
      }
      selected = placements.find(
        (placement) => placement.fixture_id === selected.fixture_id,
      );
      panTiltLimits.setPlacement(selected);
      status.textContent = t("placementSaved");
    } catch (error) {
      status.textContent = error.message;
    } finally {
      await onEndAction();
    }
  }

  select.addEventListener("change", () => selectFixture(select.value));
  fields.forEach((field) => field.addEventListener("change", () => persistField(field)));
  fields.filter((field) =>
    field.type === "range" || isPrismSetting(field)).forEach((field) => {
    field.addEventListener("input", () => {
      if (!selected) return;
      const value = Math.round(Number(field.value));
      const targets = isPrismSetting(field)
        ? placements.filter((item) =>
          fixtureType(item.fixture_id) === "moving_head")
        : [selected];
      targets.forEach((target) => {
        setPath(target, field.dataset.placement, value);
        onPreview(target);
      });
      refreshRangeOutput(field);
    });
  });
  modes.forEach((button) => button.addEventListener("click", () => {
    activeMode = button.dataset.gizmo;
    modes.forEach((item) => item.classList.toggle("active", item === button));
    if (selected) onMode(selected.fixture_id, activeMode);
  }));
  document.querySelector("#placement-profile-load").addEventListener("click", () => {
    profileFile.value = "";
    profileFile.click();
  });
  document.querySelector("#truss-add").addEventListener("click", async () => {
    try {
      const { profile, fixtureId } = await onAddTruss();
      replacePlacements(profile.fixtures);
      selectFixture(fixtureId);
      status.textContent = t("placementSaved");
    } catch (error) {
      status.textContent = error.message;
    }
  });
  document.querySelector("#dj-stand-add").addEventListener("click", async () => {
    try {
      const { profile, fixtureId } = await onAddDjStand();
      replacePlacements(profile.fixtures);
      selectFixture(fixtureId);
      status.textContent = t("placementSaved");
    } catch (error) {
      status.textContent = error.message;
    }
  });
  removeTruss.addEventListener("click", async () => {
    if (!selected?.fixture_id.startsWith("truss-")) return;
    try {
      const profile = await onRemoveTruss(selected.fixture_id);
      replacePlacements(profile.fixtures);
      status.textContent = t("trussRemoved");
    } catch (error) {
      status.textContent = error.message;
    }
  });
  removeDjStand.addEventListener("click", async () => {
    if (!selected?.fixture_id.startsWith("dj-stand-")) return;
    try {
      const profile = await onRemoveDjStand(selected.fixture_id);
      replacePlacements(profile.fixtures);
      status.textContent = t("djStandRemoved");
    } catch (error) {
      status.textContent = error.message;
    }
  });
  profileFile.addEventListener("change", async () => {
    const [file] = profileFile.files;
    if (!file) return;
    try {
      const profile = JSON.parse(await file.text());
      const loaded = await onLoadProfile(profile);
      status.textContent = t("fixturesLoaded", { count: loaded.fixtures.length });
    } catch (error) {
      status.textContent = t("loadFailed", { error: error.message });
    }
  });
  document.querySelector("#placement-profile-save").addEventListener("click", async () => {
    try {
      const profile = await onSaveProfile();
      await saveProfileAs(profile);
      status.textContent = t("profileSaved");
    } catch (error) {
      if (error.name === "AbortError") {
        status.textContent = t("saveCancelled");
        return;
      }
      status.textContent = t("saveFailed", { error: error.message });
    }
  });
  window.addEventListener("keydown", (event) => {
    if (event.target instanceof HTMLInputElement || event.target instanceof HTMLSelectElement) return;
    const mode = { g: "translate", r: "mounting" }[event.key.toLowerCase()];
    if (mode && selected) {
      activeMode = mode;
      modes.find((button) => button.dataset.gizmo === mode)?.click();
    } else if (event.key === "Escape") {
      selected = undefined;
      onSelect(undefined, activeMode, false);
    }
  });

  modes[0].classList.add("active");
  window.addEventListener("languagechange", refreshRotationWarning);
  if (placements.length) {
    selectFixture(placements[0].fixture_id);
    onEditMode(
      !workspace.classList.contains("panel-hidden"),
      selected?.fixture_id,
      activeMode,
    );
  }
  function replacePlacements(nextPlacements) {
    placements.splice(0, placements.length, ...nextPlacements);
    populateFixtureSelect();
    if (placements.length) selectFixture(placements[0].fixture_id);
  }

  function updatePlacement(nextPlacement) {
    const index = placements.findIndex((item) => item.fixture_id === nextPlacement.fixture_id);
    if (index < 0) return;
    placements[index] = nextPlacement;
    if (selected?.fixture_id === nextPlacement.fixture_id) {
      selected = nextPlacement;
      refreshFields();
      panTiltLimits.setPlacement(selected);
    }
  }

  return {
    selectFixture,
    refreshFields,
    replacePlacements,
    updatePlacement,
    updateMovementPosition: (fixtureId, pan, tilt) => {
      if (selected?.fixture_id === fixtureId) {
        panTiltLimits.setCurrentPosition(pan, tilt);
      }
    },
    current: () => selected,
  };
}

function refreshRangeOutput(field) {
  if (field.type !== "range") return;
  const output = field.parentElement?.querySelector("output");
  if (!output) return;
  output.value = field.dataset.placement === "prism_ray_step"
    ? `1/${field.value}`
    : `${field.value} %`;
}

function isPrismSetting(field) {
  return field.dataset.placement === "prism_intensity"
    || field.dataset.placement === "prism_ray_step";
}

async function saveProfileAs(profile) {
  if (!window.showSaveFilePicker) {
    throw new Error(
      t("saveAsUnavailable"),
    );
  }
  const handle = await window.showSaveFilePicker({
    suggestedName: "placement-scene.json",
    types: [{
      description: t("placementProfile"),
      accept: { "application/json": [".json"] },
    }],
  });
  const writable = await handle.createWritable();
  await writable.write(`${JSON.stringify(profile, null, 2)}\n`);
  await writable.close();
}

export function placementFromFixture(placement, fixture) {
  return {
    ...placement,
    position: vectorFromObject(fixture.root.position),
    mounting_rotation: degreesFromEuler(fixture.mounting.rotation),
    mounting_rotation_order: fixture.mounting.rotation.order,
    beam_orientation: degreesFromEuler(fixture.beamOrientation.rotation),
  };
}

function vectorFromObject(vector) {
  return { x: roundOne(vector.x), y: roundOne(vector.y), z: roundOne(vector.z) };
}

function degreesFromEuler(rotation) {
  const factor = 180 / Math.PI;
  return {
    x: Math.round(rotation.x * factor),
    y: Math.round(rotation.y * factor),
    z: Math.round(rotation.z * factor),
  };
}

function roundOne(value) {
  return Math.round((value + Number.EPSILON) * 10) / 10;
}

function addAngleStepper(input) {
  const stepper = document.createElement("span");
  stepper.className = "angle-stepper";
  const decrement = angleButton("−", -45, input);
  const increment = angleButton("+", 45, input);
  input.replaceWith(stepper);
  stepper.append(decrement, input, increment);
}

function angleButton(label, delta, input) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.title = `${delta > 0 ? "+" : "−"}45°`;
  button.addEventListener("click", () => {
    const minimum = Number(input.min || -360);
    const maximum = Number(input.max || 360);
    const value = Math.min(maximum, Math.max(minimum, Number(input.value) + delta));
    input.value = value.toFixed(1);
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  return button;
}

function getPath(object, path) {
  return path.split(".").reduce((value, key) => value[key], object);
}

function setPath(object, path, value) {
  const keys = path.split(".");
  const final = keys.pop();
  const target = keys.reduce((item, key) => item[key], object);
  target[final] = value;
}
