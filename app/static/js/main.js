document.addEventListener("DOMContentLoaded", () => {
  // 1. Theme toggle (Light / Optional Dark theme)
  const root = document.documentElement;
  const savedTheme = localStorage.getItem("rc_theme") || "light";
  if (savedTheme === "dark") {
    root.setAttribute("data-theme", "dark");
  }
  const themeBtn = document.getElementById("themeToggleBtn");
  if (themeBtn) {
    const syncIcon = () => {
      const isDark = root.getAttribute("data-theme") === "dark";
      themeBtn.innerHTML = isDark
        ? '<i class="bi bi-sun-fill" aria-hidden="true"></i>'
        : '<i class="bi bi-moon-stars-fill" aria-hidden="true"></i>';
      themeBtn.setAttribute("aria-label", isDark ? "Switch to light theme" : "Switch to dark theme");
    };
    syncIcon();
    themeBtn.addEventListener("click", () => {
      const isDark = root.getAttribute("data-theme") === "dark";
      if (isDark) {
        root.removeAttribute("data-theme");
        localStorage.setItem("rc_theme", "light");
      } else {
        root.setAttribute("data-theme", "dark");
        localStorage.setItem("rc_theme", "dark");
      }
      syncIcon();
    });
  }

  // 2. Dependent India Location Dropdowns (State -> District -> Taluk -> Village/City)
  async function loadChildLocations(parentId, targetSelect, defaultLabel) {
    if (!targetSelect) return;
    targetSelect.innerHTML = `<option value="">${defaultLabel}</option>`;
    if (!parentId) {
      targetSelect.dispatchEvent(new Event("change"));
      return;
    }
    try {
      const resp = await fetch(`/api/locations?parent_id=${encodeURIComponent(parentId)}`);
      if (!resp.ok) return;
      const data = await resp.json();
      (data.locations || []).forEach((loc) => {
        const opt = document.createElement("option");
        opt.value = loc.id;
        opt.textContent = loc.name;
        targetSelect.appendChild(opt);
      });
    } catch (err) {
      console.error("Location fetch failed:", err);
    }
  }

  document.querySelectorAll("[data-location-group]").forEach((group) => {
    const stateSel = group.querySelector('[data-loc-level="state"]');
    const distSel = group.querySelector('[data-loc-level="district"]');
    const talukSel = group.querySelector('[data-loc-level="taluk"]');
    const villageSel = group.querySelector('[data-loc-level="village"]');

    if (stateSel && distSel) {
      stateSel.addEventListener("change", async () => {
        if (talukSel) talukSel.innerHTML = '<option value="">All Taluks / Tehsils</option>';
        if (villageSel) villageSel.innerHTML = '<option value="">All Villages / Cities</option>';
        await loadChildLocations(stateSel.value, distSel, "Select District");
      });
    }
    if (distSel && talukSel) {
      distSel.addEventListener("change", async () => {
        if (villageSel) villageSel.innerHTML = '<option value="">All Villages / Cities</option>';
        await loadChildLocations(distSel.value, talukSel, "Select Taluk / Tehsil");
      });
    }
    if (talukSel && villageSel) {
      talukSel.addEventListener("change", async () => {
        await loadChildLocations(talukSel.value, villageSel, "Select Village / City");
      });
    }
  });

  // 3. Registration role switcher (Seeker vs Employer)
  const roleRadios = document.querySelectorAll('input[name="role"]');
  const seekerFields = document.getElementById("seekerRegisterFields");
  const employerFields = document.getElementById("employerRegisterFields");
  function syncRoleFields() {
    const checked = document.querySelector('input[name="role"]:checked');
    if (!checked || !seekerFields || !employerFields) return;
    const isEmployer = checked.value === "employer";
    seekerFields.classList.toggle("d-none", isEmployer);
    employerFields.classList.toggle("d-none", !isEmployer);
  }
  roleRadios.forEach((r) => r.addEventListener("change", syncRoleFields));
  syncRoleFields();
});
