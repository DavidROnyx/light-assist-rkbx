import { localText } from "./i18n.js?v=20260811-66";

const CATEGORY_ORDER = ["PAR", "MH", "BAR", "MIRRORBALL", "EFFECT", "STROBE"];

export function renderFixtureActivity(container, fixtures, selectedIds, onChange, renderOptions = {}) {
  const profiles = fixtureProfiles(fixtures);
  const selected = new Set(selectedIds);
  const availableIds = renderOptions.availableIds ? new Set(renderOptions.availableIds) : null;
  const profileAvailableIds = (profile) => availableIds ? profile.ids.filter((id) => availableIds.has(id)) : profile.ids;
  const orderedIds = renderOptions.showOrder ? (renderOptions.orderedIds || [...selected]) : [];
  const orderById = new Map(orderedIds.map((id, index) => [id, index + 1]));
  container.classList.add("fixture-activity-selector");
  const title = document.createElement("h3");
  title.textContent = localText("Fixtures", "Fixtures");
  const allAvailableIds = profiles.flatMap(profileAvailableIds);
  const all = checkbox(localText("Toutes les fixtures", "All fixtures"),
    allAvailableIds.length > 0 && allAvailableIds.every((id) => selected.has(id)));
  all.label.className = "color-adjust-select-all";
  all.input.disabled = allAvailableIds.length === 0;
  all.label.classList.toggle("fixture-option-unavailable", all.input.disabled);
  all.input.indeterminate = allAvailableIds.some((id) => selected.has(id)) && !all.input.checked;
  all.input.addEventListener("change", () => commit(allAvailableIds, all.input.checked));
  container.replaceChildren(title, all.label);
  const categories = document.createElement("div");
  categories.className = "color-adjust-category-grid";
  orderedCategories(profiles).forEach((category) => {
    const members = profiles.filter((profile) => profile.category === category);
    const memberIds = members.flatMap(profileAvailableIds);
    const option = checkbox(categoryLabel(category), memberIds.length > 0 && memberIds.every((id) => selected.has(id)));
    option.label.className = "color-adjust-category";
    option.input.disabled = memberIds.length === 0;
    option.label.classList.toggle("fixture-option-unavailable", option.input.disabled);
    option.input.indeterminate = memberIds.some((id) => selected.has(id)) && !option.input.checked;
    option.input.addEventListener("change", () => commit(memberIds, option.input.checked));
    categories.append(option.label);
  });
  container.append(categories);
  const options = document.createElement("div");
  options.className = "color-adjust-option-grid";
  profiles.forEach((profile) => {
    const selectableIds = profileAvailableIds(profile);
    const option = checkbox(profile.label, selectableIds.length > 0 && selectableIds.every((id) => selected.has(id)));
    option.input.disabled = selectableIds.length === 0;
    option.label.classList.toggle("fixture-option-unavailable", option.input.disabled);
    const indices = profile.ids.filter((id) => selected.has(id) && orderById.has(id)).map((id) => orderById.get(id));
    if (renderOptions.showOrder && indices.length) option.label.append(node("span", "fixture-order-index", indices.join(", ")));
    option.input.indeterminate = selectableIds.some((id) => selected.has(id)) && !option.input.checked;
    option.input.addEventListener("change", () => commit(selectableIds, option.input.checked));
    options.append(option.label);
  });
  container.append(options);

  function commit(ids, checked) {
    ids.forEach((id) => checked ? selected.add(id) : selected.delete(id));
    onChange(new Set(selected));
  }
}

function node(tag, className, text = "") { const element = document.createElement(tag); element.className = className; element.textContent = text; return element; }

export function fixtureProfiles(fixtures) {
  const profiles = new Map();
  fixtures.forEach((fixture) => {
    const label = fixture.label || fixture.display_name || fixture.fixture_id;
    const category = fixture.category || "EFFECT";
    const key = fixture.profile_id || `${category}:${normaliseLabel(label)}`;
    const profile = profiles.get(key) || { key, label, category, ids: [] };
    const ids = fixture.selection_ids || [fixture.fixture_id];
    ids.forEach((id) => { if (!profile.ids.includes(id)) profile.ids.push(id); });
    profiles.set(key, profile);
  });
  return [...profiles.values()].sort((left, right) => categoryIndex(left.category) - categoryIndex(right.category) || left.label.localeCompare(right.label, undefined, { numeric: true }));
}

function orderedCategories(profiles) {
  return [...new Set([...profiles.map((profile) => profile.category), "EFFECT"])].sort((left, right) => categoryIndex(left) - categoryIndex(right) || left.localeCompare(right));
}
function categoryLabel(category) { return category === "MIRRORBALL" ? "BALL" : category; }
function categoryIndex(category) { const index = CATEGORY_ORDER.indexOf(category); return index < 0 ? CATEGORY_ORDER.length : index; }
function normaliseLabel(label) { return label.trim().replace(/\s*#\d+$/u, "").replace(/\s+/gu, " ").toLocaleUpperCase(); }
function checkbox(text, checked) { const label = document.createElement("label"); const input = document.createElement("input"); input.type = "checkbox"; input.checked = checked; label.append(input, document.createTextNode(text)); return { label, input }; }
