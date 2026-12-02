import { currentLanguage, t } from "./i18n.js?v=20260802-41";

let lastGroupScenes = [];
let lastPhaseScenes = [];
let lastSceneSelect;
let lastPhaseContainer;
let lastActivePath;
let lastPhaseCallback;
let lastFrame;
let lastDuration = 1;

export function setupUi({ onLoadGroup, onPhaseSelect, onPlay, onPause, onStop, onSeek, onBpmChange }) {
  const elements = {
    select: document.querySelector("#scene-select"),
    phaseButtons: document.querySelector("#phase-buttons"),
    play: document.querySelector("#play"), pause: document.querySelector("#pause"), stop: document.querySelector("#stop"),
    timeline: document.querySelector("#timeline"), bpm: document.querySelector("#bpm"), loop: document.querySelector("#loop-enabled"),
    cameraAnimate: document.querySelector("#camera-animate"),
    status: document.querySelector("#scene-status"), fps: document.querySelector("#fps"), time: document.querySelector("#time"), timelineBeat: document.querySelector("#timeline-beat"),
  };
  elements.select.addEventListener("change", () => onLoadGroup(elements.select.value));
  lastPhaseCallback = onPhaseSelect;
  elements.play.addEventListener("click", () => onPlay(selectedSpeed(), elements.loop.checked));
  elements.pause.addEventListener("click", onPause);
  elements.stop.addEventListener("click", onStop);
  elements.timeline.addEventListener("input", () => onSeek(Number(elements.timeline.value)));
  const notifyBpmChange = () => {
    const bpm = Number(elements.bpm.value);
    if (Number.isFinite(bpm) && bpm >= 1 && bpm <= 400) onBpmChange(bpm);
  };
  elements.bpm.addEventListener("input", notifyBpmChange);
  elements.bpm.addEventListener("change", notifyBpmChange);
  window.addEventListener("languagechange", () => {
    if (lastSceneSelect) {
      const selectedGroup = lastSceneSelect.value;
      populateSceneGroups(lastSceneSelect, lastGroupScenes);
      lastSceneSelect.value = selectedGroup;
    }
    if (lastPhaseContainer) renderPhaseButtons(lastPhaseContainer, lastPhaseScenes, lastActivePath, lastPhaseCallback);
    if (lastFrame) updateFrame(elements, lastFrame, lastDuration);
  });
  return elements;
}

export function populateSceneGroups(select, scenes) {
  lastSceneSelect = select;
  lastGroupScenes = scenes;
  const groups = [...new Set(
    scenes.filter((scene) => scene.status !== "invalid").map((scene) => scene.group_key),
  )].sort(compareGroups);
  const options = groups.map((group) => new Option(group, group));
  select.replaceChildren(...options);
}

export function renderPhaseButtons(container, scenes, activePath, onSelect = lastPhaseCallback) {
  lastPhaseContainer = container;
  lastPhaseScenes = scenes;
  lastActivePath = activePath;
  lastPhaseCallback = onSelect;
  const buttons = [...scenes].sort(comparePhases).map((scene) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = scene.phase;
    button.title = scene.name;
    button.classList.toggle("active", scene.path === activePath);
    button.disabled = scene.status === "invalid";
    button.addEventListener("click", () => onSelect(scene.path));
    return button;
  });
  container.replaceChildren(...buttons);
}

function compareGroups(left, right) {
  const intensityOrder = { LOW: 0, MID: 1, HIGH: 2 };
  const moodOrder = {
    COOL: 0,
    NATURAL: 1,
    HOT: 2,
    SUBTLE: 3,
    WARM: 4,
    VIVID: 5,
    CLUB1: 6,
    CLUB2: 7,
    AMBIENT: 8,
  };
  const [leftIntensity = "", leftMood = ""] = left.split("-");
  const [rightIntensity = "", rightMood = ""] = right.split("-");
  const leftOrder = intensityOrder[leftIntensity] ?? 3;
  const rightOrder = intensityOrder[rightIntensity] ?? 3;
  return leftOrder - rightOrder
    || (moodOrder[leftMood] ?? 99) - (moodOrder[rightMood] ?? 99)
    || left.localeCompare(right, currentLanguage(), { numeric: true });
}

function comparePhases(left, right) {
  return left.phase.localeCompare(right.phase, currentLanguage(), { numeric: true });
}

export function updateFrame(ui, frame, duration) {
  lastFrame = frame;
  lastDuration = duration;
  ui.timeline.value = String(frame.time_beats);
  ui.timeline.max = String(duration);
  ui.time.value = `${frame.time_seconds.toFixed(2)} s`;
  ui.timelineBeat.value = t("beat", { current: formatBeat(frame.time_beats), duration: formatBeat(duration) });
}

export function selectedSpeed() { return Number(document.querySelector("input[name=speed]:checked").value); }

function formatBeat(value) {
  return value.toLocaleString(currentLanguage(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}
