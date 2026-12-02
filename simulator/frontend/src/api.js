// WKWebView est plus strict que les navigateurs classiques sur certaines URL
// relatives passées à fetch(). L'application desktop est toujours servie par
// le backend HTTP local : utiliser une base absolue évite une DOMException
// avant même l'envoi de la requête.
const API = `${window.location.protocol}//${window.location.host}/api`;

async function request(path, options = {}) {
  const response = await fetch(`${API}${path}`, options);
  const contentType = response.headers.get("content-type") || "";
  let payload = null;
  if (response.status !== 204) {
    if (contentType.includes("application/json")) {
      payload = await response.json();
    } else {
      payload = await response.text();
    }
  }
  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" ? payload.detail : payload;
    const error = new Error(detail || response.statusText);
    error.status = response.status;
    throw error;
  }
  return payload;
}

export const listScenes = () => request("/scenes");
export const renameSceneGroup = (currentName, nextName) => request("/scenes/groups/rename", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current_name: currentName, next_name: nextName }) });
export const removeSceneGroup = (groupName) => request(`/scenes/groups/${encodeURIComponent(groupName)}`, { method: "DELETE" });
export const removeSceneMacro = (path) => request("/scenes/macros/remove", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
export const getSceneGroupColours = (groupKey) => request(`/scenes/groups/colours?group_key=${encodeURIComponent(groupKey)}`);
export const replaceSceneGroupColour = (payload) => request("/scenes/groups/colours", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
export const getColourPalettes = () => request("/colour-palettes");
export const saveColourPalettes = (payload) => request("/colour-palettes", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
export const saveAllXmlFiles = () => request("/scenes/source/save", { method: "POST" });
export const saveAllXmlFilesAs = (path) => request("/scenes/source/save-as", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
export const getSceneSourceStatus = () => request("/scenes/source/status");
export const exportToRekordbox = () => request("/scenes/source/export-rekordbox", { method: "POST" });
export const getRekordboxMacroAssignments = () => request("/rekordbox/macro-assignments");
export const publishRekordboxMacroAssignments = (assignments) => request("/rekordbox/macro-assignments", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ assignments }) });
export const setSceneSource = (path) => request("/scenes/source", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
export const uploadSceneDatabase = (file) => request("/scenes/source/database", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
export const loadDefaultRekordboxDatabase = () => request("/scenes/source/rekordbox", { method: "POST" });
export const uploadSceneXmlFiles = (files) => request("/scenes/source/xml", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ files }) });
export const getAbout = () => request("/about", { cache: "no-store" });
export const getPreferences = () => request("/preferences");
export const getStorageStatus = () => request("/storage");
export const migrateStorage = (path) => request("/storage/migrate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
export const savePreferences = (preferences) => request("/preferences", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(preferences) });
export const getOscStatus = () => request("/osc/status");
export const getRemoteStatus = () => request("/remote/status");
export const getRekordboxPaths = () => request("/rekordbox/paths");
export const loadScene = (path) => request("/scenes/load", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) });
export const getDebugFixtures = () => request("/scenes/debug");
export const getFixtureXml = (fixtureId) => request(`/scenes/debug/${encodeURIComponent(fixtureId)}`);
export const getMacroEditorDocument = (fixtureId) => request(`/scenes/editor/${encodeURIComponent(fixtureId)}`);
export const saveMacroEditorDocument = (fixtureId, document) => request(`/scenes/editor/${encodeURIComponent(fixtureId)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(document) });
export const getMacroGroups = () => request("/scenes/composition/groups");
export const saveMacroGroups = (groups) => request("/scenes/composition/groups", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(groups) });
export const createMovementPreset = (preset, block) => request("/scenes/editor-tools/movement-preset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset, block }) });
export const getFrame = (time, bpm) => request(`/scenes/frame?time=${time}&bpm=${bpm}`);
export const getPlacements = () => request("/placements");
export const loadPlacements = (profile) => request("/placements", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(profile) });
export const savePlacement = (placement) => request(`/placements/${placement.fixture_id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(placement) });
export const orientPlacement = (fixtureId, target) => request(`/placements/${fixtureId}/orient`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ target }) });
export const getDmxStatus = () => request("/dmx/status");
export const getDmxDimmers = () => request("/dmx/dimmers");
export const saveDmxDimmers = (levels) => request("/dmx/dimmers", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(levels) });
export const connectDmx = () => request("/dmx/connect", { method: "POST" });
export const testDmxConnection = (configuration) => request("/dmx/test", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(configuration) });
export const disconnectDmx = () => request("/dmx/disconnect", { method: "POST" });
export const blackoutDmx = () => request("/dmx/blackout", { method: "POST" });
export const updateMovingHeadTest = (payload) => request("/dmx/moving-head-test", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
export const stopMovingHeadTest = () => request("/dmx/moving-head-test", { method: "DELETE" });
export const getDmxUniverses = () => request("/dmx/universes");
export const getDmxInterface = () => request("/dmx/interfaces");
export const listOpenDmxUsbDevices = () => request("/dmx/usb/devices");
export const saveDmxInterface = (configuration) => request("/dmx/interface", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(configuration) });
export const listFixtureProfiles = () => request("/fixture-profiles");
export const getDmxPatch = () => request("/dmx/patch");
export const getVisualRig = () => request("/visual-rig");
export const getDmxGobos = () => request("/dmx/gobos");
export const uploadGoboImage = (entryId, wheel, slot, file) => request(`/dmx/patch/gobos/${encodeURIComponent(entryId)}/${wheel}/${slot}`, { method: "PUT", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file });
export const deleteGoboImage = (entryId, wheel, slot) => request(`/dmx/patch/gobos/${encodeURIComponent(entryId)}/${wheel}/${slot}`, { method: "DELETE" });
export const goboImageUrl = (entryId, wheel, slot, cacheKey = "") => `${API}/dmx/patch/gobos/${encodeURIComponent(entryId)}/${wheel}/${slot}${cacheKey ? `?v=${encodeURIComponent(cacheKey)}` : ""}`;
export const saveDmxPatch = (patch) => request("/dmx/patch", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
export const validateDmxPatch = (patch) => request("/dmx/patch/validate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
export const autoAddressDmxPatch = (universe, channelCount, patch) => request("/dmx/patch/auto-address", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ universe, channel_count: channelCount, patch }) });
export const importRekordboxDmxPatch = () => request("/dmx/patch/import/rekordbox", { method: "POST" });
export const getDirectControls = () => request("/rekordbox/direct-control");
export const publishDirectControls = (payload) => request("/rekordbox/direct-control", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
export const toggleDirectControl = (button, active) => request(`/rekordbox/direct-control/${button}/toggle`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ active }) });
export const play = (speed, loop) => request(`/playback/play?speed=${speed}&loop=${loop}`, { method: "POST" });
export const pause = () => request("/playback/pause", { method: "POST" });
export const stop = () => request("/playback/stop", { method: "POST" });
export const seek = (time) => request(`/playback/seek?time=${time}`, { method: "POST" });

export function openPlaybackSocket({ bpm, fps, onFrame, onClose }) {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${window.location.host}/ws/playback?bpm=${bpm}&fps=${fps}`);
  socket.onmessage = (event) => onFrame(JSON.parse(event.data));
  socket.onclose = () => onClose?.();
  return socket;
}
