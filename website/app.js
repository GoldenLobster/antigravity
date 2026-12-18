(function () {
  "use strict";

  // Distribution tab switcher
  const tabs = document.querySelectorAll(".tab");
  const panels = document.querySelectorAll(".tab-panel");

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.getAttribute("data-tab");
      tabs.forEach((t) => {
        const isActive = t === tab;
        t.classList.toggle("active", isActive);
        t.setAttribute("aria-selected", String(isActive));
      });
      panels.forEach((panel) => {
        panel.classList.toggle("active", panel.id === `tab-${target}`);
      });
    });
  });

  // Load real release metadata from data/releases.json (never fabricate values)
  const setText = (id, value) => {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  };

  async function loadReleaseStatus() {
    const candidates = ["./data/releases.json", "../data/releases.json"];
    let data = null;
    for (const url of candidates) {
      try {
        const resp = await fetch(url, { cache: "no-store" });
        if (resp.ok) {
          data = await resp.json();
          break;
        }
      } catch (_err) {
        // Try next candidate path
      }
    }

    if (!data || !data.current_release) {
      ["st-version", "st-build", "st-arches", "st-checked", "st-mode", "st-status"].forEach((id) =>
        setText(id, "Unavailable")
      );
      const errBox = document.getElementById("status-error");
      if (errBox) {
        errBox.textContent =
          "Live release metadata (data/releases.json) could not be loaded from this environment.";
        errBox.classList.remove("hidden");
      }
      return;
    }

    const cur = data.current_release;
    setText("st-version", cur.version || "Unknown");
    setText("st-build", cur.build_id || "Unknown");
    setText("st-arches", Array.isArray(cur.architectures) ? cur.architectures.join(", ") : "Unknown");
    setText("st-checked", data.last_checked_at || cur.published_at || "Unknown");
    setText(
      "st-mode",
      cur.distribution_mode === "recipe_and_local_build"
        ? "Direct-from-Google Local Build (Zero Binary Mirroring)"
        : cur.distribution_mode || "Unknown"
    );
    setText("st-status", cur.status || "Unknown");
  }

  loadReleaseStatus();
})();
