(() => {
  const editor = document.querySelector(".profile-editor");
  const fields = editor.elements;
  const links = editor.querySelectorAll(".profile-tabs a");
  const panels = editor.querySelectorAll("section");

  function activate(id) {
    if (!Array.from(panels).some(panel => panel.id === id)) id = "personal";
    panels.forEach(panel => { panel.hidden = panel.id !== id; });
    links.forEach(link => {
      if (link.hash === "#" + id) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
  }
  links.forEach(link => link.addEventListener("click", event => {
    event.preventDefault();
    history.replaceState(null, "", link.hash);
    activate(link.hash.slice(1));
  }));
  activate(editor.querySelector(".errorlist")?.closest("section")?.id || location.hash.slice(1));

  function syncAddress() {
    for (const name of ["address", "region", "province", "municipality", "telephone"]) {
      const current = fields["current_" + name];
      current.readOnly = fields.same_address.checked;
      if (current.readOnly) current.value = fields[name].value;
    }
  }
  editor.addEventListener("input", syncAddress);
  fields.same_address.addEventListener("change", syncAddress);
  syncAddress();

  function syncSuffix() {
    fields.suffix.disabled = fields.no_suffix.checked;
  }
  if (fields.no_suffix) {
    fields.no_suffix.addEventListener("change", syncSuffix);
    syncSuffix();
  }

  fields.birthdate.max = editor.dataset.today;
  function updateAge() {
    const born = fields.birthdate.value;
    const today = editor.dataset.today;
    document.getElementById("profile-age").value = born && born <= today
      ? Number(today.slice(0, 4)) - Number(born.slice(0, 4)) - Number(today.slice(5) < born.slice(5))
      : "";
  }
  fields.birthdate.addEventListener("input", updateAge);
  updateAge();
})();
