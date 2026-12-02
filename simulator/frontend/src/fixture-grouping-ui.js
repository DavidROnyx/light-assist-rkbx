import { localText } from "./i18n.js?v=20260811-67";
import { renderFixtureActivity } from "./fixture-activity.js?v=20260811-7";

const FIXTURE_GROUP_COUNT = 16;

export function setupFixtureGroupingUi({ loadFixtures, loadGroups, saveGroups }) {
  const selection = document.querySelector("#setup-fixture-grouping-selection");
  const groupList = document.querySelector("#setup-fixture-grouping-groups");
  const assign = document.querySelector("#setup-fixture-grouping-assign");
  const remove = document.querySelector("#setup-fixture-grouping-delete");
  const name = document.querySelector("#setup-fixture-grouping-name");
  const confirm = document.querySelector("#setup-fixture-grouping-confirm");
  const message = document.querySelector("#setup-fixture-grouping-message");
  let fixtures = [];
  let groups = [];
  let pendingGroupId;
  const selectedFixtureIds = new Set();
  const selectedGroupIds = new Set();

  async function load() {
    message.textContent = "";
    try {
      [fixtures, groups] = await Promise.all([loadFixtures(), loadGroups()]);
      selectedFixtureIds.clear();
      selectedGroupIds.clear();
      cancelAssignment();
      render();
    } catch (error) {
      message.textContent = error.message;
    }
  }

  function groupMap() {
    const result = new Map(groups.map((group) => [group.group_id, group]));
    for (let index = 1; index <= FIXTURE_GROUP_COUNT; index += 1) {
      const groupId = `G${index}`;
      if (!result.has(groupId)) result.set(groupId, { group_id: groupId, name: "", fixture_ids: [] });
    }
    groups = [...result.values()].sort((left, right) => left.group_id.localeCompare(right.group_id));
    return result;
  }

  function render() {
    renderFixtureActivity(selection, fixtures, selectedFixtureIds, (selected) => {
      selectedFixtureIds.clear();
      selected.forEach((fixtureId) => selectedFixtureIds.add(fixtureId));
      selectedGroupIds.clear();
      render();
    });
    const availableGroups = groupMap();
    groupList.replaceChildren(...Array.from({ length: FIXTURE_GROUP_COUNT }, (_, index) => {
      const groupId = `G${index + 1}`;
      const group = availableGroups.get(groupId);
      const button = document.createElement("button");
      button.type = "button";
      const label = document.createElement("strong");
      label.textContent = group.name || groupId;
      const count = document.createElement("span");
      count.textContent = String(group.fixture_ids.length);
      button.append(label, count);
      button.disabled = group.fixture_ids.length === 0;
      button.classList.toggle("active", selectedGroupIds.has(groupId));
      button.addEventListener("click", () => toggleGroup(group));
      return button;
    }));
    assign.disabled = selectedFixtureIds.size === 0 || ![...availableGroups.values()].some((group) => group.fixture_ids.length === 0);
    remove.disabled = selectedGroupIds.size === 0;
  }

  function toggleGroup(group) {
    if (selectedGroupIds.has(group.group_id)) {
      selectedGroupIds.delete(group.group_id);
      group.fixture_ids.forEach((fixtureId) => selectedFixtureIds.delete(fixtureId));
    } else {
      selectedGroupIds.add(group.group_id);
      group.fixture_ids.forEach((fixtureId) => selectedFixtureIds.add(fixtureId));
    }
    render();
  }

  function beginAssignment() {
    const emptyGroup = [...groupMap().values()].find((group) => group.fixture_ids.length === 0);
    if (!emptyGroup || !selectedFixtureIds.size) return;
    pendingGroupId = emptyGroup.group_id;
    name.value = "";
    name.placeholder = emptyGroup.group_id;
    name.hidden = false;
    confirm.hidden = false;
    name.focus();
  }

  function cancelAssignment() {
    pendingGroupId = undefined;
    name.hidden = true;
    confirm.hidden = true;
  }

  async function confirmAssignment() {
    const groupName = name.value.trim();
    if (!pendingGroupId || !groupName) {
      message.textContent = localText("Saisissez un nom de groupe.", "Enter a group name.");
      name.focus();
      return;
    }
    const group = groupMap().get(pendingGroupId);
    group.name = groupName;
    group.fixture_ids = [...selectedFixtureIds];
    selectedFixtureIds.clear();
    cancelAssignment();
    await persist();
  }

  async function deleteGroups() {
    if (!selectedGroupIds.size) return;
    const availableGroups = groupMap();
    selectedGroupIds.forEach((groupId) => {
      const group = availableGroups.get(groupId);
      group.name = "";
      group.fixture_ids = [];
    });
    selectedGroupIds.clear();
    selectedFixtureIds.clear();
    await persist();
  }

  async function persist() {
    try {
      groups = await saveGroups(groups);
      message.textContent = "";
      render();
      window.dispatchEvent(new CustomEvent("fixturegroupschange"));
    } catch (error) {
      message.textContent = error.message;
    }
  }

  assign.addEventListener("click", beginAssignment);
  confirm.addEventListener("click", confirmAssignment);
  remove.addEventListener("click", deleteGroups);
  name.addEventListener("keydown", (event) => {
    if (event.key === "Enter") confirmAssignment();
    if (event.key === "Escape") cancelAssignment();
  });

  return { load };
}
