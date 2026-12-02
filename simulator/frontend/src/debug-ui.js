import { t } from "./i18n.js?v=20260802-41";

export function setupDebugUi({ fixtureIds, loadXml, onSelect, isHidden }) {
  const panel = document.querySelector("#debug-panel");
  const toggle = document.querySelector("#debug-toggle");
  const close = document.querySelector("#debug-close");
  const select = document.querySelector("#debug-fixture-select");
  const filename = document.querySelector("#debug-filename");
  const code = document.querySelector("#debug-xml");
  const workspace = document.querySelector(".workspace");
  let selectedFixtureId = fixtureIds[0];
  let requestId = 0;
  let fixtureEntries = fixtureIds;

  function setFixtures(entries) {
    // A response started for the previous macro must never repaint this panel.
    requestId += 1;
    fixtureEntries = entries;
    const fixtures = entries.map((entry) => typeof entry === "string"
      ? { fixture_id: entry, filename: entry }
      : entry);
    const uniqueFixtures = [...new Map(
      fixtures.map((fixture) => [fixture.fixture_id, fixture]),
    ).values()].sort(compareFixtureIds);
    const uniqueIds = uniqueFixtures.map((fixture) => fixture.fixture_id);
    const visible = uniqueFixtures.filter(
      (fixture) => !isHidden?.(fixture.fixture_id),
    );
    const hidden = uniqueFixtures.filter(
      (fixture) => isHidden?.(fixture.fixture_id),
    );
    const nodes = visible.map((fixture) =>
      new Option(fixture.filename, fixture.fixture_id));
    if (hidden.length) {
      const hiddenGroup = document.createElement("optgroup");
      hiddenGroup.label = "Hidden";
      hiddenGroup.className = "fixture-hidden-group";
      hiddenGroup.append(...hidden.map((fixture) => {
        const option = new Option(fixture.filename, fixture.fixture_id);
        option.className = "fixture-hidden-option";
        return option;
      }));
      nodes.push(hiddenGroup);
    }
    select.replaceChildren(...nodes);
    if (!uniqueIds.includes(selectedFixtureId)) selectedFixtureId = uniqueIds[0];
    if (selectedFixtureId) select.value = selectedFixtureId;
  }

  async function refresh() {
    if (panel.hidden || !selectedFixtureId) return;
    const currentRequest = ++requestId;
    filename.textContent = t("loading");
    code.textContent = "";
    try {
      const result = await loadXml(selectedFixtureId);
      if (currentRequest !== requestId) return;
      filename.textContent = result.filename;
      renderXmlWithColourSwatches(code, result.xml);
    } catch (error) {
      if (currentRequest !== requestId) return;
      filename.textContent = t("xmlUnavailable");
      code.textContent = error.message;
    }
  }

  function selectFixture(fixtureId) {
    if (!fixtureId) return;
    selectedFixtureId = fixtureId;
    if ([...select.options].some((option) => option.value === fixtureId)) {
      select.value = fixtureId;
    }
    refresh();
  }

  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    workspace.classList.toggle("debug-open", !panel.hidden);
    toggle.classList.toggle("active", !panel.hidden);
    if (!panel.hidden) {
      window.dispatchEvent(new CustomEvent("leftpanelopen", {
        detail: { panel: "debug" },
      }));
      refresh();
    }
    window.dispatchEvent(new Event("resize"));
  });
  window.addEventListener("leftpanelopen", (event) => {
    if (event.detail?.panel !== "debug" && !panel.hidden) {
      panel.hidden = true;
      workspace.classList.remove("debug-open");
      toggle.classList.remove("active");
      window.dispatchEvent(new Event("resize"));
    }
  });
  close.addEventListener("click", () => {
    panel.hidden = true;
    workspace.classList.remove("debug-open");
    toggle.classList.remove("active");
    window.dispatchEvent(new Event("resize"));
  });
  select.addEventListener("change", () => {
    selectedFixtureId = select.value;
    onSelect?.(selectedFixtureId);
    refresh();
  });

  setFixtures(fixtureIds);
  return {
    refresh,
    selectFixture,
    setFixtures,
    refreshList: () => setFixtures(fixtureEntries),
  };
}

function renderXmlWithColourSwatches(code, xml) {
  const fragment = document.createDocumentFragment();
  const colourAttribute = /(colour(?:left|right)\s*=\s*")(-?\d+)(")/gi;
  let cursor = 0;
  for (const match of xml.matchAll(colourAttribute)) {
    fragment.append(document.createTextNode(
      xml.slice(cursor, match.index) + match[1] + match[2],
    ));
    const swatch = document.createElement("span");
    const colour = decodePioneerColour(Number(match[2]));
    swatch.className = "debug-colour-swatch";
    swatch.style.backgroundColor = colour;
    swatch.title = colour.toUpperCase();
    swatch.setAttribute("aria-label", colour.toUpperCase());
    fragment.append(swatch, document.createTextNode(match[3]));
    cursor = match.index + match[0].length;
  }
  fragment.append(document.createTextNode(xml.slice(cursor)));
  code.replaceChildren(fragment);
}

function decodePioneerColour(value) {
  const rgb = value >>> 0;
  return `#${(rgb & 0xFFFFFF).toString(16).padStart(6, "0")}`;
}

function compareFixtureIds(left, right) {
  const order = { mh: 0, par: 1, bar: 2, strobe: 3, mirrorball: 4, truss: 5 };
  const [leftType, leftIndex = "0"] = left.fixture_id.split("-");
  const [rightType, rightIndex = "0"] = right.fixture_id.split("-");
  return (order[leftType] ?? 99) - (order[rightType] ?? 99)
    || Number(leftIndex) - Number(rightIndex)
    || left.fixture_id.localeCompare(right.fixture_id, undefined, {
      numeric: true,
    });
}
