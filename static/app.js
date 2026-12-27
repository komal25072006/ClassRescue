let appState = {
  data: null,
  history: [],
  notices: {},
  affectedIds: new Set(),
  activeLang: "english",
  currentOptions: [],
  // Track per-option accepted change IDs: { optionId: Set(entry_id) }
  acceptedByOption: {},
};

async function fetchTimetable() {
  const res = await fetch("/api/timetable");
  const json = await res.json();
  appState.data = json.data;
  appState.history = json.history;
  appState.notices = json.notices;
  renderAll();
}

function renderAll() {
  renderGrid();
  renderNotices();
  renderFairness();
  renderTimeline();
}

function renderGrid() {
  const { time_slots, classes, entries } = appState.data;
  const header = document.getElementById("gridHeader");
  const body = document.getElementById("gridBody");

  header.innerHTML = `<th>Time Slot</th>` +
    classes.map((c) => `<th>${c.name} (${c.size} seats)</th>`).join("");

  body.innerHTML = "";
  for (const slot of time_slots) {
    const tr = document.createElement("tr");
    let rowHtml = `<td class="slot-col">${slot}</td>`;

    for (const cls of classes) {
      const entry = entries.find((e) => e.slot === slot && e.class_id === cls.id);
      if (!entry) {
        rowHtml += `<td><span class="cell-free">Free</span></td>`;
        continue;
      }

      const isAffected = appState.affectedIds.has(entry.id);
      const isChanged = Boolean(entry.changed);
      const cellClass = isAffected ? "affected-cell" : isChanged ? "changed-cell" : "";

      const teacherText = entry.changed && entry.old_teacher !== entry.teacher
        ? `<del>${entry.old_teacher}</del> <strong>${entry.teacher}</strong>`
        : entry.teacher;

      const roomText = entry.changed && entry.old_room !== entry.room
        ? `<del>${entry.old_room}</del> <strong>${entry.room}</strong>`
        : entry.room;

      const slotMoved = entry.changed && entry.old_slot !== entry.slot
        ? `<div class="cell-meta"><del>${entry.old_slot}</del> → <strong>${entry.slot}</strong></div>`
        : "";

      const badge = isChanged ? `<span class="badge-changed">CHANGED</span>` : "";

      rowHtml += `
        <td class="${cellClass}">
          <div class="cell-box">
            <div class="cell-subject">
              <span>${entry.subject}</span>
              ${badge}
            </div>
            <div class="cell-meta">👩‍🏫 ${teacherText}</div>
            <div class="cell-meta">🏫 ${roomText}</div>
            ${slotMoved}
          </div>
        </td>
      `;
    }

    tr.innerHTML = rowHtml;
    body.appendChild(tr);
  }
}

function renderOptions() {
  const section = document.getElementById("optionsSection");
  const container = document.getElementById("optionsContainer");

  if (!appState.currentOptions.length) {
    section.classList.add("hidden");
    return;
  }

  section.classList.remove("hidden");
  container.innerHTML = "";

  for (const opt of appState.currentOptions) {
    const acceptedSet = appState.acceptedByOption[opt.id];
    const card = document.createElement("div");
    card.className = "option-card";

    const changesHtml = opt.changes
      .map((c) => {
        const isAccepted = acceptedSet.has(c.entry_id);
        return `
          <div class="change-item ${isAccepted ? "" : "rejected"}">
            <div>${c.reason}</div>
            <div class="change-actions">
              <button
                class="btn btn-small ${isAccepted ? "btn-accept" : "btn-reject"}"
                onclick="toggleChange('${opt.id}', '${c.entry_id}', true)"
              >Accept</button>
              <button
                class="btn btn-small ${!isAccepted ? "btn-reject active-reject" : "btn-reject"}"
                onclick="toggleChange('${opt.id}', '${c.entry_id}', false)"
              >Reject</button>
            </div>
          </div>
        `;
      })
      .join("");

    card.innerHTML = `
      <div class="option-header">
        <div>
          <div class="option-title">${opt.title}</div>
          <div class="option-sub">${opt.subtitle}</div>
        </div>
        <span class="badge-safe">${opt.clash_free ? "✓ Clash-Free" : "⚠ Check"}</span>
      </div>
      <div class="impact-bar">
        <span class="impact-pill">🎓 Students: ${opt.impact.students_affected}</span>
        <span class="impact-pill">👩‍🏫 Teachers: ${opt.impact.teachers_affected}</span>
        <span class="impact-pill">🏫 Rooms: ${opt.impact.rooms_affected}</span>
      </div>
      <div class="change-list">${changesHtml}</div>
      <button class="btn btn-primary" onclick="applyOption('${opt.id}')">
        Apply Accepted (${acceptedSet.size}/${opt.changes.length})
      </button>
    `;

    container.appendChild(card);
  }
}

window.toggleChange = function (optionId, entryId, accept) {
  const set = appState.acceptedByOption[optionId];
  if (accept) set.add(entryId);
  else set.delete(entryId);
  renderOptions();
};

window.applyOption = async function (optionId) {
  const opt = appState.currentOptions.find((o) => o.id === optionId);
  if (!opt) return;
  const acceptedSet = appState.acceptedByOption[optionId];
  const selectedChanges = opt.changes.filter((c) => acceptedSet.has(c.entry_id));

  if (!selectedChanges.length) {
    alert("Please accept at least one suggestion to apply.");
    return;
  }

  const issueText = document.getElementById("issueInput").value.trim();
  const res = await fetch("/api/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      changes: selectedChanges,
      label: `${opt.title}: ${issueText || "Update"}`,
    }),
  });

  const json = await res.json();
  appState.data = json.data;
  appState.history = json.history;
  appState.notices = json.notices;
  appState.affectedIds.clear();
  appState.currentOptions = [];

  document.getElementById("statusMsg").textContent = "Changes applied! Student notices updated.";
  renderOptions();
  renderAll();
};

function renderNotices() {
  const box = document.getElementById("noticeBox");
  box.textContent = appState.notices[appState.activeLang] || "";
  if (appState.activeLang === "whatsapp") {
    box.classList.add("whatsapp-style");
  } else {
    box.classList.remove("whatsapp-style");
  }
}

function renderFairness() {
  const list = document.getElementById("fairnessList");
  const sorted = [...appState.data.teachers].sort((a, b) => a.covered_count - b.covered_count);
  list.innerHTML = sorted
    .map(
      (t) => `
      <li class="fairness-item">
        <span><strong>${t.id}</strong> (${t.department})</span>
        <span>Covered: <strong>${t.covered_count}</strong></span>
      </li>
    `
    )
    .join("");
}

function renderTimeline() {
  const list = document.getElementById("timelineList");
  const latestStep = appState.history.length - 1;

  list.innerHTML = [...appState.history]
    .reverse()
    .map((h) => {
      const isCurrent = h.step === latestStep;
      const btn = isCurrent
        ? `<span class="badge-safe">Current</span>`
        : `<button class="btn btn-small btn-secondary" onclick="undoTo(${h.step})">Go Back</button>`;
      return `
        <li class="timeline-item ${isCurrent ? "current-step" : ""}">
          <div>
            <strong>#${h.step}</strong> ${h.label}
            <div style="color:#64748b;font-size:11px;">${h.timestamp}</div>
          </div>
          ${btn}
        </li>
      `;
    })
    .join("");
}

window.undoTo = async function (step) {
  const res = await fetch(`/api/undo/${step}`, { method: "POST" });
  const json = await res.json();
  appState.data = json.data;
  appState.history = json.history;
  appState.notices = json.notices;
  appState.affectedIds.clear();
  appState.currentOptions = [];
  renderOptions();
  renderAll();
};

async function analyzeMessage() {
  const msg = document.getElementById("issueInput").value.trim();
  const statusEl = document.getElementById("statusMsg");
  if (!msg) return;

  const res = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message: msg }),
  });
  const json = await res.json();

  appState.affectedIds = new Set(json.parsed.affected_entry_ids || []);
  appState.currentOptions = json.options || [];
  appState.acceptedByOption = {};
  for (const opt of appState.currentOptions) {
    appState.acceptedByOption[opt.id] = new Set(opt.changes.map((c) => c.entry_id));
  }

  statusEl.textContent = json.message;
  statusEl.classList.remove("hidden");
  renderGrid();
  renderOptions();
}

// Event Listeners
document.getElementById("analyzeBtn").addEventListener("click", analyzeMessage);
document.getElementById("issueInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") analyzeMessage();
});

document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    document.getElementById("issueInput").value = chip.dataset.msg;
    analyzeMessage();
  });
});

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    appState.activeLang = tab.dataset.lang;
    renderNotices();
  });
});

document.getElementById("copyNoticeBtn").addEventListener("click", async () => {
  const text = document.getElementById("noticeBox").textContent;
  await navigator.clipboard.writeText(text);
  const btn = document.getElementById("copyNoticeBtn");
  btn.textContent = "Copied!";
  setTimeout(() => (btn.textContent = "Copy"), 1500);
});

document.getElementById("resetBtn").addEventListener("click", async () => {
  const res = await fetch("/api/reset", { method: "POST" });
  const json = await res.json();
  appState.data = json.data;
  appState.history = json.history;
  appState.notices = json.notices;
  appState.affectedIds.clear();
  appState.currentOptions = [];
  document.getElementById("issueInput").value = "";
  document.getElementById("statusMsg").classList.add("hidden");
  renderOptions();
  renderAll();
});

fetchTimetable();
