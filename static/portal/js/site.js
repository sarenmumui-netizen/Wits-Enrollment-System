document.addEventListener("DOMContentLoaded", function () {
  const loginForm = document.getElementById("login-form");
  if (loginForm) {
    loginForm.addEventListener("reset", function () {
      // Django repopulates the identifier after an unsuccessful login.
      loginForm.elements.identifier.defaultValue = "";
      loginForm.elements.password.defaultValue = "";
    });
  }

  const toggle = document.querySelector("[data-sidebar-toggle]");
  if (toggle) toggle.addEventListener("click", function () { document.body.classList.toggle("sidebar-open"); });

  document.querySelectorAll(".password-toggle").forEach(function (button) {
    button.addEventListener("click", function () {
      const input = button.parentElement.querySelector("input");
      if (!input) return;
      input.type = input.type === "password" ? "text" : "password";
      button.innerHTML = input.type === "password" ? '<i class="fa-regular fa-eye"></i>' : '<i class="fa-regular fa-eye-slash"></i>';
    });
  });

  document.querySelectorAll("table.sortable th[data-sort]").forEach(function (header) {
    header.addEventListener("click", function () {
      const table = header.closest("table");
      const body = table.querySelector("tbody");
      const index = Array.from(header.parentElement.children).indexOf(header);
      const direction = header.dataset.direction === "asc" ? "desc" : "asc";
      header.dataset.direction = direction;
      Array.from(body.rows).sort(function (a, b) {
        const left = a.cells[index] ? a.cells[index].textContent.trim() : "";
        const right = b.cells[index] ? b.cells[index].textContent.trim() : "";
        const leftNumber = Number(left.replace(/[^\d.-]/g, ""));
        const rightNumber = Number(right.replace(/[^\d.-]/g, ""));
        const result = !Number.isNaN(leftNumber) && !Number.isNaN(rightNumber)
          ? leftNumber - rightNumber : left.localeCompare(right, undefined, { numeric: true, sensitivity: "base" });
        return direction === "asc" ? result : -result;
      }).forEach(function (row) { body.appendChild(row); });
    });
  });

  const events = document.querySelectorAll(".schedule-event");
  events.forEach(function (event) {
    const start = event.dataset.start.split(":").map(Number);
    const end = event.dataset.end.split(":").map(Number);
    const startMinutes = start[0] * 60 + start[1] - 7 * 60;
    const duration = end[0] * 60 + end[1] - start[0] * 60 - start[1];
    event.style.top = (startMinutes / 840 * 100) + "%";
    event.style.height = "calc(" + (duration / 840 * 100) + "% - 2px)";
  });

  document.querySelectorAll(".cluster-tab").forEach(function (button) {
    button.addEventListener("click", function () {
      const active = button.classList.contains("active");
      document.querySelectorAll(".cluster-tab").forEach(function (tab) { tab.classList.remove("active"); });
      if (active) {
        events.forEach(function (event) { event.hidden = false; });
        return;
      }
      button.classList.add("active");
      events.forEach(function (event) { event.hidden = event.dataset.cluster !== button.dataset.cluster; });
    });
  });
});
