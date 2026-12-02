export function setupDmxDimmer({
  loadLevels,
  saveLevels,
}) {
  const workspace = document.querySelector(".workspace");
  const panel = document.querySelector("#dmx-dimmer-panel");
  const open = document.querySelector("#dmx-dimmer-open");
  const close = document.querySelector("#dmx-dimmer-close");
  const message = document.querySelector("#dmx-dimmer-message");
  const controls = [...panel.querySelectorAll("[data-dmx-dimmer]")];
  let levels = Object.fromEntries(
    controls.map((control) => [control.dataset.dmxDimmer, 1]),
  );
  let saveTimer;

  function render() {
    controls.forEach((control) => {
      const percent = Math.round((levels[control.dataset.dmxDimmer] ?? 1) * 100);
      control.value = String(percent);
      control.closest("span").querySelector("output").value = `${percent}%`;
    });
  }

  function setOpen(visible) {
    panel.hidden = !visible;
    workspace.classList.toggle("dimmer-open", visible);
    if (visible) {
      workspace.classList.add("panel-hidden");
      window.dispatchEvent(new Event("resize"));
    }
  }

  async function load() {
    try {
      levels = await loadLevels();
      render();
      message.textContent = "";
    } catch (error) {
      message.textContent = error.message;
    }
  }

  function scheduleSave() {
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(async () => {
      try {
        levels = await saveLevels(levels);
        message.textContent = "";
      } catch (error) {
        message.textContent = error.message;
      }
    }, 120);
  }

  controls.forEach((control) => {
    control.addEventListener("input", () => {
      levels[control.dataset.dmxDimmer] = Number(control.value) / 100;
      render();
      scheduleSave();
    });
  });
  open.addEventListener("click", () => {
    setOpen(true);
    load();
  });
  close.addEventListener("click", () => setOpen(false));
  document.querySelector("#placement-panel-show").addEventListener(
    "click",
    () => setOpen(false),
  );
  window.addEventListener("dmxstatuschange", (event) => {
    const outputDisabled = event.detail?.status?.interface_type === "disabled";
    open.hidden = outputDisabled;
    if (outputDisabled) setOpen(false);
  });
  render();
}
