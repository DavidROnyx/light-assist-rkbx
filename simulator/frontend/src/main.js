import { connectDmx, createMovementPreset, disconnectDmx, exportToRekordbox, getAbout, getColourPalettes, getDebugFixtures, getDirectControls, getDmxDimmers, getDmxGobos, getDmxStatus, getDmxUniverses, getFixtureXml, getFrame, getMacroEditorDocument, getMacroGroups, getPlacements, getPreferences, getRekordboxMacroAssignments, getSceneGroupColours, getSceneSourceStatus, getVisualRig, listScenes, loadDefaultRekordboxDatabase, loadPlacements, loadScene, publishRekordboxMacroAssignments, removeSceneGroup, removeSceneMacro, renameSceneGroup, replaceSceneGroupColour, saveAllXmlFiles, saveAllXmlFilesAs, saveColourPalettes, saveDmxDimmers, saveMacroEditorDocument, saveMacroGroups, savePlacement, savePreferences, setSceneSource, toggleDirectControl, uploadSceneDatabase, uploadSceneXmlFiles } from "./api.js?v=20260807-44";
import { setupAboutUi } from "./about-ui.js?v=20260727-4";
import { createPlayback } from "./playback.js?v=20260726-3";
import { setupDmxMonitor } from "./dmx-monitor.js?v=20260730-16";
import { setupDmxDimmer } from "./dmx-dimmer.js?v=20260727-3";
import { setupColorAdjust } from "./color-adjust.js?v=20260730-7";
import { currentLanguage, localText, setupI18n, t } from "./i18n.js?v=20260807-49";
import { populateSceneGroups, renderPhaseButtons, setupUi, updateFrame } from "./ui.js?v=20260731-13";
import { placementFromFixture, setupPlacementUi } from "./placement-ui.js?v=20260804-25";
import { setupSettingsUi } from "./setup-ui.js?v=20260804-41";
import { setupGroupEditor } from "./group-editor.js?v=20260730-6";
import { applyDirectControlVisual, setupDirectControlLive } from "./direct-control-live.js?v=20260807-12";
import { setupMacroEditor } from "./macro-editor.js?v=20260807-31";

let stage;
let fixtures = new Map();
let beams = new Map();
let updateFixtures = () => {};
let updateFixtureMechanics = () => {};
let updateFixtureEditMode = () => {};
let updateBeams = () => {};
let setWallBeamClipping = () => {};
let duration = 1;
let currentFrame;
let sourceFrame;
let logicalSourceFrame;
const directVisualControls = new Map();
let directControlSequence = 0;
const beamsEnabled = true;
let editMode = false;
let selectedFixtureId;
let lastRender = performance.now();
let renderedFrames = 0;
let previousRenderTime = performance.now();
let placementUi;
let placement2d;
let debugUi;
let placementSaveTimer;
let visualDefinitions = [];
let projectFrame = (frame) => frame;
let currentStatus;
let movementReadout;
let macroIsolation = { enabled: false, fixtureId: undefined, editorOpen: false };
let availableScenes = [];
let activeGroupScenes = [];
let activeScenePath;
let phaseLoadRequestId = 0;
let phaseLoadQueue = Promise.resolve();
let isPlaying = false;
let playbackStopped = true;
let playbackSpeed = 1;
const TARGET_RENDER_FPS = 30;
const RENDER_INTERVAL_MS = 1000 / TARGET_RENDER_FPS;
const defaultPreferences = {
  language: "fr", bpm: 120, loop: false, beams: true, walls: false, speed: 1,
  prism_intensity: 100,
  prism_ray_step: 40,
  gobo_ray_diffusion: 35,
  gobo_ray_thickness: 100,
  link_rotate_with_prism: true,
  force_prism_for_mh: false,
  show_xml_button: true,
  show_dmx_button: true,
  show_dmx_dimmer_button: true,
  show_direct_control_panel: false,
  macro_database_path: "",
};
const storedPreferences = {
  ...defaultPreferences,
  ...await getPreferences().catch(() => ({})),
};
setupI18n(storedPreferences.language);
setupAboutUi({ loadAbout: getAbout });
setupColorAdjust({
  loadGroupColours: getSceneGroupColours,
  replaceGroupColour: replaceSceneGroupColour,
  loadPalettes: getColourPalettes,
  savePalettes: saveColourPalettes,
  getGroupScenes: () => activeGroupScenes,
});
setupDmxMonitor({
  loadStatus: getDmxStatus,
  loadUniverses: getDmxUniverses,
  connect: connectDmx,
  disconnect: disconnectDmx,
});
setupDmxDimmer({
  loadLevels: getDmxDimmers,
  saveLevels: saveDmxDimmers,
});
const directControlLive = setupDirectControlLive({ load: getDirectControls, toggle: toggleDirectControl });
setupGroupEditor({
  loadAssignments: getRekordboxMacroAssignments,
  publishAssignments: publishRekordboxMacroAssignments,
  getGroupScenes: () => activeGroupScenes,
});
setupMacroEditor({
  listFixtures: getDebugFixtures,
  loadDocument: getMacroEditorDocument,
  saveDocument: saveMacroEditorDocument,
  loadGroups: getMacroGroups,
  saveGroups: saveMacroGroups,
  createMovementPreset,
  loadPalette: getColourPalettes,
  loadMacroPalette: async () => {
    const data = await getSceneGroupColours(ui.select.value);
    const counts = new Map();
    (data.usages || []).forEach((usage) => {
      counts.set(
        usage.hex,
        (counts.get(usage.hex) || 0) + Number(usage.occurrences || 0),
      );
    });
    return {
      palette: [...counts].sort((left, right) =>
        right[1] - left[1] || left[0].localeCompare(right[0]))
        .map(([hex]) => hex),
    };
  },
  seek: (time) => onSeek(time),
  onIsolationChange: (next) => {
    macroIsolation = next;
    applyMacroIsolation();
  },
});

function applyMacroIsolation() {
  const isolate = macroIsolation.enabled && macroIsolation.editorOpen;
  fixtures.forEach((fixture, fixtureId) => {
    const normallyVisible = !fixture.placement?.hidden;
    const isEditedFixture = fixtureId === macroIsolation.fixtureId
      || fixture.definition?.source_fixture_id === macroIsolation.fixtureId;
    fixture.root.visible = isolate && fixture.type !== "truss"
      ? isEditedFixture
      : normallyVisible;
  });
}
const ui = setupUi({ onLoadGroup, onPhaseSelect, onPlay, onPause, onStop, onSeek, onBpmChange });
ui.bpm.value = String(storedPreferences.bpm);
ui.loop.checked = storedPreferences.loop;
const storedSpeed = document.querySelector(
  `input[name="speed"][value="${storedPreferences.speed}"]`,
);
if (storedSpeed) storedSpeed.checked = true;
playbackSpeed = storedPreferences.speed;
const persistPreferences = () => {
  savePreferences({
    language: currentLanguage(),
    bpm: Number(ui.bpm.value),
    loop: ui.loop.checked,
    beams: true,
    walls: storedPreferences.walls,
    speed: Number(document.querySelector("input[name=speed]:checked").value),
    prism_intensity: storedPreferences.prism_intensity,
    prism_ray_step: storedPreferences.prism_ray_step,
    gobo_ray_diffusion: storedPreferences.gobo_ray_diffusion,
    gobo_ray_thickness: storedPreferences.gobo_ray_thickness,
    link_rotate_with_prism: storedPreferences.link_rotate_with_prism,
    force_prism_for_mh: storedPreferences.force_prism_for_mh,
    macro_database_path: storedPreferences.macro_database_path,
    show_xml_button: storedPreferences.show_xml_button,
    show_dmx_button: storedPreferences.show_dmx_button,
    show_dmx_dimmer_button: storedPreferences.show_dmx_dimmer_button,
    show_direct_control_panel: storedPreferences.show_direct_control_panel,
  }).catch(() => {});
};
const applyPrismOptions = () => {
  fixtures.forEach((fixture) => {
    if (fixture.type !== "moving_head") return;
    fixture.prismIntensity = storedPreferences.prism_intensity;
    fixture.prismRayStep = storedPreferences.prism_ray_step;
    fixture.goboRayDiffusion = storedPreferences.gobo_ray_diffusion;
    fixture.goboRayThickness = storedPreferences.gobo_ray_thickness;
  });
};
setupSettingsUi({
  preferences: storedPreferences,
  onPrismOptionsChange: (options) => {
    Object.assign(storedPreferences, options);
    applyPrismOptions();
    persistPreferences();
  },
  onMacroDatabasePathChange: (path) => {
    storedPreferences.macro_database_path = path;
    persistPreferences();
  },
});
window.addEventListener("languagechange", persistPreferences);
ui.bpm.addEventListener("change", persistPreferences);
ui.loop.addEventListener("change", persistPreferences);
function applyDisplayPreferences() {
  document.querySelector("#debug-toggle").hidden = !storedPreferences.show_xml_button;
  const dmxMonitorButton = document.querySelector("#dmx-monitor-toggle");
  const dmxDimmerButton = document.querySelector("#dmx-dimmer-open");
  dmxMonitorButton.hidden = !storedPreferences.show_dmx_button;
  dmxDimmerButton.hidden = !storedPreferences.show_dmx_dimmer_button;
  dmxMonitorButton.dataset.displayHidden = String(!storedPreferences.show_dmx_button);
  dmxDimmerButton.dataset.displayHidden = String(!storedPreferences.show_dmx_dimmer_button);
  directControlLive.setVisible(storedPreferences.show_direct_control_panel);
}
window.addEventListener("displaypreferenceschange", (event) => {
  Object.assign(storedPreferences, event.detail);
  applyDisplayPreferences(); persistPreferences();
});
applyDisplayPreferences();
const wallsEnabled = document.querySelector("#walls-enabled");
const wallsState = document.querySelector("#walls-state");
wallsEnabled.checked = storedPreferences.walls;
wallsState.value = wallsEnabled.checked ? "ON" : "OFF";
wallsEnabled.addEventListener("change", () => {
  storedPreferences.walls = wallsEnabled.checked;
  wallsState.value = wallsEnabled.checked ? "ON" : "OFF";
  stage?.setWallsVisible(storedPreferences.walls);
  setWallBeamClipping(storedPreferences.walls);
  persistPreferences();
});
window.addEventListener("directcontrolchange", (event) => {
  const detail = { ...event.detail };
  (detail.deactivated_buttons || []).forEach((button) => {
    directVisualControls.delete(button);
  });
  if (detail.active) {
    detail.activation_sequence = ++directControlSequence;
    directVisualControls.delete(detail.button_num);
    directVisualControls.set(detail.button_num, detail);
  } else {
    directVisualControls.delete(detail.button_num);
  }
  if (sourceFrame) renderFrame(applyDirectControlVisual(sourceFrame, directVisualControls));
});
window.addEventListener("directcontrolsupdated", () => {
  directVisualControls.clear();
  if (sourceFrame) renderFrame(sourceFrame);
});
document.querySelectorAll("input[name=speed]").forEach((input) => {
  input.addEventListener("change", persistPreferences);
});
setupSourcePicker();
setupApplicationMenu();
document.querySelector("#remove-macro").addEventListener("click", removeCurrentMacro);
const setStatus = (key, variables = {}) => {
  currentStatus = { key, variables };
  ui.status.textContent = t(key, variables);
};
window.addEventListener("languagechange", () => {
  if (currentStatus) setStatus(currentStatus.key, currentStatus.variables);
});
const playback = createPlayback({ getBpm: () => Number(ui.bpm.value), onFrame: applyFrame, onConnectionChange: (connected) => { setStatus(connected ? "playbackConnected" : "playbackStopped"); } });

async function initialiseRenderer() {
  const [{ createStage }, fixtureModule, beamModule, placement2dModule, debugModule, rig, goboLibraries] = await Promise.all([
    import("./scene.js?v=20260806-13"),
    import("./fixtures.js?v=20260804-30"),
    import("./beams.js?v=20260806-66"),
    import("./placement-2d.js?v=20260806-10"),
    import("./debug-ui.js?v=20260730-17"),
    getVisualRig(),
    getDmxGobos(),
  ]);
  stage = createStage(document.querySelector("#viewport"));
  stage.setWallsVisible(storedPreferences.walls);
  const profile = rig.placements;
  visualDefinitions = rig.fixtures;
  projectFrame = (frame) => fixtureModule.projectFrame(frame, visualDefinitions);
  if (logicalSourceFrame) sourceFrame = projectFrame(logicalSourceFrame);
  movementReadout = document.querySelector("#movement-position-readout");
  fixtures = fixtureModule.createFixtures(stage.scene, profile.fixtures, visualDefinitions);
  applyMacroIsolation();
  applyPrismOptions();
  beams = beamModule.createBeams(stage.scene, fixtures);
  beamModule.setBeamGoboLibraries(beams, goboLibraries);
  setWallBeamClipping = (enabled) => beamModule.setBeamWallClipping(
    beams,
    stage.wallClippingPlanes,
    enabled,
  );
  setWallBeamClipping(storedPreferences.walls);
  updateFixtures = fixtureModule.updateFixtures;
  updateFixtureMechanics = fixtureModule.updateFixtureMechanics;
  updateFixtureEditMode = fixtureModule.updateFixtureEditMode;
  updateBeams = beamModule.updateBeams;
  debugUi = debugModule.setupDebugUi({
    fixtureIds: physicalDebugFixtures([], visualDefinitions),
    loadXml: (fixtureId) => getFixtureXml(
      visualDefinitions.find((item) => item.fixture_id === fixtureId)
        ?.source_fixture_id || fixtureId,
    ),
    onSelect: (fixtureId) => placementUi?.selectFixture(fixtureId),
    isHidden: (fixtureId) => fixtures.get(fixtureId)?.placement?.hidden,
  });
  if (currentFrame) {
    debugUi.setFixtures(physicalDebugFixtures(
      await getDebugFixtures(),
      visualDefinitions,
    ));
  }
  const selectFixture = (fixtureId, mode = "translate") => {
    if (!fixtureId) {
      selectedFixtureId = undefined;
      stage.clearGizmo();
      stage.showFixtureHelpers(undefined, false);
      return;
    }
    selectedFixtureId = fixtureId;
    if (!fixtureId.startsWith("truss-")) debugUi.selectFixture(fixtureId);
    const fixture = fixtures.get(fixtureId);
    if (!fixture) return;
    placement2d?.select(fixtureId);
    if (!editMode || fixture.placement?.hidden) {
      stage.clearGizmo();
      stage.showFixtureHelpers(undefined, false);
      return;
    }
    const target = mode === "mounting" ? fixture.mounting : fixture.root;
    stage.setGizmo(target, mode === "translate" ? "translate" : "rotate");
    stage.showFixtureHelpers(fixture, true);
  };
  const refreshSelectable = () => stage.setSelectable(
    [...fixtures.values()].map((fixture) => fixture.root),
    (fixtureId) => {
      if (document.querySelector(".application")?.classList.contains("macro-editing")) {
        const logicalFixtureId = visualDefinitions.find((definition) =>
          definition.fixture_id === fixtureId)?.source_fixture_id;
        if (logicalFixtureId) {
          window.dispatchEvent(new CustomEvent("macrofixturepick", {
            detail: { fixtureId: logicalFixtureId },
          }));
        }
        return;
      }
      placementUi.selectFixture(fixtureId);
    },
  );
  const undoHistory = [];
  let undoSnapshotPromise;
  let restoringHistory = false;
  const beginUndoAction = () => {
    if (restoringHistory) return Promise.resolve();
    if (!undoSnapshotPromise) {
      undoSnapshotPromise = getPlacements().then((current) =>
        structuredClone(current));
    }
    return undoSnapshotPromise.then(() => undefined);
  };
  const endUndoAction = async () => {
    if (!undoSnapshotPromise || restoringHistory) return;
    const snapshot = await undoSnapshotPromise;
    undoSnapshotPromise = undefined;
    undoHistory.push(snapshot);
    if (undoHistory.length > 10) undoHistory.shift();
  };
  const runUndoable = async (operation) => {
    const ownsAction = !undoSnapshotPromise;
    if (ownsAction) await beginUndoAction();
    try {
      const result = await operation();
      if (ownsAction) await endUndoAction();
      return result;
    } catch (error) {
      if (ownsAction) undoSnapshotPromise = undefined;
      throw error;
    }
  };
  const applyPlacementProfile = (loaded) => {
    placementUi.replacePlacements(loaded.fixtures);
    const loadedIds = new Set(loaded.fixtures.map(
      (placement) => placement.fixture_id,
    ));
    [...fixtures.entries()]
      .filter(([fixtureId, fixture]) =>
        fixture.type === "truss" && !loadedIds.has(fixtureId))
      .forEach(([fixtureId]) => {
        fixtureModule.removeTrussFixture(fixtures, fixtureId);
        beams.delete(fixtureId);
      });
    loaded.fixtures.forEach((placement) => {
      let fixture = fixtures.get(placement.fixture_id);
      if (!fixture && placement.fixture_id.startsWith("truss-")) {
        fixture = fixtureModule.addTrussFixture(stage.scene, fixtures, placement);
      }
      if (fixture) fixtureModule.applyPlacement(fixture, placement);
    });
    refreshSelectable();
    debugUi?.refreshList();
    placement2d?.render();
    return loaded;
  };
  const undoLastAction = async () => {
    clearTimeout(placementSaveTimer);
    if (undoSnapshotPromise) await endUndoAction();
    const snapshot = undoHistory.pop();
    if (!snapshot) return;
    restoringHistory = true;
    try {
      applyPlacementProfile(await loadPlacements(snapshot));
      ui.status.textContent = t("undoApplied");
    } finally {
      restoringHistory = false;
    }
  };
  placementUi = setupPlacementUi({
    placements: profile.fixtures,
    onSelect: selectFixture,
    onMode: (fixtureId, mode) => selectFixture(fixtureId, mode),
    onEditMode: (enabled, fixtureId, mode) => {
      editMode = enabled;
      selectFixture(fixtureId, mode);
    },
    onChange: (placement) => runUndoable(async () => {
      const saved = await savePlacement(placement);
      fixtureModule.applyPlacement(fixtures.get(saved.fixture_id), saved);
      debugUi?.refreshList();
      placement2d?.render();
      return saved;
    }),
    onPreview: (placement) => {
      fixtureModule.applyPlacement(fixtures.get(placement.fixture_id), placement);
    },
    onLoadProfile: (payload) => runUndoable(async () =>
      applyPlacementProfile(await loadPlacements(payload))),
    onSaveProfile: getPlacements,
    onMovementPreview: (fixtureId, pan, tilt) => {
      fixtureModule.previewMovingHead(fixtures.get(fixtureId), pan, tilt);
    },
    onMovementPreviewEnd: (fixtureId) => {
      fixtureModule.clearMovingHeadPreview(fixtures.get(fixtureId));
    },
    onAddTruss: () => runUndoable(async () => {
      const currentProfile = await getPlacements();
      const fixtureId = nextTrussId(currentProfile.fixtures);
      const placement = defaultTrussPlacement(fixtureId);
      const loaded = await loadPlacements({
        ...currentProfile,
        fixtures: [...currentProfile.fixtures, placement],
      });
      fixtureModule.addTrussFixture(stage.scene, fixtures, placement);
      refreshSelectable();
      placement2d?.render();
      return { profile: loaded, fixtureId };
    }),
    onRemoveTruss: (fixtureId) => runUndoable(async () => {
      const currentProfile = await getPlacements();
      const loaded = await loadPlacements({
        ...currentProfile,
        fixtures: currentProfile.fixtures.filter(
          (placement) => placement.fixture_id !== fixtureId,
        ),
      });
      stage.clearGizmo();
      stage.showFixtureHelpers(undefined, false);
      fixtureModule.removeTrussFixture(fixtures, fixtureId);
      beams.delete(fixtureId);
      refreshSelectable();
      placement2d?.render();
      return loaded;
    }),
    onBeginAction: beginUndoAction,
    onEndAction: endUndoAction,
    fixtureType: (fixtureId) => fixtures.get(fixtureId)?.type
      || (fixtureId?.startsWith("truss-") ? "truss" : "par"),
    fixtureLabel: visualFixtureLabel,
  });
  const rotationSnap = document.querySelector("#rotation-snap");
  const applyRotationSnap = () => stage.setRotationSnap(
    Number(rotationSnap.value),
  );
  rotationSnap.addEventListener("change", applyRotationSnap);
  applyRotationSnap();
  placement2d = placement2dModule.setupPlacement2d({
    placements: profile.fixtures,
    onSelect: (fixtureId) => placementUi.selectFixture(fixtureId),
    onPreview: (placement) => {
      fixtureModule.applyPlacement(fixtures.get(placement.fixture_id), placement);
      placementUi.refreshFields();
    },
    onCommit: async (placement) => {
      const saved = await runUndoable(() => savePlacement(placement));
      Object.assign(placement, saved);
      fixtureModule.applyPlacement(fixtures.get(saved.fixture_id), saved);
      placementUi.refreshFields();
    },
    onBeginAction: beginUndoAction,
    onEndAction: endUndoAction,
    fixtureType: (fixtureId) => fixtures.get(fixtureId)?.type
      || (fixtureId?.startsWith("truss-") ? "truss" : "par"),
    fixtureLabel: visualFixtureLabel,
  });
  window.addEventListener("dmxpatchchange", async () => {
    const nextRig = await getVisualRig();
    stage.clearGizmo();
    stage.showFixtureHelpers(undefined, false);
    [...fixtures.keys()].forEach((fixtureId) => {
      fixtureModule.removeFixture(fixtures, fixtureId);
    });
    beamModule.removeResidualLightEffects(stage.scene);
    visualDefinitions = nextRig.fixtures;
    projectFrame = (frame) => fixtureModule.projectFrame(frame, visualDefinitions);
    fixtures = fixtureModule.createFixtures(
      stage.scene,
      nextRig.placements.fixtures,
      visualDefinitions,
    );
    applyPrismOptions();
    beams = beamModule.createBeams(stage.scene, fixtures);
    beamModule.setBeamGoboLibraries(beams, await getDmxGobos());
    placementUi.replacePlacements(nextRig.placements.fixtures);
    placement2d.replacePlacements?.(nextRig.placements.fixtures);
    selectedFixtureId = undefined;
    refreshSelectable();
    debugUi?.setFixtures(physicalDebugFixtures(
      await getDebugFixtures(),
      visualDefinitions,
    ));
    placement2d?.render();
    if (logicalSourceFrame) {
      sourceFrame = projectFrame(logicalSourceFrame);
      renderFrame(applyDirectControlVisual(sourceFrame, directVisualControls));
    }
  });
  refreshSelectable();
  stage.onGizmoDragStart(beginUndoAction);
  stage.onGizmoChange(() => {
    const placement = placementUi.current();
    if (!placement) return;
    const fixture = fixtures.get(placement.fixture_id);
    Object.assign(placement, placementFromFixture(placement, fixture));
    placementUi.refreshFields();
    placement2d.render();
    clearTimeout(placementSaveTimer);
    placementSaveTimer = setTimeout(async () => {
      try {
        await savePlacement(placement);
      } finally {
        await endUndoAction();
      }
    }, 200);
  });
  window.addEventListener("keydown", (event) => {
    if (!(event.metaKey || event.ctrlKey)
      || event.key.toLowerCase() !== "z"
      || event.shiftKey) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target.tagName)) return;
    if (document.querySelector(".application").classList.contains("macro-editing")) return;
    event.preventDefault();
    undoLastAction();
  });
  if (sourceFrame) {
    renderFrame(applyDirectControlVisual(sourceFrame, directVisualControls));
  }
  requestAnimationFrame(render);
}

async function initialise() {
  try {
    availableScenes = await listScenes();
    populateSceneGroups(ui.select, availableScenes);
    const firstLoadable = preferredInitialScene(availableScenes);
    if (firstLoadable) {
      ui.select.value = firstLoadable.group_key;
      await onLoadGroup(firstLoadable.group_key, false);
    } else {
      setStatus(availableScenes.length ? "noValidMacro" : "noMacro");
    }
  } catch (error) {
    ui.status.textContent = error.message;
  }
}

function setupSourcePicker() {
  const dialog = document.querySelector("#source-dialog");
  const directoryInput = document.querySelector("#source-directory-file");
  const databaseInput = document.querySelector("#source-database-file");
  document.querySelector("#source-directory").addEventListener("click", () =>
    chooseSource("directory", directoryInput));
  document.querySelector("#source-database").addEventListener("click", async () => {
    try {
      setStatus("loading");
      await applySourceScenes(await loadDefaultRekordboxDatabase());
      dialog.close();
    } catch (error) {
      if (error.status === 404) {
        await chooseSource("database", databaseInput);
      } else {
        ui.status.textContent = error.message;
        dialog.close();
      }
    }
  });
  directoryInput.addEventListener("change", async () => {
    if (!directoryInput.files.length) return;
    try {
      setStatus("loading");
      const files = await Promise.all([...directoryInput.files].map(async (file) => ({
        path: file.webkitRelativePath || file.name,
        content: await file.text(),
      })));
      await applySourceScenes(await uploadSceneXmlFiles(files));
    } catch (error) {
      ui.status.textContent = error.message;
    } finally {
      directoryInput.value = "";
    }
  });
  databaseInput.addEventListener("change", async () => {
    const file = databaseInput.files[0];
    if (!file) return;
    try {
      setStatus("loading");
      await applySourceScenes(await uploadSceneDatabase(file));
    } catch (error) {
      ui.status.textContent = error.message;
    } finally {
      databaseInput.value = "";
    }
  });

  async function chooseSource(sourceType, fallbackInput) {
    const desktopApi = window.pywebview?.api;
    if (!desktopApi?.choose_macro_source) {
      dialog.close();
      fallbackInput.click();
      return;
    }
    try {
      const path = await desktopApi.choose_macro_source(sourceType);
      if (!path) return;
      setStatus("loading");
      await applySourceScenes(await setSceneSource(path));
    } catch (error) {
      ui.status.textContent = error.message;
    } finally {
      dialog.close();
    }
  }
}

function setupApplicationMenu() {
  const trigger = document.querySelector("#application-menu-open");
  const menu = document.querySelector("#application-menu");
  const closeMenu = () => {
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
  };
  trigger.addEventListener("click", (event) => {
    event.stopPropagation();
    menu.hidden = !menu.hidden;
    trigger.setAttribute("aria-expanded", String(!menu.hidden));
  });
  menu.addEventListener("click", (event) => event.stopPropagation());
  document.addEventListener("click", closeMenu);
  document.querySelector("#menu-open-xml").addEventListener("click", () => {
    closeMenu();
    document.querySelector("#source-directory").click();
  });
  document.querySelector("#menu-save-xml").addEventListener("click", async () => {
    closeMenu();
    try {
      const source = await getSceneSourceStatus();
      if (source.save_requires_destination) {
        await saveXmlAs();
        return;
      }
      const result = await saveAllXmlFiles();
      setStatus("xmlFilesSaved", {
        count: result.files_saved,
        directory: result.directory,
      });
    } catch (error) {
      ui.status.textContent = error.message;
    }
  });
  document.querySelector("#menu-save-xml-as").addEventListener("click", async () => {
    closeMenu();
    await saveXmlAs();
  });
  document.querySelector("#menu-export-rekordbox").addEventListener("click", async () => {
    closeMenu();
    if (!window.confirm(localText(
      "Exporter les macros vers Rekordbox ? Une sauvegarde de macro.db3 sera créée avant toute modification.",
      "Export macros to Rekordbox? A macro.db3 backup will be created before any changes.",
      "¿Exportar las macros a Rekordbox? Se creará una copia de seguridad de macro.db3 antes de cualquier cambio.",
    ))) return;
    try {
      const result = await exportToRekordbox();
      setStatus("rekordboxExported", result);
    } catch (error) {
      setStatus("rekordboxExportFailed", { error: error.message });
    }
  });
  document.querySelector("#menu-import-rekordbox").addEventListener("click", async () => {
    closeMenu();
    try {
      setStatus("loading");
      await applySourceScenes(await loadDefaultRekordboxDatabase());
    } catch (error) {
      if (error.status === 404) {
        document.querySelector("#source-database-file").click();
      } else {
        ui.status.textContent = error.message;
      }
    }
  });
  document.querySelector("#menu-rename-group").addEventListener("click", () => {
    closeMenu();
    renameCurrentGroup();
  });
  document.querySelector("#rename-group-open").addEventListener(
    "click",
    renameCurrentGroup,
  );
  document.querySelector("#menu-remove-group").addEventListener("click", () => {
    closeMenu();
    removeCurrentGroup();
  });
  document.querySelector("#remove-group-open").addEventListener(
    "click",
    removeCurrentGroup,
  );
  document.querySelector("#menu-assign-group").addEventListener("click", () => {
    closeMenu();
    document.querySelector("#group-editor-open").click();
  });
  document.querySelector("#menu-setup").addEventListener("click", () => {
    closeMenu();
    document.querySelector("#setup-open").click();
  });
  document.querySelector("#menu-about").addEventListener("click", () => {
    closeMenu();
    document.querySelector("#about-open").click();
  });
  document.querySelector("#menu-quit").addEventListener("click", async () => {
    closeMenu();
    if (window.pywebview?.api?.quit_application) {
      await window.pywebview.api.quit_application();
    } else {
      window.close();
    }
  });
}

async function saveXmlAs() {
  const desktopApi = window.pywebview?.api;
  if (!desktopApi?.choose_save_directory) {
    setStatus("saveAsUnavailable");
    return;
  }
  try {
    const directory = await desktopApi.choose_save_directory();
    if (!directory) {
      setStatus("saveCancelled");
      return;
    }
    const result = await saveAllXmlFilesAs(directory);
    setStatus("xmlFilesSaved", {
      count: result.files_saved,
      directory: result.directory,
    });
  } catch (error) {
    setStatus("saveFailed", { error: error.message });
  }
}

async function renameCurrentGroup() {
  const currentName = ui.select.value;
  if (!currentName) return;
  const nextName = window.prompt(
    localText("Nouveau nom du groupe", "New group name", "Nuevo nombre del grupo"),
    currentName,
  )?.trim();
  if (!nextName || nextName === currentName) return;
  try {
    availableScenes = await renameSceneGroup(currentName, nextName);
    populateSceneGroups(ui.select, availableScenes);
    ui.select.value = nextName;
    await onLoadGroup(nextName, false);
    setStatus("groupRenamed", { name: nextName });
  } catch (error) {
    ui.status.textContent = error.message;
  }
}

async function removeCurrentGroup() {
  const groupName = ui.select.value;
  if (!groupName) return;
  const confirmed = window.confirm(
    localText(
      `Supprimer le groupe « ${groupName} » du répertoire de travail ?`,
      `Remove group “${groupName}” from the working directory?`,
      `¿Eliminar el grupo «${groupName}» de la carpeta de trabajo?`,
    ),
  );
  if (!confirmed) return;
  try {
    await applySourceScenes(await removeSceneGroup(groupName));
    setStatus("groupRemoved", { name: groupName });
  } catch (error) {
    ui.status.textContent = error.message;
  }
}

async function removeCurrentMacro() {
  if (!activeScenePath) return;
  const selected = availableScenes.find((scene) => scene.path === activeScenePath);
  const confirmed = window.confirm(localText(
    `Supprimer la macro « ${selected?.name || activeScenePath} » ? Elle ne sera supprimée définitivement qu’après l’enregistrement.`,
    `Remove macro “${selected?.name || activeScenePath}”? It will only be permanently deleted after saving.`,
    `¿Eliminar la macro «${selected?.name || activeScenePath}»? Solo se eliminará definitivamente después de guardar.`,
  ));
  if (!confirmed) return;
  const button = document.querySelector("#remove-macro");
  button.disabled = true;
  try {
    const scenes = await removeSceneMacro(activeScenePath);
    await applySourceScenes(scenes, selected?.group_key);
    setStatus("macroRemovedPending");
  } catch (error) {
    button.disabled = false;
    ui.status.textContent = error.message;
  }
}

async function applySourceScenes(scenes, preferredGroupKey = undefined) {
  availableScenes = scenes;
  activeGroupScenes = [];
  activeScenePath = undefined;
  populateSceneGroups(ui.select, availableScenes);
  const firstLoadable = availableScenes.find(
    (scene) =>
      scene.group_key === preferredGroupKey && scene.status !== "invalid",
  ) || preferredInitialScene(availableScenes);
  if (firstLoadable) {
    ui.select.value = firstLoadable.group_key;
    await onLoadGroup(firstLoadable.group_key, false);
  } else {
    renderPhaseButtons(ui.phaseButtons, [], undefined, onPhaseSelect);
    document.querySelector("#remove-macro").disabled = true;
    setStatus(availableScenes.length ? "noValidMacro" : "noMacro");
  }
}

async function onLoadGroup(groupKey, startPlayback = true) {
  activeGroupScenes = availableScenes.filter(
    (scene) => scene.group_key === groupKey && scene.status !== "invalid",
  );
  window.dispatchEvent(new CustomEvent("groupchange", {
    detail: { groupKey },
  }));
  const preferred = preferredPhase(activeGroupScenes);
  if (!preferred) return;
  ui.select.value = groupKey;
  renderPhaseButtons(ui.phaseButtons, activeGroupScenes, activeScenePath, onPhaseSelect);
  await loadPhase(preferred.path, startPlayback);
}

async function onPhaseSelect(path) {
  await loadPhase(path, isPlaying || playbackStopped);
}

window.addEventListener("groupcolourchange", () => {
  if (activeScenePath) loadPhase(activeScenePath, false);
});
window.addEventListener("macroeditorchange", () => {
  if (activeScenePath) loadPhase(activeScenePath, false);
});

function loadPhase(path, resumePlayback) {
  const requestId = ++phaseLoadRequestId;
  const operation = phaseLoadQueue.then(() =>
    loadPhaseRequest(path, resumePlayback, requestId));
  phaseLoadQueue = operation.catch(() => {});
  return operation;
}

async function loadPhaseRequest(path, resumePlayback, requestId) {
  try {
    if (requestId !== phaseLoadRequestId) return;
    const summary = await loadScene(path);
    if (requestId !== phaseLoadRequestId) return;
    activeScenePath = path;
    document.querySelector("#remove-macro").disabled = false;
    duration = Math.max(summary.duration_beats, 0.01);
    ui.timeline.max = String(duration);
    setStatus("sceneSummary", { count: summary.fixture_count, beats: summary.duration_beats });
    const [frame, debugFixtures] = await Promise.all([
      getFrame(0, Number(ui.bpm.value)),
      getDebugFixtures(),
    ]);
    if (requestId !== phaseLoadRequestId) return;
    applyFrame(frame);
    debugUi?.setFixtures(physicalDebugFixtures(
      debugFixtures,
      visualDefinitions,
    ));
    debugUi?.refresh();
    renderPhaseButtons(ui.phaseButtons, activeGroupScenes, activeScenePath, onPhaseSelect);
    window.dispatchEvent(new CustomEvent("macroscenechange", {
      detail: { path: activeScenePath },
    }));
    if (resumePlayback) {
      await onPlay(playbackSpeed, ui.loop.checked);
    } else {
      playback.connect();
    }
  } catch (error) {
    if (requestId === phaseLoadRequestId) ui.status.textContent = error.message;
  }
}
async function onPlay(speed, loop) {
  try {
    playbackSpeed = speed;
    await playback.play(speed, loop);
    isPlaying = true;
    playbackStopped = false;
  } catch (error) { ui.status.textContent = error.message; }
}
async function onPause() { await playback.pause(); isPlaying = false; }
async function onStop() {
  await playback.stop();
  isPlaying = false;
  playbackStopped = true;
  if (logicalSourceFrame) applyFrame(blackoutFrame(logicalSourceFrame));
}
async function onSeek(time) { await playback.seek(time); applyFrame(await getFrame(time, Number(ui.bpm.value))); }
function onBpmChange() { playback.updateBpm(); }
function applyFrame(frame) {
  if (frame.playback_status === "stopped") {
    isPlaying = false;
    playbackStopped = true;
    frame = blackoutFrame(frame);
  }
  logicalSourceFrame = frame;
  window.dispatchEvent(new CustomEvent("playbackframe", { detail: frame }));
  sourceFrame = projectFrame(logicalSourceFrame);
  renderFrame(applyDirectControlVisual(sourceFrame, directVisualControls));
}
function renderFrame(frame) {
  currentFrame = frame;
  updateFixtures(fixtures, frame.fixtures);
  updateFrame(ui, frame, duration);
}

function physicalDebugFixtures(debugFixtures, definitions) {
  const sources = new Map(debugFixtures.map((item) => [item.fixture_id, item]));
  return definitions.flatMap((definition) => {
    const source = sources.get(definition.source_fixture_id);
    if (debugFixtures.length && !source) return [];
    return [{
      fixture_id: definition.fixture_id,
      filename: source?.filename
        ? `${definition.label} · ${source.filename}`
        : definition.label,
    }];
  });
}

function visualFixtureLabel(fixtureId) {
  return visualDefinitions.find((item) => item.fixture_id === fixtureId)?.label
    || fixtureId;
}

function blackoutFrame(frame) {
  return {
    ...frame,
    time_beats: 0,
    time_seconds: 0,
    beat_number: 0,
    fixtures: frame.fixtures.map((fixture) => ({
      ...fixture,
      dimmer: 0,
      strobe_hz: 0,
      active: false,
    })),
  };
}

function render(now) {
  if (!stage) return;
  const elapsedSeconds = (now - previousRenderTime) / 1000;
  previousRenderTime = now;
  updateFixtureMechanics(fixtures, elapsedSeconds);
  updateMovementReadout();
  updateFixtureEditMode(fixtures, editMode, selectedFixtureId);
  if (currentFrame) updateBeams(
    beams,
    currentFrame.fixtures,
    beamsEnabled,
    now / 1000,
    editMode,
    selectedFixtureId,
    playbackStopped && directVisualControls.size === 0,
    currentFrame.playback_status === "playing" || directVisualControls.size > 0,
  );
  stage.render();
  renderedFrames += 1;
  if (now - lastRender >= 500) { ui.fps.value = String(Math.round(renderedFrames * 1000 / (now - lastRender))); lastRender = now; renderedFrames = 0; }
  const renderDuration = performance.now() - now;
  window.setTimeout(
    () => requestAnimationFrame(render),
    Math.max(0, RENDER_INTERVAL_MS - renderDuration),
  );
}

function updateMovementReadout() {
  if (!movementReadout) return;
  const fixture = fixtures.get(selectedFixtureId);
  const visible = editMode && fixture?.type === "moving_head";
  movementReadout.hidden = !visible;
  if (!visible) return;
  const pan = mechanicalAngleToDmx(
    fixture.currentPan - fixture.panOffset,
    fixture.panCenter,
    fixture.panMax,
  );
  const tilt = mechanicalAngleToDmx(
    fixture.currentTilt - fixture.tiltOffset,
    fixture.tiltCenter,
    fixture.tiltMax,
  );
  movementReadout.querySelector("[data-movement-value='pan']").textContent =
    String(pan);
  movementReadout.querySelector("[data-movement-value='tilt']").textContent =
    String(tilt);
  placementUi?.updateMovementPosition(selectedFixtureId, pan, tilt);
}

function mechanicalAngleToDmx(angle, center, travel) {
  return Math.round(Math.min(255, Math.max(0, center + angle / travel * 255)));
}

window.addEventListener("beforeunload", () => playback.close());
initialise();
initialiseRenderer().catch((error) => {
  console.error("Rendu 3D indisponible", error);
  document.querySelector("#viewport").textContent = t("rendererUnavailable");
});

function nextTrussId(placements) {
  const used = new Set(placements.map((placement) => placement.fixture_id));
  let index = 1;
  while (used.has(`truss-${index}`)) index += 1;
  return `truss-${index}`;
}

function defaultTrussPlacement(fixtureId) {
  return {
    fixture_id: fixtureId,
    position: { x: 0, y: 4, z: 0 },
    mounting_rotation: { x: 0, y: 0, z: 0 },
    mounting_rotation_order: "XYZ",
    beam_orientation: { x: 0, y: 0, z: 0 },
    beam_angle: 14,
    beam_length: 3,
    beam_density: 50,
    prism_intensity: 25,
    prism_ray_step: 4,
    pan_center: 127,
    pan_max: 540,
    tilt_center: 127,
    tilt_max: 540,
    ray_count: 24,
    ray_thickness: 2,
    rotation_speed: 30,
    hidden: false,
    pan_offset: 0,
    tilt_offset: 0,
    invert_pan: false,
    invert_tilt: false,
  };
}

function preferredInitialScene(scenes) {
  const loadable = scenes.filter((scene) => scene.status !== "invalid");
  return loadable.find((scene) => scene.phase.toUpperCase().startsWith("INTRO"))
    ?? loadable[0];
}

function preferredPhase(scenes) {
  return scenes.find((scene) => scene.phase.toUpperCase().startsWith("INTRO"))
    ?? scenes[0];
}
