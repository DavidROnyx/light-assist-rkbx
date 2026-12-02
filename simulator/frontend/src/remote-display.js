import { createStage } from "./scene.js?v=20260806-13";
import * as fixtureModule from "./fixtures.js?v=20260814-36";
import * as beamModule from "./beams.js?v=20260809-67";
import { applyDirectControlVisual } from "./direct-control-live.js?v=20260807-12";
import { localText, setupI18n } from "./i18n.js?v=20260812-70";

const API = `${location.protocol}//${location.host}/api`;
const stateLabel = document.querySelector("#remote-state");
const disabled = document.querySelector("#remote-disabled");
const macroButtons = document.querySelector("#remote-macros");
let stage;
let fixtures;
let beams;
let definitions = [];
let currentFrame;
let controls = new Map();
let previousTime = performance.now();
let activeScenePath;
let frameSocket;
let directControlSignature = "";

async function json(path, options) {
  const response = await fetch(`${API}${path}`, options);
  if (!response.ok) throw new Error((await response.json()).detail || response.statusText);
  return response.json();
}

async function initialise() {
  const status = await json("/remote/status");
  const preferences = await json("/preferences").catch(() => ({ language:"fr" }));
  setupI18n(preferences.language);
  translateRemoteStaticText();
  if (!status.enabled) {
    disabled.hidden = false;
    stateLabel.textContent = localText("Désactivé", "Disabled", "Desactivado");
    return;
  }
  const [rig, gobos] = await Promise.all([json("/visual-rig"), json("/dmx/gobos")]);
  definitions = rig.fixtures;
  stage = createStage(document.querySelector("#remote-viewport"));
  fixtures = fixtureModule.createFixtures(stage.scene, rig.placements.fixtures, definitions);
  beams = beamModule.createBeams(stage.scene, fixtures);
  beamModule.setBeamGoboLibraries(beams, gobos);
  await refreshControls();
  await refreshMacros();
  stateLabel.textContent = localText("Connecté", "Connected", "Conectado");
  connectFrameStream();
  requestAnimationFrame(render);
}

async function refreshMacros() {
  try {
    const [scenes, current] = await Promise.all([json("/scenes"), json("/scenes/current")]);
    activeScenePath = current.path;
    const active = scenes.find((scene) => scene.path === activeScenePath);
    const groupScenes = scenes
      .filter((scene) => scene.group_key === active?.group_key && scene.status !== "invalid")
      .sort((left, right) => left.phase.localeCompare(right.phase, undefined, { numeric:true }));
    macroButtons.replaceChildren(...groupScenes.map((scene) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = scene.phase;
      button.title = scene.name;
      button.classList.toggle("active", scene.path === activeScenePath);
      button.onclick = async () => {
        button.disabled = true;
        try {
          await json("/scenes/load", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({path:scene.path}),
          });
          await json("/playback/play?speed=1&loop=true", { method:"POST" });
          await refreshMacros();
        } finally { button.disabled = false; }
      };
      return button;
    }));
  } catch { /* La liste sera retentée dès qu'une macro sera chargée. */ }
}

async function refreshControls() {
  try {
    const payload = await json("/rekordbox/direct-control");
    controls = new Map(payload.actions.filter((action) => action.active).map((action, index) => [
      action.button_num,
      { action, fixtures: payload.fixtures, active: true, activation_sequence: index },
    ]));
  } catch { /* La scène continue avec la dernière configuration connue. */ }
}

function connectFrameStream() {
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  frameSocket = new WebSocket(`${protocol}://${location.host}/ws/remote?fps=30`);
  frameSocket.onopen = () => {
    stateLabel.textContent = localText("Connecté", "Connected", "Conectado");
  };
  frameSocket.onmessage = (event) => {
    const payload = JSON.parse(event.data);
    if (!payload.frame?.fixtures) return;
    if (payload.scene_path && payload.scene_path !== activeScenePath) {
      activeScenePath = payload.scene_path;
      refreshMacros();
    }
    const nextControlSignature = (payload.direct_control_active || []).join(",");
    if (nextControlSignature !== directControlSignature) {
      directControlSignature = nextControlSignature;
      refreshControls();
    }
    const projected = fixtureModule.projectFrame(payload.frame, definitions);
    currentFrame = applyDirectControlVisual(projected, controls);
    fixtureModule.updateFixtures(fixtures, currentFrame.fixtures);
  };
  frameSocket.onerror = () => {
    stateLabel.textContent = localText("Déconnecté", "Disconnected", "Desconectado");
  };
  frameSocket.onclose = () => {
    stateLabel.textContent = localText("Reconnexion…", "Reconnecting…", "Reconectando…");
    window.setTimeout(connectFrameStream, 750);
  };
}

function translateRemoteStaticText() {
  document.documentElement.lang = document.querySelector("#language-select")?.value
    || document.documentElement.lang;
  disabled.querySelector("h1").textContent = localText(
    "Affichage distant désactivé", "Remote display disabled", "Pantalla remota desactivada",
  );
  disabled.querySelector("p").textContent = localText(
    "Activez « Affichage distant » dans Configuration.",
    "Enable “Remote display” in Setup.",
    "Active «Pantalla remota» en Configuración.",
  );
  const fullscreen = document.querySelector("#remote-fullscreen");
  const fullscreenLabel = localText("Plein écran", "Fullscreen", "Pantalla completa");
  fullscreen.title = fullscreenLabel;
  fullscreen.setAttribute("aria-label", fullscreenLabel);
}

function render(now) {
  const delta = Math.min((now - previousTime) / 1000, .1);
  previousTime = now;
  fixtureModule.updateFixtureMechanics(fixtures, delta);
  if (currentFrame) beamModule.updateBeams(
    beams, currentFrame.fixtures, true, now / 1000, false, undefined,
    currentFrame.playback_status === "stopped" && controls.size === 0,
    currentFrame.playback_status === "playing" || controls.size > 0,
  );
  stage.render();
  requestAnimationFrame(render);
}

initialise().catch((error) => { stateLabel.textContent = error.message; });

document.querySelector("#remote-fullscreen").onclick = async () => {
  if (document.fullscreenElement) await document.exitFullscreen();
  else await document.documentElement.requestFullscreen();
};
