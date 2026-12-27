/* ClassRescue AI Frontend Controller */

let appState = null;
let currentAnalysis = null;
let selectedCandidateMap = {}; // entry_id -> candidate object
let workloadChartInstance = null;
let disruptionChartInstance = null;

const READY_PANEL_HTML = `
    <div class="text-center py-5 text-muted">
        <div class="mb-2" style="font-size: 2.2rem; color: var(--violet-500);">
            <i class="bi bi-magic"></i>
        </div>
        <h6 class="fw-bold" style="color: var(--navy-900);">Ready for Disruption Analysis</h6>
        <p class="small mb-0">
            Send a message in the AI Assistant chat or click a quick scenario chip to view Smart Impact Analysis and ranked replacement options.
        </p>
    </div>
`;

document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    loadState();
});

function bindEvents() {
    // Mobile sidebar toggle
    document.getElementById("openSidebarBtn")?.addEventListener("click", () => {
        document.getElementById("sidebar").classList.add("show");
    });
    document.getElementById("closeSidebarBtn")?.addEventListener("click", () => {
        document.getElementById("sidebar").classList.remove("show");
    });

    // Calendar / Table view toggle
    const btnCal = document.getElementById("btnViewCalendar");
    const btnTbl = document.getElementById("btnViewTable");
    btnCal?.addEventListener("click", () => {
        btnCal.classList.add("active", "btn-light");
        btnCal.classList.remove("btn-outline-light");
        btnTbl.classList.remove("active", "btn-light");
        btnTbl.classList.add("btn-outline-light");
        document.getElementById("calendarGridContainer").style.display = "block";
        document.getElementById("tableListContainer").style.display = "none";
    });
    btnTbl?.addEventListener("click", () => {
        btnTbl.classList.add("active", "btn-light");
        btnTbl.classList.remove("btn-outline-light");
        btnCal.classList.remove("active", "btn-light");
        btnCal.classList.add("btn-outline-light");
        document.getElementById("calendarGridContainer").style.display = "none";
        document.getElementById("tableListContainer").style.display = "block";
    });

    // Sample chips
    document.querySelectorAll(".sample-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
            document.getElementById("disruptionInput").value = chip.dataset.msg;
            analyzeDisruption();
        });
    });

    // Analyze button & Enter key
    document.getElementById("btnAnalyze").addEventListener("click", analyzeDisruption);
    document.getElementById("disruptionInput").addEventListener("keydown", (e) => {
        if (e.key === "Enter") analyzeDisruption();
    });

    // What-If toggle
    document.getElementById("whatIfToggle").addEventListener("change", (e) => {
        const active = e.target.checked;
        document.getElementById("simulationBadge").style.display = active ? "inline-block" : "none";
        if (currentAnalysis && currentAnalysis.status === "analyzed") {
            const affectedIds = new Set((currentAnalysis.analysis.affected_entries || []).map((x) => x.id));
            renderAll(affectedIds, active ? currentAnalysis.analysis.simulated_timetable : null);
            renderAnalysisResult(currentAnalysis);
        }
    });

    // Undo buttons
    ["btnUndoTop", "btnUndoSidebar", "btnUndoHistory"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", undoLastChange);
    });

    // Reset Demo Data
    document.getElementById("btnResetDemo").addEventListener("click", resetDatabase);
}

function appendChatMessage(sender, text) {
    const win = document.getElementById("aiChatWindow");
    if (!win) return;
    const bubble = document.createElement("div");
    bubble.className = `chat-bubble ${sender === "user" ? "user" : "ai"}`;
    if (sender === "ai") {
        bubble.innerHTML = `
            <div class="fw-bold small mb-1" style="color: var(--violet-700);">
                <i class="bi bi-stars me-1"></i>ClassRescue AI
            </div>
            <div>${escapeHtml(text)}</div>
        `;
    } else {
        bubble.textContent = text;
    }
    win.appendChild(bubble);
    win.scrollTop = win.scrollHeight;
}

function showAlert(message, type = "info") {
    const container = document.getElementById("alertBanner");
    container.innerHTML = `
        <div class="alert alert-${type} alert-dismissible fade show shadow-sm rounded-4" role="alert">
            <i class="bi bi-bell-fill me-2"></i>${escapeHtml(message)}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>
    `;
}

function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}

async function loadState() {
    try {
        const res = await fetch("/api/state");
        appState = await res.json();
        renderAll(new Set());
    } catch {
        showAlert("Failed to load dashboard state from server.", "danger");
    }
}

function renderAll(affectedIds = new Set(), simulatedTimetable = null) {
    if (!appState) return;

    // KPIs
    const k = appState.kpis;
    document.getElementById("kpiTotalClasses").textContent = k.total_classes;
    document.getElementById("kpiTotalTeachers").textContent = k.total_teachers;
    document.getElementById("kpiAvailTeachers").textContent = k.available_teachers;
    document.getElementById("kpiAvailRooms").textContent = `${k.available_rooms} / ${k.total_rooms}`;
    document.getElementById("kpiActiveDisruptions").textContent = k.active_disruptions;
    document.getElementById("kpiResolvedDisruptions").textContent = k.resolved_disruptions;

    // Undo button states
    ["btnUndoTop", "btnUndoSidebar", "btnUndoHistory"].forEach((id) => {
        const btn = document.getElementById(id);
        if (btn) btn.disabled = !appState.can_undo;
    });

    const displayRows = simulatedTimetable || appState.timetable;
    renderCalendarGrid(displayRows, affectedIds);
    renderLiveTimetable(displayRows, affectedIds);
    renderBeforeAfter(
        appState.original_timetable,
        displayRows,
        Boolean(simulatedTimetable)
    );
    renderHeatmap(appState.heatmap);
    renderAnalytics(appState.analytics);
    renderNotices(appState.notices);
    renderHistory(appState.history);
}

function renderCalendarGrid(rows, affectedIds) {
    const container = document.getElementById("calendarGridContainer");
    if (!container) return;

    const slots = ["10–11", "11–12", "12–1"];
    const classes = ["SY-A", "SY-B"];

    let html = `
        <table class="calendar-grid-table">
            <thead>
                <tr>
                    <th class="text-center text-muted small text-uppercase pb-2">Time Slot</th>
                    ${classes.map((c) => `<th class="text-center fw-bold pb-2" style="color:var(--navy-900);">${c}</th>`).join("")}
                </tr>
            </thead>
            <tbody>
    `;

    slots.forEach((slot) => {
        html += `<tr><td class="calendar-time-col">${slot}</td>`;
        classes.forEach((cls) => {
            const matches = rows.filter((r) => r.time_label === slot && r.class_name === cls);
            if (matches.length === 0) {
                html += `<td><div class="calendar-slot-empty"><i class="bi bi-dash-circle me-1"></i>Free / No Session</div></td>`;
            } else {
                const cellsHtml = matches.map((r) => {
                    const isAffected = affectedIds.has(r.id);
                    const isChanged = r.is_changed === 1;
                    let cardClass = r.session_type === "lab" ? "slot-lab" : "slot-lecture";
                    let badge = `<span class="badge bg-light text-secondary border">${r.session_type === "lab" ? "Lab" : "Lecture"}</span>`;

                    if (isAffected) {
                        cardClass = "slot-affected";
                        badge = `<span class="badge bg-danger">Affected</span>`;
                    } else if (isChanged) {
                        cardClass = "slot-changed";
                        badge = `<span class="badge" style="background:var(--violet-600);">Updated</span>`;
                    }

                    return `
                        <div class="calendar-slot-card ${cardClass}">
                            <div class="d-flex justify-content-between align-items-start mb-1">
                                <span class="fw-bold" style="color:var(--navy-900);">${escapeHtml(r.subject)}</span>
                                ${badge}
                            </div>
                            <div class="small text-secondary">
                                <i class="bi bi-person-fill me-1"></i>Prof. ${escapeHtml(r.faculty)}
                                &nbsp;&bull;&nbsp;
                                <i class="bi bi-geo-alt-fill me-1"></i>${escapeHtml(r.room)}
                            </div>
                        </div>
                    `;
                }).join("");
                html += `<td>${cellsHtml}</td>`;
            }
        });
        html += `</tr>`;
    });

    html += `</tbody></table>`;
    container.innerHTML = html;
}

function renderLiveTimetable(rows, affectedIds) {
    const tbody = document.getElementById("liveTimetableBody");
    tbody.innerHTML = rows
        .map((r) => {
            const isAffected = affectedIds.has(r.id);
            const isChanged = r.is_changed === 1;
            let rowClass = "";
            let statusBadge = `<span class="badge bg-success-subtle text-success border border-success-subtle">Scheduled</span>`;

            if (isAffected) {
                rowClass = "row-affected";
                statusBadge = `<span class="badge bg-danger">Affected</span>`;
            } else if (isChanged) {
                rowClass = "row-changed";
                statusBadge = `<span class="badge" style="background:var(--violet-600);">Updated</span>`;
            }

            const typeBadge =
                r.session_type === "lab"
                    ? `<span class="badge" style="background:var(--violet-100); color:var(--violet-700);">Lab</span>`
                    : `<span class="badge bg-light text-secondary border">Lecture</span>`;

            return `
                <tr class="${rowClass}">
                    <td class="fw-semibold">${escapeHtml(r.time_label)}</td>
                    <td><span class="fw-semibold">${escapeHtml(r.class_name)}</span></td>
                    <td>${escapeHtml(r.subject)}</td>
                    <td>${typeBadge}</td>
                    <td>${escapeHtml(r.faculty)}</td>
                    <td>${escapeHtml(r.room)}</td>
                    <td>${statusBadge}</td>
                </tr>
            `;
        })
        .join("");
}

function renderBeforeAfter(beforeRows, afterRows, isSimulation) {
    document.getElementById("comparisonModeLabel").textContent = isSimulation
        ? "Original vs What-If Simulated Schedule (Not Saved)"
        : "Original vs Current Live Schedule";

    document.getElementById("beforeTimetableBody").innerHTML = beforeRows
        .map(
            (r) => `
            <tr>
                <td>${escapeHtml(r.time_label)}</td>
                <td>${escapeHtml(r.class_name)}</td>
                <td>${escapeHtml(r.subject)}</td>
                <td>${escapeHtml(r.faculty)}</td>
                <td>${escapeHtml(r.room)}</td>
            </tr>
        `
        )
        .join("");

    document.getElementById("afterTimetableBody").innerHTML = afterRows
        .map((r) => {
            const cls = r.is_changed === 1 ? "row-changed" : "";
            return `
                <tr class="${cls}">
                    <td>${escapeHtml(r.time_label)}</td>
                    <td>${escapeHtml(r.class_name)}</td>
                    <td>${escapeHtml(r.subject)}</td>
                    <td>${escapeHtml(r.faculty)}</td>
                    <td>${escapeHtml(r.room)}</td>
                </tr>
            `;
        })
        .join("");
}

function renderHeatmap(heatmap) {
    const slotHeaders = heatmap.slots.map((s) => `<th class="text-center">${escapeHtml(s.label)}</th>`).join("");
    document.getElementById("teacherHeatmapHead").innerHTML = `<tr><th>Faculty</th>${slotHeaders}</tr>`;
    document.getElementById("roomHeatmapHead").innerHTML = `<tr><th>Room / Lab</th>${slotHeaders}</tr>`;

    const stateClass = {
        available: "heat-available",
        disrupted: "heat-disrupted",
        busy: "heat-busy",
        unavailable: "heat-unavailable",
    };

    document.getElementById("teacherHeatmapBody").innerHTML = heatmap.teachers
        .map(
            (t) => `
            <tr>
                <td>
                    <div class="fw-semibold">${escapeHtml(t.name)}</div>
                    <small class="text-muted">${escapeHtml(t.subjects)}</small>
                </td>
                ${t.cells
                    .map(
                        (c) => `
                    <td>
                        <div class="heatmap-cell ${stateClass[c.state] || "heat-unavailable"}" title="${escapeHtml(c.detail)}">
                            ${escapeHtml(c.detail)}
                        </div>
                    </td>
                `
                    )
                    .join("")}
            </tr>
        `
        )
        .join("");

    document.getElementById("roomHeatmapBody").innerHTML = heatmap.rooms
        .map(
            (r) => `
            <tr>
                <td>
                    <div class="fw-semibold">${escapeHtml(r.name)}</div>
                    <small class="text-muted text-capitalize">${escapeHtml(r.room_type)}</small>
                </td>
                ${r.cells
                    .map(
                        (c) => `
                    <td>
                        <div class="heatmap-cell ${stateClass[c.state] || "heat-unavailable"}" title="${escapeHtml(c.detail)}">
                            ${escapeHtml(c.detail)}
                        </div>
                    </td>
                `
                    )
                    .join("")}
            </tr>
        `
        )
        .join("");
}

function renderAnalytics(analytics) {
    const ctx1 = document.getElementById("workloadChart");
    const ctx2 = document.getElementById("disruptionChart");

    const tLabels = Object.keys(analytics.teacher_load);
    const tValues = Object.values(analytics.teacher_load);

    if (workloadChartInstance) workloadChartInstance.destroy();
    workloadChartInstance = new Chart(ctx1, {
        type: "bar",
        data: {
            labels: tLabels,
            datasets: [
                {
                    label: "Assigned Sessions",
                    data: tValues,
                    backgroundColor: ["#13254f", "#7c3aed", "#4f46e5", "#6d28d9"],
                    borderRadius: 8,
                },
            ],
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                y: { beginAtZero: true, ticks: { stepSize: 1 } },
            },
        },
    });

    const dLabels = Object.keys(analytics.disruption_summary);
    const dValues = Object.values(analytics.disruption_summary);
    const totalD = dValues.reduce((a, b) => a + b, 0);

    if (disruptionChartInstance) disruptionChartInstance.destroy();
    disruptionChartInstance = new Chart(ctx2, {
        type: "doughnut",
        data: {
            labels: totalD === 0 ? ["No Disruptions Yet"] : dLabels,
            datasets: [
                {
                    data: totalD === 0 ? [1] : dValues,
                    backgroundColor: totalD === 0 ? ["#ede9fe"] : ["#7c3aed", "#dc2626", "#94a3b8"],
                    borderWidth: 0,
                },
            ],
        },
        options: {
            responsive: true,
            plugins: {
                legend: { position: "bottom" },
            },
        },
    });
}

function renderNotices(notices) {
    const container = document.getElementById("noticesContainer");
    if (!notices || notices.length === 0) {
        container.innerHTML = `<p class="text-muted mb-0">No student notices generated yet. Approve a timetable update to generate notices.</p>`;
        return;
    }

    container.innerHTML = notices
        .map(
            (n, idx) => `
            <div class="notice-item d-flex align-items-center justify-content-between gap-3 flex-wrap">
                <div>
                    <div class="fw-semibold" style="color: var(--navy-900);">${escapeHtml(n.notice_text)}</div>
                    <small class="text-muted">${escapeHtml(n.created_at)} &bull; ${escapeHtml(n.class_name)} (${escapeHtml(n.subject)})</small>
                </div>
                <button class="btn btn-sm btn-violet copy-notice-btn" data-text="${escapeHtml(n.notice_text)}" id="copyBtn-${idx}">
                    <i class="bi bi-clipboard me-1"></i> Copy Notice
                </button>
            </div>
        `
        )
        .join("");

    container.querySelectorAll(".copy-notice-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(btn.dataset.text);
                btn.innerHTML = `<i class="bi bi-check2 me-1"></i> Copied!`;
                setTimeout(() => {
                    btn.innerHTML = `<i class="bi bi-clipboard me-1"></i> Copy Notice`;
                }, 1800);
            } catch {
                showAlert("Notice text: " + btn.dataset.text, "info");
            }
        });
    });
}

function renderHistory(history) {
    const container = document.getElementById("historyContainer");
    if (!history || history.length === 0) {
        container.innerHTML = `<p class="text-muted mb-0">No timetable modifications recorded yet.</p>`;
        return;
    }

    container.innerHTML = `
        <div class="list-group list-group-flush">
            ${history
                .map(
                    (h) => `
                <div class="list-group-item d-flex align-items-center justify-content-between flex-wrap gap-2">
                    <div>
                        <div class="fw-semibold ${h.undone ? "text-decoration-line-through text-muted" : ""}">
                            ${escapeHtml(h.action_description)}
                        </div>
                        <small class="text-muted">${escapeHtml(h.created_at)} ${h.undone ? " (Undone)" : ""}</small>
                    </div>
                    <button class="btn btn-sm btn-outline-secondary rounded-3 restore-history-btn" data-id="${h.id}">
                        <i class="bi bi-arrow-counterclockwise me-1"></i> Restore State
                    </button>
                </div>
            `
                )
                .join("")}
        </div>
    `;

    container.querySelectorAll(".restore-history-btn").forEach((btn) => {
        btn.addEventListener("click", () => restoreHistory(btn.dataset.id));
    });
}

async function analyzeDisruption() {
    const inputEl = document.getElementById("disruptionInput");
    const message = inputEl.value.trim();
    if (!message) {
        showAlert("Please enter a disruption message first.", "warning");
        return;
    }

    appendChatMessage("user", message);
    inputEl.value = "";

    try {
        const res = await fetch("/api/disruption/analyze", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message }),
        });
        const data = await res.json();
        currentAnalysis = data;
        selectedCandidateMap = {};

        if (data.status === "clarification_needed") {
            appendChatMessage("ai", data.parsed.clarification_question);
            renderClarification(data.parsed);
            renderAll(new Set());
            return;
        }

        const p = data.parsed;
        const a = data.analysis;
        if (!a.has_affected) {
            appendChatMessage("ai", `Understood: ${p.resource_name} (${p.reason}, ${p.time_label}). Good news — no scheduled classes are affected during this window.`);
        } else if (a.no_solution) {
            appendChatMessage("ai", `Detected ${a.impact.affected_lectures} affected session(s) for ${p.resource_name}, but no conflict-free replacement exists: ${a.no_solution_reason}`);
        } else {
            appendChatMessage("ai", `Detected ${a.impact.affected_lectures} affected session(s) (${a.impact.affected_students} students). I have ranked conflict-free replacements in the Recommendation Panel.`);
        }

        const affectedIds = new Set((a.affected_entries || []).map((e) => e.id));
        (a.solutions || []).forEach((sol) => {
            if (sol.selected) {
                selectedCandidateMap[sol.entry_id] = sol.selected;
            }
        });

        const isSim = document.getElementById("whatIfToggle").checked;
        renderAll(affectedIds, isSim ? a.simulated_timetable : null);
        renderAnalysisResult(data);
    } catch {
        appendChatMessage("ai", "Sorry, I encountered a server error while analyzing that disruption.");
        showAlert("Error analyzing disruption.", "danger");
    }
}

function renderClarification(parsed) {
    const area = document.getElementById("analysisResultArea");
    area.innerHTML = `
        <div class="alert alert-warning border-warning rounded-4 mb-0">
            <h6 class="fw-bold mb-1"><i class="bi bi-question-circle-fill me-1"></i> Clarification Needed</h6>
            <p class="mb-0 small">${escapeHtml(parsed.clarification_question)}</p>
        </div>
    `;
}

function renderAnalysisResult(data) {
    const area = document.getElementById("analysisResultArea");
    const p = data.parsed;
    const a = data.analysis;
    const isSim = document.getElementById("whatIfToggle").checked;

    if (!a.has_affected) {
        area.innerHTML = `
            <div class="alert alert-info rounded-4 mb-0">
                <h6 class="fw-bold mb-1"><i class="bi bi-info-circle-fill me-1"></i> No Classes Affected</h6>
                <p class="mb-0 small">
                    Detected: <strong>${escapeHtml(p.resource_name)}</strong> (${escapeHtml(p.reason)}, ${escapeHtml(p.time_label)}).
                    No scheduled classes are impacted during this window.
                </p>
            </div>
        `;
        return;
    }

    const imp = a.impact;
    let html = `
        <div>
            <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
                <div class="small">
                    <span class="badge rounded-pill me-2" style="background:var(--navy-900);">${escapeHtml(p.parser_mode || "AI NLP")}</span>
                    <strong>${escapeHtml(p.resource_name)}</strong> (${escapeHtml(p.resource_type)}) &bull;
                    <strong>${escapeHtml(p.time_label)}</strong> &bull;
                    ${escapeHtml(p.reason)}
                </div>
                ${isSim ? `<span class="badge bg-warning text-dark"><i class="bi bi-flask me-1"></i>What-If Simulation</span>` : ""}
            </div>

            <!-- Smart Impact Analysis -->
            <div class="row g-2 mb-3">
                <div class="col-6 col-md"><div class="impact-stat"><div class="val text-danger">${imp.affected_lectures}</div><div class="lbl">Sessions</div></div></div>
                <div class="col-6 col-md"><div class="impact-stat"><div class="val">${imp.affected_classes}</div><div class="lbl">Classes</div></div></div>
                <div class="col-6 col-md"><div class="impact-stat"><div class="val">${imp.affected_teachers}</div><div class="lbl">Teachers</div></div></div>
                <div class="col-6 col-md"><div class="impact-stat"><div class="val">${imp.affected_rooms}</div><div class="lbl">Rooms</div></div></div>
                <div class="col-12 col-md"><div class="impact-stat"><div class="val" style="color:var(--violet-700);">${imp.affected_students}</div><div class="lbl">Students</div></div></div>
            </div>
    `;

    if (a.no_solution) {
        html += `
            <div class="alert alert-danger border-danger rounded-4 mb-3">
                <h6 class="fw-bold mb-1"><i class="bi bi-x-octagon-fill me-1"></i> No-Solution Alert</h6>
                <p class="mb-0 small">${escapeHtml(a.no_solution_reason)}</p>
            </div>
            <div class="d-flex gap-2">
                <button class="btn btn-outline-danger btn-sm rounded-3" id="btnLogNoSolution">
                    <i class="bi bi-journal-x me-1"></i> Record Unresolved Disruption
                </button>
                <button class="btn btn-outline-secondary btn-sm rounded-3" id="btnDismissAnalysis">Dismiss</button>
            </div>
        </div>`;
        area.innerHTML = html;
        document.getElementById("btnLogNoSolution")?.addEventListener("click", () => rejectDisruption(true));
        document.getElementById("btnDismissAnalysis")?.addEventListener("click", clearAnalysis);
        return;
    }

    // Ranked Replacement Suggestions
    a.solutions.forEach((sol) => {
        const e = sol.entry;
        html += `
            <div class="mb-3">
                <div class="small fw-semibold text-danger mb-2">
                    <i class="bi bi-exclamation-circle-fill me-1"></i>
                    Affected: ${escapeHtml(e.class_name)} – ${escapeHtml(e.subject)} (was ${escapeHtml(sol.selected.original_time)}, ${escapeHtml(e.faculty)}, ${escapeHtml(e.room)})
                </div>
                <div class="row g-2">
                    ${sol.candidates
                        .map((cand, idx) => {
                            const isSel = selectedCandidateMap[sol.entry_id]?.new_time === cand.new_time
                                && selectedCandidateMap[sol.entry_id]?.new_faculty === cand.new_faculty
                                && selectedCandidateMap[sol.entry_id]?.new_room === cand.new_room;
                            return `
                            <div class="col-md-6">
                                <div class="suggestion-card ${isSel ? "selected-option" : ""}" style="cursor:pointer;"
                                     data-entry-id="${sol.entry_id}" data-cand-idx="${idx}">
                                    <div class="d-flex justify-content-between align-items-center mb-1">
                                        <span class="badge" style="background:var(--violet-100); color:var(--violet-700);">${escapeHtml(cand.strategy)}</span>
                                        <span class="score-badge">Match ${cand.score}%</span>
                                    </div>
                                    <div class="fw-bold" style="color:var(--navy-900);">
                                        ${escapeHtml(cand.new_time)} &bull; Prof. ${escapeHtml(cand.new_faculty)} &bull; ${escapeHtml(cand.new_room)}
                                    </div>
                                    <small class="text-muted">${escapeHtml(cand.reason)}</small>
                                </div>
                            </div>
                        `;
                        })
                        .join("")}
                </div>
            </div>
        `;
    });

    if (isSim) {
        html += `
            <div class="d-flex gap-2 mt-2">
                <button class="btn btn-violet" id="btnApplyApproved"><i class="bi bi-check-lg me-1"></i> Commit Simulation & Apply</button>
                <button class="btn btn-outline-secondary rounded-3" id="btnDismissAnalysis">Exit Simulation</button>
            </div>
        `;
    } else {
        html += `
            <div class="d-flex flex-wrap gap-2 mt-2">
                <button class="btn btn-violet" id="btnApplyApproved"><i class="bi bi-check-circle me-1"></i> Approve & Update Timetable</button>
                <button class="btn btn-outline-danger rounded-3" id="btnRejectDisruption"><i class="bi bi-x-circle me-1"></i> Reject</button>
                <button class="btn btn-outline-secondary rounded-3" id="btnDismissAnalysis">Cancel</button>
            </div>
        `;
    }

    html += `</div>`;
    area.innerHTML = html;

    // Allow clicking alternative ranked candidate cards
    area.querySelectorAll(".suggestion-card").forEach((card) => {
        card.addEventListener("click", () => {
            const entryId = Number(card.dataset.entryId);
            const idx = Number(card.dataset.candIdx);
            const sol = a.solutions.find((s) => s.entry_id === entryId);
            if (sol && sol.candidates[idx]) {
                selectedCandidateMap[entryId] = sol.candidates[idx];
                renderAnalysisResult(data);
            }
        });
    });

    document.getElementById("btnApplyApproved")?.addEventListener("click", applyApprovedChanges);
    document.getElementById("btnRejectDisruption")?.addEventListener("click", () => rejectDisruption(false));
    document.getElementById("btnDismissAnalysis")?.addEventListener("click", clearAnalysis);
}

async function applyApprovedChanges() {
    if (!currentAnalysis) return;
    const changes = Object.values(selectedCandidateMap);
    try {
        const res = await fetch("/api/disruption/apply", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                raw_message: currentAnalysis.raw_message,
                parsed: currentAnalysis.parsed,
                changes,
            }),
        });
        const data = await res.json();
        if (!res.ok) {
            showAlert(data.error + " " + (data.conflicts || []).join(" "), "danger");
            return;
        }
        appState = data.state;
        document.getElementById("whatIfToggle").checked = false;
        document.getElementById("simulationBadge").style.display = "none";
        appendChatMessage("ai", "Timetable updated and clash-checked! Student notification alerts have been generated below.");
        clearAnalysis();
        renderAll(new Set());
        showAlert("Timetable updated successfully! Student notices have been generated.", "success");
    } catch {
        showAlert("Failed to apply timetable changes.", "danger");
    }
}

async function rejectDisruption(noSolution) {
    if (!currentAnalysis) return;
    try {
        const res = await fetch("/api/disruption/reject", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                raw_message: currentAnalysis.raw_message,
                parsed: currentAnalysis.parsed,
                no_solution: noSolution,
                affected_count: currentAnalysis.analysis.impact.affected_lectures,
            }),
        });
        const data = await res.json();
        appState = data.state;
        clearAnalysis();
        renderAll(new Set());
        showAlert(noSolution ? "Unresolvable disruption logged." : "Disruption proposal rejected.", "warning");
    } catch {
        showAlert("Failed to log disruption.", "danger");
    }
}

function clearAnalysis() {
    currentAnalysis = null;
    selectedCandidateMap = {};
    document.getElementById("analysisResultArea").innerHTML = READY_PANEL_HTML;
    renderAll(new Set());
}

async function undoLastChange() {
    try {
        const res = await fetch("/api/undo", { method: "POST" });
        const data = await res.json();
        if (!res.ok) {
            showAlert(data.error || "Nothing to undo.", "warning");
            return;
        }
        appState = data.state;
        clearAnalysis();
        renderAll(new Set());
        showAlert("Last timetable modification has been undone.", "info");
    } catch {
        showAlert("Undo failed.", "danger");
    }
}

async function restoreHistory(historyId) {
    try {
        const res = await fetch(`/api/history/${historyId}/restore`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) {
            showAlert(data.error || "Restore failed.", "danger");
            return;
        }
        appState = data.state;
        clearAnalysis();
        renderAll(new Set());
        showAlert("Timetable restored to selected history snapshot.", "info");
    } catch {
        showAlert("Failed to restore history.", "danger");
    }
}

async function resetDatabase() {
    try {
        const res = await fetch("/api/reset", { method: "POST" });
        const data = await res.json();
        appState = data.state;
        document.getElementById("disruptionInput").value = "";
        clearAnalysis();
        renderAll(new Set());
        showAlert("Database reset to initial college timetable.", "info");
    } catch {
        showAlert("Failed to reset database.", "danger");
    }
}
