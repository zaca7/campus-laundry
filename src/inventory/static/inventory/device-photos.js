const dialog = document.querySelector("[data-photo-dialog]");

if (dialog) {
  const dialogImage = dialog.querySelector("[data-photo-dialog-image]");
  const caption = dialog.querySelector("[data-photo-dialog-caption]");
  const closeButton = dialog.querySelector("[data-photo-dialog-close]");

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-device-photo]");
    if (!trigger || !dialogImage || !caption) return;
    const photo = trigger.querySelector("img");
    if (!photo) return;
    dialogImage.src = photo.currentSrc || photo.src;
    dialogImage.alt = photo.alt;
    caption.textContent = trigger.dataset.photoCaption || photo.alt;
    dialog.showModal();
  });

  closeButton?.addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}
