import { localText } from "./i18n.js?v=20260802-41";

const CATEGORY_ORDER = ["PAR", "MH", "BAR", "MIRRORBALL", "STROBE"];
const DEFAULT_PALETTE = [
  "#FFFFFF", "#D9D9D9", "#A0A0A0", "#606060",
  "#FF001F", "#FF1744", "#FF4500", "#FF6D00",
  "#FF9800", "#FFB300", "#FFDD00", "#FFFF00",
  "#AEEA00", "#76FF03", "#00E63D", "#00FF72",
  "#00E6A8", "#00FFD5", "#00E5FF", "#00B8FF",
  "#008CFF", "#0066FF", "#244CFF", "#4A2CFF",
  "#702CFF", "#9B2CFF", "#C52CFF", "#EC00FF",
  "#FF00C8", "#FF0090", "#FF0060", "#FF1744",
];

function text(fr, en) {
  return localText(fr, en);
}

function checkbox(value, label, className = "") {
  const wrapper = document.createElement("label");
  if (className) wrapper.className = className;
  const input = document.createElement("input");
  input.type = "checkbox";
  input.checked = true;
  input.value = value;
  wrapper.append(input, document.createTextNode(label));
  return { wrapper, input };
}

export function setupColorAdjust({
  loadGroupColours,
  replaceGroupColour,
  loadPalettes,
  savePalettes,
  getGroupScenes,
}) {
  const workspace = document.querySelector(".workspace");
  const panel = document.querySelector("#color-adjust-panel");
  const open = document.querySelector("#color-adjust-open");
  const close = document.querySelector("#color-adjust-close");
  const allMacros = document.querySelector("#color-adjust-all-macros");
  const allFixtures = document.querySelector("#color-adjust-all-fixtures");
  const macroOptions = document.querySelector("#color-adjust-macro-options");
  const categoryOptions = document.querySelector("#color-adjust-category-options");
  const fixtureOptions = document.querySelector("#color-adjust-fixture-options");
  const status = document.querySelector("#color-adjust-status");
  const rows = document.querySelector("#color-adjust-colour-rows");
  const dialog = document.querySelector("#color-adjust-dialog");
  const palette = document.querySelector("#color-adjust-palette");
  const customColour = document.querySelector("#color-adjust-custom-colour");
  const wheelColours = document.querySelector("#color-adjust-wheel-colours");
  const wheelEmpty = document.querySelector("#color-adjust-wheel-empty");
  const dialogStatus = document.querySelector("#color-adjust-dialog-status");
  const apply = document.querySelector("#color-adjust-apply");
  const rgbEditor = document.querySelector("#color-adjust-rgb-editor");
  const rgbPicker = document.querySelector("#color-adjust-rgb-picker");
  const rgbInputs = [
    document.querySelector("#color-adjust-red"),
    document.querySelector("#color-adjust-green"),
    document.querySelector("#color-adjust-blue"),
  ];
  const rgbClose = document.querySelector("#color-adjust-rgb-close");
  const rgbSave = document.querySelector("#color-adjust-rgb-save");
  let data;
  let editedColour;
  let editedPaletteColour;
  let replacementHex = "#FFFFFF";
  let paletteSettings = {
    palette: [...DEFAULT_PALETTE],
    wheel_overrides: {},
  };
  let requestId = 0;

  const checkedValues = (container) => new Set(
    [...container.querySelectorAll("input:checked")].map((input) => input.value),
  );

  function updateParentCheckboxes() {
    const macroInputs = [...macroOptions.querySelectorAll("input")];
    allMacros.checked = macroInputs.length > 0 && macroInputs.every((input) => input.checked);
    allMacros.indeterminate = macroInputs.some((input) => input.checked) && !allMacros.checked;

    const fixtureInputs = [...fixtureOptions.querySelectorAll("input")];
    allFixtures.checked = fixtureInputs.length > 0 && fixtureInputs.every((input) => input.checked);
    allFixtures.indeterminate = fixtureInputs.some((input) => input.checked) && !allFixtures.checked;
    categoryOptions.querySelectorAll("input").forEach((categoryInput) => {
      const children = fixtureInputs.filter(
        (input) => input.dataset.category === categoryInput.value,
      );
      categoryInput.checked = children.length > 0 && children.every((input) => input.checked);
      categoryInput.indeterminate = children.some((input) => input.checked)
        && !categoryInput.checked;
    });
  }

  function renderTable() {
    rows.replaceChildren();
    if (!data) return;
    const selectedMacros = checkedValues(macroOptions);
    const selectedFixtures = checkedValues(fixtureOptions);
    const aggregate = new Map();
    data.usages.forEach((usage) => {
      if (!selectedMacros.has(usage.macro_path)
        || !selectedFixtures.has(usage.fixture_id)) return;
      const entry = aggregate.get(usage.value) || {
        ...usage,
        macroPaths: new Set(),
        fixtureIds: new Set(),
        occurrences: 0,
      };
      entry.macroPaths.add(usage.macro_path);
      entry.fixtureIds.add(usage.fixture_id);
      entry.occurrences += usage.occurrences;
      aggregate.set(usage.value, entry);
    });
    const macroByPath = new Map(data.macros.map((macro) => [
      macro.path,
      macro.phase || macro.name,
    ]));
    [...aggregate.values()]
      .sort((left, right) => left.hex.localeCompare(right.hex))
      .forEach((colour) => {
        const row = document.createElement("tr");
        const preview = document.createElement("td");
        const swatch = document.createElement("button");
        swatch.type = "button";
        swatch.className = "color-adjust-swatch";
        swatch.style.backgroundColor = colour.hex;
        swatch.title = text("Changer cette couleur", "Change this color");
        swatch.setAttribute("aria-label", swatch.title);
        swatch.addEventListener("click", () => openColourDialog(colour));
        preview.append(swatch, document.createTextNode(colour.hex));
        const value = document.createElement("td");
        value.innerHTML = `<span>${colour.rgb.join(", ")}</span><small>${colour.value}</small>`;
        const macros = document.createElement("td");
        macros.textContent = [...colour.macroPaths].map((path) => macroByPath.get(path)).join(", ");
        const fixtures = document.createElement("td");
        fixtures.textContent = [...colour.fixtureIds].map(
          (fixtureId) => data.fixtures.find((item) => item.fixture_id === fixtureId)?.label,
        ).join(", ");
        const occurrences = document.createElement("td");
        occurrences.textContent = String(colour.occurrences);
        row.append(preview, value, macros, fixtures, occurrences);
        rows.append(row);
      });
    status.textContent = aggregate.size
      ? text(
        `${aggregate.size} couleur(s) utilisée(s) par la sélection.`,
        `${aggregate.size} color(s) used by the selection.`,
      )
      : text("Aucune couleur pour cette sélection.", "No colors for this selection.");
  }

  function colourButton(colour, title, editTarget) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "color-adjust-colour-choice";
    button.style.backgroundColor = colour;
    button.dataset.colour = colour.toUpperCase();
    button.title = title;
    button.setAttribute("aria-label", title);
    button.addEventListener("click", () => selectReplacement(colour));
    button.addEventListener("dblclick", (event) => {
      event.preventDefault();
      openRgbEditor(editTarget, colour);
    });
    return button;
  }

  function selectReplacement(colour) {
    replacementHex = colour.toUpperCase();
    customColour.value = replacementHex.toLowerCase();
    dialog.querySelectorAll(".color-adjust-colour-choice").forEach((button) => {
      button.classList.toggle("selected", button.dataset.colour === replacementHex);
    });
  }

  function openColourDialog(colour) {
    editedColour = colour;
    dialogStatus.textContent = text(
      `Remplacement de ${colour.hex} dans la sélection courante.`,
      `Replacing ${colour.hex} in the current selection.`,
    );
    palette.replaceChildren(...paletteSettings.palette.map(
      (hex, index) => colourButton(hex, hex, { type: "palette", index }),
    ));
    const selectedFixtures = checkedValues(fixtureOptions);
    const exactColours = new Map();
    selectedFixtures.forEach((fixtureId) => {
      (data.wheel_colours?.[fixtureId] || []).forEach((wheelColour) => {
        const existing = exactColours.get(wheelColour.hex) || {
          ...wheelColour,
          fixtures: new Set(),
          keys: new Set(),
        };
        existing.fixtures.add(fixtureId);
        existing.keys.add(wheelColour.key);
        exactColours.set(wheelColour.hex, existing);
      });
    });
    wheelColours.replaceChildren(...[...exactColours.values()].map((wheelColour) =>
      colourButton(
        wheelColour.hex,
        `${wheelColour.name} · ${[...wheelColour.fixtures].join(", ")}`,
        { type: "wheel", keys: [...wheelColour.keys] },
      )));
    wheelEmpty.hidden = exactColours.size > 0;
    selectReplacement(colour.hex);
    if (!dialog.open) dialog.showModal();
  }

  function rgbToHex(values) {
    return `#${values.map(
      (value) => Math.max(0, Math.min(255, Number(value) || 0))
        .toString(16).padStart(2, "0"),
    ).join("")}`.toUpperCase();
  }

  function setRgbEditorColour(hex) {
    rgbPicker.value = hex.toLowerCase();
    [1, 3, 5].forEach((start, index) => {
      rgbInputs[index].value = String(Number.parseInt(hex.slice(start, start + 2), 16));
    });
  }

  function openRgbEditor(target, colour) {
    editedPaletteColour = target;
    setRgbEditorColour(colour);
    rgbEditor.hidden = false;
  }

  rgbPicker.addEventListener("input", () => setRgbEditorColour(rgbPicker.value));
  rgbInputs.forEach((input) => {
    input.addEventListener("input", () => {
      rgbPicker.value = rgbToHex(rgbInputs.map((item) => item.value)).toLowerCase();
    });
  });
  rgbClose.addEventListener("click", () => {
    rgbEditor.hidden = true;
  });
  rgbSave.addEventListener("click", async () => {
    if (!editedPaletteColour) return;
    const hex = rgbToHex(rgbInputs.map((input) => input.value));
    if (editedPaletteColour.type === "palette") {
      paletteSettings.palette[editedPaletteColour.index] = hex;
    } else {
      editedPaletteColour.keys.forEach((key) => {
        paletteSettings.wheel_overrides[key] = hex;
      });
    }
    rgbSave.disabled = true;
    try {
      paletteSettings = await savePalettes(paletteSettings);
      rgbEditor.hidden = true;
      await load();
      openColourDialog(editedColour);
      selectReplacement(hex);
    } catch (error) {
      dialogStatus.textContent = error.message;
    } finally {
      rgbSave.disabled = false;
    }
  });

  function signedArgb(hex) {
    const unsigned = (0xFF000000 | Number.parseInt(hex.slice(1), 16)) >>> 0;
    return unsigned > 0x7FFFFFFF ? unsigned - 0x100000000 : unsigned;
  }

  function renderOptions() {
    macroOptions.replaceChildren();
    categoryOptions.replaceChildren();
    fixtureOptions.replaceChildren();
    data.macros.forEach((macro) => {
      const option = checkbox(macro.path, macro.phase || macro.name);
      macroOptions.append(option.wrapper);
    });
    CATEGORY_ORDER.filter(
      (category) => data.fixtures.some((fixture) => fixture.category === category),
    ).forEach((category) => {
      const option = checkbox(category, category, "color-adjust-category");
      categoryOptions.append(option.wrapper);
    });
    data.fixtures.forEach((fixture) => {
      const option = checkbox(fixture.fixture_id, fixture.label);
      option.input.dataset.category = fixture.category;
      fixtureOptions.append(option.wrapper);
    });
    updateParentCheckboxes();
    renderTable();
  }

  async function load() {
    const groupKey = getGroupScenes()?.[0]?.group_key;
    const currentRequest = ++requestId;
    data = undefined;
    rows.replaceChildren();
    macroOptions.replaceChildren();
    categoryOptions.replaceChildren();
    fixtureOptions.replaceChildren();
    if (!groupKey) {
      status.textContent = text("Aucun groupe sélectionné.", "No group selected.");
      return;
    }
    status.textContent = text("Analyse des couleurs…", "Analysing colors…");
    try {
      const result = await loadGroupColours(groupKey);
      if (currentRequest !== requestId) return;
      data = result;
      renderOptions();
    } catch (error) {
      if (currentRequest !== requestId) return;
      status.textContent = error.message;
    }
  }

  function setOpen(visible) {
    panel.hidden = !visible;
    workspace.classList.toggle("color-adjust-open", visible);
    open.classList.toggle("active", visible);
    if (visible) {
      window.dispatchEvent(new CustomEvent("leftpanelopen", {
        detail: { panel: "color-adjust" },
      }));
      Promise.all([
        loadPalettes().then((settings) => { paletteSettings = settings; }),
        load(),
      ]).catch(() => {});
    }
    window.dispatchEvent(new Event("resize"));
  }

  allMacros.addEventListener("change", () => {
    macroOptions.querySelectorAll("input").forEach((input) => {
      input.checked = allMacros.checked;
    });
    updateParentCheckboxes();
    renderTable();
  });
  allFixtures.addEventListener("change", () => {
    fixtureOptions.querySelectorAll("input").forEach((input) => {
      input.checked = allFixtures.checked;
    });
    updateParentCheckboxes();
    renderTable();
  });
  macroOptions.addEventListener("change", () => {
    updateParentCheckboxes();
    renderTable();
  });
  fixtureOptions.addEventListener("change", () => {
    updateParentCheckboxes();
    renderTable();
  });
  categoryOptions.addEventListener("change", (event) => {
    const category = event.target.value;
    fixtureOptions.querySelectorAll("input").forEach((input) => {
      if (input.dataset.category === category) input.checked = event.target.checked;
    });
    updateParentCheckboxes();
    renderTable();
  });
  customColour.addEventListener("input", () => selectReplacement(customColour.value));
  apply.addEventListener("click", async () => {
    if (!editedColour) return;
    apply.disabled = true;
    dialogStatus.textContent = text("Enregistrement…", "Saving…");
    try {
      const result = await replaceGroupColour({
        group_key: data.group_key,
        old_value: editedColour.value,
        new_value: signedArgb(replacementHex),
        macro_paths: [...checkedValues(macroOptions)],
        fixture_ids: [...checkedValues(fixtureOptions)],
      });
      dialog.close();
      await load();
      window.dispatchEvent(new CustomEvent("groupcolourchange", {
        detail: { replacements: result.replacements },
      }));
    } catch (error) {
      dialogStatus.textContent = error.message;
    } finally {
      apply.disabled = false;
    }
  });
  open.addEventListener("click", () => setOpen(true));
  close.addEventListener("click", () => setOpen(false));
  window.addEventListener("groupchange", () => {
    if (!panel.hidden) load();
  });
  window.addEventListener("languagechange", () => {
    if (!panel.hidden && data) renderTable();
  });
  window.addEventListener("leftpanelopen", (event) => {
    if (event.detail?.panel !== "color-adjust" && !panel.hidden) setOpen(false);
  });
}
