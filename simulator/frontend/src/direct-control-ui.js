import { localText } from "./i18n.js?v=20260802-41";

export function setupDirectControlUi({ getDirectControls, publishDirectControls }) {
  const tabs = document.querySelector("#direct-control-buttons");
  const fixtures = document.querySelector("#direct-control-fixtures");
  const name = document.querySelector("#direct-control-name");
  const message = document.querySelector("#direct-control-message");
  const enabledOnly = document.querySelector("#direct-control-enabled-only");
  let data = null;
  let active = 1;
  const expandedFixtureIds = new Set();

  const action = () => data.actions.find((item) => item.button_num === active);
  const assignment = (dmxCh) => action().assignments.find((item) => Number(item.dmx_ch) === dmxCh);
  const fixtureHasValues = (fixture) => fixture.channels.some(
    (channel) => Boolean(assignment(fixture.address + channel.number - 1)),
  );

  function render() {
    tabs.replaceChildren(...data.actions.map((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${item.button_num}${item.name ? ` · ${item.name}` : ""}`;
      button.classList.toggle("active", item.button_num === active);
      button.onclick = () => { active = item.button_num; render(); };
      return button;
    }));
    name.value = action().name;
    const visible = data.fixtures.filter((fixture) =>
      !enabledOnly.checked || fixture.enabled === true);
    fixtures.replaceChildren(...visible.map(fixtureCard));
    if (!visible.length) {
      const empty = document.createElement("p");
      empty.className = "direct-control-empty";
      empty.textContent = localText("Aucune fixture ne correspond à la sélection.", "No fixture matches the selection.", "Ningún dispositivo coincide con la selección.");
      fixtures.append(empty);
    }
  }

  function fixtureCard(fixture) {
    const card = document.createElement("details");
    card.className = "direct-control-fixture";
    card.classList.toggle("has-values", fixtureHasValues(fixture));
    card.open = expandedFixtureIds.has(fixture.id);
    card.addEventListener("toggle", () => {
      if (card.open) expandedFixtureIds.add(fixture.id);
      else expandedFixtureIds.delete(fixture.id);
    });
    const heading = document.createElement("summary");
    const title = document.createElement("strong");
    const indicator = document.createElement("i"); indicator.className = "direct-control-value-indicator";
    indicator.title = fixtureHasValues(fixture)
      ? localText("Au moins une valeur positionnée", "At least one value is set", "Al menos un valor configurado")
      : localText("Aucune valeur positionnée", "No value is set", "Ningún valor configurado");
    const logicalName = fixture.display_name
      || fixture.logical_fixture_label
      || patchFixtureLabel(fixture.logical_fixture_id)
      || fixture.name;
    title.append(indicator, document.createTextNode(logicalName));
    const details = document.createElement("span"); details.textContent = `${fixture.name} · ${fixture.manufacturer} ${fixture.model} · U${fixture.universe} / ${fixture.address} · ${fixture.mode}`;
    heading.append(title, details);
    const body = document.createElement("div");
    if (fixture.universe !== 1) {
      const warning = document.createElement("p");
      warning.textContent = localText("Édition désactivée : Rekordbox ne stocke pas le numéro d’univers dans direct_control.", "Editing disabled: Rekordbox does not store the universe number in direct_control.", "Edición desactivada: Rekordbox no guarda el número de universo en direct_control.");
      body.append(warning); card.append(heading, body); return card;
    }
    fixture.channels.forEach((channel) => {
      const dmxCh = fixture.address + channel.number - 1;
      const current = assignment(dmxCh);
      const row = document.createElement("div");
      row.className = "direct-control-channel";
      const enabled = document.createElement("input"); enabled.type = "checkbox"; enabled.checked = Boolean(current);
      const label = document.createElement("span");
      label.className = "direct-control-channel-label";
      const index = document.createElement("b"); index.textContent = `${channel.number}.`;
      const marker = channelMarker(channel);
      const channelName = document.createElement("span"); channelName.textContent = channel.name;
      label.append(index, marker, channelName);
      const capability = document.createElement("select");
      capability.append(new Option(localText("Valeur libre", "Custom value", "Valor libre"), ""), ...channel.capabilities.map(capabilityOption));
      const on = numberInput(current?.value_on ?? channel.default_level, 0, 255);
      const off = numberInput(current?.value_off ?? -1, -1, 255);
      capability.onchange = () => { if (capability.value !== "") { on.value = capability.value; enabled.checked = true; update(); render(); } };
      const update = () => {
        const list = action().assignments;
        const index = list.findIndex((item) => Number(item.dmx_ch) === dmxCh);
        if (!enabled.checked) { if (index >= 0) list.splice(index, 1); return; }
        const value = { dmx_ch: dmxCh, value_on: Number(on.value), value_off: Number(off.value), note_text: channel.name };
        if (index >= 0) list[index] = { ...list[index], ...value }; else list.push(value);
      };
      [enabled, on, off].forEach((control) => control.onchange = () => { update(); render(); });
      row.append(enabled, label, capability, text("ON"), on, text("OFF"), off);
      body.append(row);
    });
    card.append(heading, body); return card;
  }

  name.onchange = () => { action().name = name.value; render(); };
  document.querySelector("#direct-control-publish").onclick = async () => {
    if (!data || !window.confirm(localText("Publier les boutons 1 à 9 dans user.db3 ? Une sauvegarde sera créée.", "Publish buttons 1 to 9 to user.db3? A backup will be created.", "¿Publicar los botones del 1 al 9 en user.db3? Se creará una copia de seguridad."))) return;
    try {
      const result = await publishDirectControls({ venue_id: data.venue_id, actions: data.actions });
      message.textContent = localText(`${result.published} lignes publiées · sauvegarde ${result.backup}`, `${result.published} rows published · backup ${result.backup}`, `${result.published} filas publicadas · copia de seguridad ${result.backup}`);
      window.dispatchEvent(new CustomEvent("directcontrolsupdated", {
        detail: result,
      }));
    }
    catch (error) { message.textContent = error.message; }
  };
  async function load() {
    try {
      data = await getDirectControls();
      document.querySelector("#direct-control-venue").textContent = data.venue_name;
      render();
    } catch (error) { message.textContent = error.message; }
  }
  enabledOnly.onchange = render;
  window.addEventListener("languagechange", () => { if (data) render(); });
  return { load };
}

function patchFixtureLabel(fixtureId) {
  if (!fixtureId) return "";
  if (fixtureId === "rekordbox-999") return "No assign";
  const match = /^(mh|par|bar|strobe|mirrorball)-(\d+)(-simple)?$/.exec(
    fixtureId,
  );
  if (!match) return fixtureId;
  const names = {
    mh: "Moving Head",
    par: "Par Light",
    bar: "Bar Light",
    strobe: "Strobe",
    mirrorball: "Mirrorball Spot",
  };
  return `${names[match[1]]} ${match[2]}${match[3] ? " (Simple)" : ""}`;
}

function numberInput(value, min, max) { const input = document.createElement("input"); input.type = "number"; input.min = min; input.max = max; input.value = value; return input; }
function text(value) { const span = document.createElement("small"); span.textContent = value; return span; }
function capabilityOption(item) {
  const base = item.description || item.slot_name || item.function;
  const slot = item.slot_position
    ? ` · ${localText("slot", "slot", "posición")} ${item.slot_position}`
    : "";
  const colour = item.color ? ` · ${colourSymbol(item.color)}` : "";
  const option = new Option(
    `${base}${slot}${colour} · DMX ${item.start}–${item.end}`,
    String(Math.round((item.start + item.end) / 2)),
  );
  return option;
}

function colourSymbol(hex) {
  const value = Number.parseInt(hex.slice(1), 16);
  const rgb = [value >> 16 & 255, value >> 8 & 255, value & 255];
  const colours = [
    ["⚫", [0, 0, 0]], ["⚪", [255, 255, 255]],
    ["🔴", [220, 30, 30]], ["🟠", [255, 130, 0]],
    ["🟡", [245, 220, 0]], ["🟢", [20, 180, 80]],
    ["🩵", [0, 220, 220]],
    ["🔵", [30, 100, 230]], ["🟣", [170, 50, 210]],
    ["🟤", [130, 80, 45]],
  ];
  return colours.reduce((best, candidate) => {
    const distance = candidate[1].reduce(
      (sum, component, index) => sum + (component - rgb[index]) ** 2, 0,
    );
    return distance < best.distance ? { symbol: candidate[0], distance } : best;
  }, { symbol: "⚫", distance: Number.POSITIVE_INFINITY }).symbol;
}

function channelMarker(channel) {
  const marker = document.createElement("i");
  marker.className = "direct-control-channel-marker";
  const functions = channel.capabilities.map((item) => item.function).join(" ");
  const value = `${channel.name} ${channel.type} ${functions}`.toLowerCase();
  const channelColours = [
    [/\b(red|rouge)\b|setredlightlevel/, "#e53935"],
    [/\b(green|vert)\b|setgreenlightlevel/, "#31b95b"],
    [/\b(blue|bleu)\b|setbluelightlevel/, "#3478e5"],
    [/\b(white|blanc)\b|setwhitelightlevel/, "#ffffff"],
    [/\b(amber|ambre)\b|setauxcolor1lightlevel/, "#ffad32"],
    [/\b(uv|ultraviolet)\b|setauxcolor2lightlevel/, "#4400AA"],
    [/\b(aqua|cyan)\b/, "#20d6d6"], [/\b(yellow|jaune)\b/, "#f1d52f"],
  ];
  const colour = channelColours.find(([pattern]) => pattern.test(value));
  if (colour) {
    marker.classList.add("colour"); marker.style.backgroundColor = colour[1];
    return marker;
  }
  const icons = [
    [/gobo/, "◉"], [/(colour|color).*wheel|wheel.*(colour|color)/, "🌈"],
    [/(dimmer|intensity)/, "☀"], [/(strobe|shutter)/, "⚡"],
    [/\bpan\b/, "↔"], [/\btilt\b/, "↕"], [/prism/, "◇"],
    [/(focus|zoom)/, "⌖"], [/(rotate|rotation)/, "↻"],
  ];
  marker.textContent = icons.find(([pattern]) => pattern.test(value))?.[1] || "●";
  return marker;
}
