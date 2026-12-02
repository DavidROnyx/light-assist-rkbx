export function setupAboutUi({ loadAbout }) {
  const trigger = document.querySelector("#about-open");
  const dialog = document.querySelector("#about-dialog");
  const close = document.querySelector("#about-close");
  const version = document.querySelector("#about-version");
  const designer = document.querySelector("#about-designer");
  const startup = document.querySelector("#startup-screen");
  const startupVersion = document.querySelector("#startup-version");
  const startupDesigner = document.querySelector("#startup-designer");
  let metadataPromise;

  async function loadMetadata() {
    if (metadataPromise) return metadataPromise;
    metadataPromise = loadAbout();
    try {
      const metadata = await metadataPromise;
      version.textContent = metadata.version;
      designer.textContent = metadata.designer;
      startupVersion.textContent = metadata.version;
      startupDesigner.textContent = metadata.designer;
      return metadata;
    } catch {
      version.textContent = "—";
      startupVersion.textContent = "—";
      return undefined;
    }
  }

  function open() {
    dialog.showModal();
    loadMetadata();
  }

  loadMetadata();
  window.setTimeout(() => startup.classList.add("closing"), 3000);
  window.setTimeout(() => {
    startup.hidden = true;
  }, 3500);

  trigger.addEventListener("click", open);
  close.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}
