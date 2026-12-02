import { localText } from "./i18n.js?v=20260802-41";

export function setupDirectControlLive({ load, toggle }) {
  const panel = document.querySelector("#direct-control-live");
  const container = document.querySelector("#direct-control-live-buttons");
  const message = document.querySelector("#direct-control-live-message");
  let actions = [];
  let payloadFixtures = [];
  let activationSequence = 0;
  let enabled = true;

  function render() {
    container.replaceChildren(...actions.map((action) => {
      const button = document.createElement("button");
      button.type = "button";
      button.disabled = !enabled;
      button.classList.toggle("active", Boolean(action.active));
      const number = document.createElement("strong"); number.textContent = action.button_num;
      const title = document.createElement("span"); title.textContent = action.name || "—";
      button.append(number, title);
      button.onclick = async () => {
        if (!enabled) return;
        try {
          const result = await toggle(action.button_num, !action.active);
          const deactivated = new Set(result.deactivated_buttons || []);
          actions.forEach((item) => {
            if (deactivated.has(item.button_num)) item.active = false;
          });
          action.active = result.active;
          if (result.active) action.activation_sequence = ++activationSequence;
          render(); message.textContent = "";
          window.dispatchEvent(new CustomEvent("directcontrolchange", {
            detail: { ...result, action, fixtures: payloadFixtures },
          }));
        } catch (error) { message.textContent = error.message; }
      };
      return button;
    }));
  }

  async function reload() {
    try {
      const payload = await load();
      payloadFixtures = payload.fixtures;
      activationSequence = 0;
      actions = payload.actions.map((action) => ({
        ...action,
        active: false,
        activation_sequence: 0,
      }));
      if (!panel.hidden) render();
      message.textContent = "";
    } catch (error) {
      message.textContent = error.message;
    }
  }

  async function setVisible(visible) {
    panel.hidden = !visible;
    if (!visible) return;
    if (actions.length) { render(); return; }
    await reload();
  }

  async function setEnabled(nextEnabled) {
    enabled = Boolean(nextEnabled);
    if (!enabled) {
      const activeActions = actions.filter((action) => action.active);
      for (const action of activeActions) {
        try {
          const result = await toggle(action.button_num, false);
          action.active = false;
          window.dispatchEvent(new CustomEvent("directcontrolchange", {
            detail: { ...result, active: false, action, fixtures: payloadFixtures },
          }));
        } catch (error) {
          message.textContent = error.message;
        }
      }
    }
    if (!panel.hidden) render();
  }
  window.addEventListener("languagechange", () => {
    if (!panel.hidden && !actions.length) {
      message.textContent = localText("Aucune action disponible", "No action available", "Ninguna acción disponible");
    }
  });
  window.addEventListener("directcontrolsupdated", reload);
  return { setVisible, setEnabled };
}

export function applyDirectControlVisual(frame, controls) {
  if (!frame || !controls.size) return frame;
  const states = new Map(frame.fixtures.map((state) => [state.fixture_id, { ...state, colour_rgb: [...state.colour_rgb] }]));
  [...controls.values()].sort(
    (left, right) => left.activation_sequence - right.activation_sequence,
  )
    .forEach((control) => applyControl(states, control));
  return { ...frame, fixtures: frame.fixtures.map((state) => states.get(state.fixture_id) || state) };
}

function applyControl(states, control) {
  control.action.assignments.forEach((assignment) => {
    const value = Number(control.active ? assignment.value_on : assignment.value_off);
    if (value < 0) return;
    const fixture = control.fixtures.find((item) => item.universe === 1
      && assignment.dmx_ch >= item.address
      && assignment.dmx_ch < item.address + item.channel_count);
    const state = states.get(fixture?.visual_fixture_id);
    if (!fixture || !state) return;
    const channelNumber = assignment.dmx_ch - fixture.address + 1;
    const channel = fixture.channels.find((item) => item.number === channelNumber);
    if (!channel) return;
    const functions = new Set(channel.capabilities.map((item) => item.function));
    const name = channel.name.toLowerCase();
    if (functions.has("SetLightIntensityLevel")) state.dimmer = value / 255;
    if (functions.has("SetRedLightLevel")) state.colour_rgb[0] = value;
    if (functions.has("SetGreenLightLevel")) state.colour_rgb[1] = value;
    if (functions.has("SetBlueLightLevel")) state.colour_rgb[2] = value;
    if (functions.has("SetWhiteLightLevel")) state.colour_rgb = [value, value, value];
    if (functions.has("SetAuxColor1LightLevel")) mixColour(state.colour_rgb, [255, 150, 0], value);
    if (functions.has("SetAuxColor2LightLevel")) {
      state.colour_rgb = scaledColour([68, 0, 170], value);
    }
    if (functions.has("Pan")) state.pan = value;
    if (functions.has("Tilt")) state.tilt = value;
    const selected = channel.capabilities.find((item) => value >= item.start && value <= item.end);
    if (selected?.color && /(colou?r|wheel)/.test(name)) state.colour_rgb = hexRgb(selected.color);
    if (selected?.slot_position && name.includes("gobo")) state.gobo_index = Math.max(0, (selected.slot_position - 1) * 10);
    if (name.includes("prism") && !name.includes("rotate")) {
      const rotation = channel.capabilities.find((item) =>
        item.function === "SetWheelFrameSpinDirection"
        && value >= item.start && value <= item.end);
      state.prism_enabled = value >= 128;
      state.rotate_speed = rotation
        ? Math.max(0, Math.min(1, (value - rotation.start) / Math.max(1, rotation.end - rotation.start)))
        : 0;
    }
    if (selected?.function === "SetShutterStrobe") {
      state.strobe_hz = Math.max(1, value / 255 * 20);
      // En lecture arrêtée, la frame source est en blackout. Un bouton Direct
      // Control qui ne pilote que le shutter doit néanmoins rester visible.
      if (state.dimmer <= 0) state.dimmer = 1;
    }
    if (selected?.function === "SetShutterOpen") state.strobe_hz = 0;
    state.active = state.dimmer > 0;
  });
}

function mixColour(target, colour, value) {
  const scale = value / 255;
  colour.forEach((component, index) => { target[index] = Math.max(target[index], Math.round(component * scale)); });
}
function scaledColour(colour, value) {
  const scale = value / 255;
  return colour.map((component) => Math.round(component * scale));
}
function hexRgb(hex) { const value = Number.parseInt(hex.slice(1), 16); return [value >> 16 & 255, value >> 8 & 255, value & 255]; }
