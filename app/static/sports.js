/* Martial arts tabs. Choosing a sport prefills the upload sport and filters the Training view.
   Counts come from /api/sports, which counts saved reports only. Text is written with textContent. */
(function () {
  "use strict";

  const state = { sports: [], total: 0, selected: "", loaded: false };

  function tab(key, label, count) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sport-tab";
    button.dataset.sport = key;
    button.setAttribute("aria-pressed", String(state.selected === key));
    button.setAttribute("aria-label", `${label}, ${count} saved ${count === 1 ? "session" : "sessions"}`);
    const name = document.createElement("span");
    name.textContent = label;
    const number = document.createElement("span");
    number.className = "sport-count";
    number.textContent = String(count);
    button.append(name, number);
    button.addEventListener("click", () => select(key));
    return button;
  }

  function renderTabs() {
    const box = document.getElementById("sportTabs");
    box.replaceChildren(tab("", "All sports", state.total));
    for (const sport of state.sports) box.append(tab(sport.key, sport.label, sport.sessions));
  }

  function renderSummary() {
    const box = document.getElementById("sportSummary");
    box.replaceChildren();
    const sport = state.sports.find((item) => item.key === state.selected);
    if (!sport) {
      box.append(document.createTextNode(
        "Choose a sport to see its technique areas and saved sessions. Choosing a sport also selects it for the next review."));
      return;
    }
    const title = document.createElement("p");
    title.className = "sport-title";
    title.textContent = `${sport.label}: ${sport.sessions} saved ${sport.sessions === 1 ? "session" : "sessions"}`
      + (sport.last_session ? `, latest ${sport.last_session}` : "");
    const detail = document.createElement("p");
    detail.className = "hint";
    detail.textContent = sport.recurring_categories
      ? `${sport.recurring_categories} ${sport.recurring_categories === 1 ? "technique area is" : "technique areas are"} detected across multiple sessions.`
      : "No technique area is detected across multiple sessions yet.";
    const areas = document.createElement("ul");
    areas.className = "plain-list sport-areas";
    areas.setAttribute("aria-label", `${sport.label} technique areas`);
    for (const area of sport.areas) {
      const item = document.createElement("li");
      item.textContent = area;
      areas.append(item);
    }
    box.append(title, detail, areas);
  }

  function render() {
    renderTabs();
    renderSummary();
  }

  function select(key) {
    state.selected = key;
    if (typeof ensureFilterOptions === "function") ensureFilterOptions();
    document.getElementById("filterDiscipline").value = key;
    if (key) document.getElementById("discipline").value = key;
    render();
    if (!document.getElementById("trainingView").hidden && typeof refreshTraining === "function") {
      refreshTraining();
    }
  }

  async function refresh() {
    try {
      const data = await api("/api/sports");
      state.sports = data.sports;
      state.total = data.total_sessions;
      state.loaded = true;
      render();
    } catch (err) {
      // A failed count must not show a stale number. Show that the counts are unavailable.
      document.getElementById("sportTabs").replaceChildren(
        Object.assign(document.createElement("p"), { className: "hint", textContent: "Sport counts could not be loaded." }));
    }
  }

  document.getElementById("filterDiscipline").addEventListener("change", (event) => {
    state.selected = event.target.value;
    render();
  });

  window.Sports = { refresh, select };
})();
