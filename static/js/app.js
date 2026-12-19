/**
 * DraftLens Frontend Application Logic
 */

let state = {
  currentRoute: "overview",
  teams: [],
  champions: [],
  currentDraft: null,
  openDrafts: [],
  selectedHistoryDraftId: null,
  historyFilters: { status: "", team_id: "", series_type: "", query: "" },
  historyFilterTimeout: null,
  draftRecommendations: [],
  draftRoleFilter: "ALL",
  draftSearchQuery: "",
  activeTeamModal: null,
};

// -------------------------------------------------------------
// Router
// -------------------------------------------------------------
function navigate(route) {
  state.currentRoute = route;
  window.location.hash = route;

  const sidebar = document.querySelector(".sidebar");
  if (sidebar) sidebar.classList.remove("mobile-open");

  document.querySelectorAll(".nav-link").forEach((link) => {
    link.classList.toggle("active", link.dataset.route === route);
  });

  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${route}`);
  });

  if (route === "overview") loadOverview();
  if (route === "teams") loadTeams();
  if (route === "scout") setupScoutView();
  if (route === "draft") loadDraftView();
  if (route === "history") loadHistoryView();
}

function toggleMobileNav() {
  const sidebar = document.querySelector(".sidebar");
  if (sidebar) sidebar.classList.toggle("mobile-open");
}

function syncSeriesTypeFromHeader(seriesType) {
  const draftSelect = document.getElementById("draft-series-type");
  if (draftSelect) draftSelect.value = seriesType;
  updateHeaderSeriesIndicator();
}

function updateHeaderSeriesIndicator() {
  const indicator = document.getElementById("header-game-indicator");
  const headerSelect = document.getElementById("header-series-type");
  if (!indicator) return;
  if (state.currentDraft) {
    const d = state.currentDraft;
    if (headerSelect) headerSelect.value = d.series_type;
    indicator.innerText = d.status === "completed"
      ? `${d.series_type} · 已完结 (${d.blue_score}:${d.red_score})`
      : `${d.series_type} · Game ${d.current_game} (${d.blue_score}:${d.red_score})`;
  } else {
    const selectedType = headerSelect ? headerSelect.value : "BO3";
    indicator.innerText = `${selectedType} · 未开启`;
  }
}

window.addEventListener("hashchange", () => {
  const hash = window.location.hash.replace("#", "") || "overview";
  if (hash !== state.currentRoute) {
    navigate(hash);
  }
});

// -------------------------------------------------------------
// Data Init
// -------------------------------------------------------------
async function initApp() {
  try {
    const [teams, champions] = await Promise.all([
      api.getTeams(),
      api.getChampions(),
    ]);
    state.teams = teams;
    state.champions = champions;

    populateTeamSelects();
    const hash = window.location.hash.replace("#", "") || "overview";
    navigate(hash);
  } catch (err) {
    console.error("Initialization error:", err);
  }
}

function populateTeamSelects() {
  const scoutSelect = document.getElementById("scout-team-select");
  const blueSelect = document.getElementById("draft-blue-team");
  const redSelect = document.getElementById("draft-red-team");

  if (!scoutSelect || !blueSelect || !redSelect) return;

  const options = state.teams
    .map((t) => `<option value="${t.id}">${t.name} (${t.style})</option>`)
    .join("");

  scoutSelect.innerHTML = options;
  blueSelect.innerHTML = options;
  redSelect.innerHTML = options;

  if (state.teams.length > 1) {
    redSelect.selectedIndex = 1;
  }
}

// -------------------------------------------------------------
// View 1: Overview
// -------------------------------------------------------------
async function loadOverview() {
  try {
    const [matches, stats] = await Promise.all([api.getMatches("", 10), api.getStats()]);

    document.getElementById("stat-teams").innerText = stats.team_count;
    document.getElementById("stat-players").innerText = stats.player_count;
    document.getElementById("stat-champions").innerText = stats.champion_count;
    document.getElementById("stat-matches").innerText = stats.match_count;
    document.getElementById("stat-series").innerText = stats.series_count;

    const tbody = document.getElementById("overview-matches-tbody");
    if (!tbody) return;

    tbody.innerHTML = matches
      .map((m) => {
        const team = state.teams.find((t) => t.id === m.team_id) || { name: m.team_id };
        const opp = state.teams.find((t) => t.id === m.opponent_id) || { name: m.opponent_id };
        const isWin = m.result === "win";
        const objs = m.objectives || {};

        return `
        <tr>
          <td>${m.played_at || "-"}</td>
          <td><strong>${team.name}</strong></td>
          <td>${opp.name}</td>
          <td><span class="badge ${isWin ? "badge-green" : "badge-red"}">${isWin ? "胜" : "负"}</span></td>
          <td>${m.duration_minutes} 分钟</td>
          <td>🐉 ${objs.dragons || 0} / 👾 ${objs.barons || 0}</td>
        </tr>
      `;
      })
      .join("");
  } catch (err) {
    console.error(err);
  }
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

// -------------------------------------------------------------
// View 2: Teams
// -------------------------------------------------------------
async function loadTeams(filterStyle = "") {
  try {
    const teams = await api.getTeams(filterStyle);
    const container = document.getElementById("teams-grid-container");
    if (!container) return;

    container.innerHTML = teams
      .map(
        (t) => `
      <div class="team-card" onclick="openTeamModal('${t.id}')">
        <div class="team-card-header">
          <div>
            <div class="team-name">${t.name}</div>
            <div class="team-region">${t.region}</div>
          </div>
          <span class="badge badge-blue">${t.style}</span>
        </div>
        <div style="font-size: 13px; color: var(--text-muted); display: flex; flex-direction: column; gap: 4px;">
          <div>胜率：<strong style="color: var(--text-main);">${Math.round(t.win_rate * 100)}%</strong></div>
          <div>场均时长：${t.avg_game_minutes} 分钟</div>
          <div>一血率：${Math.round(t.first_blood_rate * 100)}% | 场均视野：${t.avg_vision_score}</div>
          <div style="margin-top: 6px; font-size: 12px; color: var(--accent);">点击查看选手名单与近况 ➔</div>
        </div>
      </div>
    `
      )
      .join("");
  } catch (err) {
    console.error(err);
  }
}

async function openTeamModal(teamId) {
  try {
    const team = await api.getTeamDetail(teamId);
    state.activeTeamModal = team;

    document.getElementById("modal-team-name").innerText = `${team.name} (${team.style})`;
    document.getElementById("modal-team-stats").innerText = `胜率 ${Math.round(team.win_rate * 100)}% | 场均时长 ${team.avg_game_minutes}m | 视野分 ${team.avg_vision_score}`;

    renderTeamStyleRadar(team);

    const playersTbody = document.getElementById("modal-players-tbody");
    playersTbody.innerHTML = (team.players || [])
      .map(
        (p) => `
      <tr>
        <td><span class="badge badge-blue">${escapeHTML(p.role)}</span></td>
        <td><strong>${escapeHTML(p.name)}</strong></td>
        <td>${p.kda}</td>
        <td>${escapeHTML((p.champion_pool || []).map((c) => {
          const champ = state.champions.find((ch) => ch.id === c.champion_id);
          return champ ? champ.name : c.champion_id;
        }).join(", "))}</td>
        <td><span class="badge badge-gold">${escapeHTML(p.recent_form)}</span></td>
      </tr>
    `
      )
      .join("");

    const recentMatchesTbody = document.getElementById("modal-recent-matches-tbody");
    if (recentMatchesTbody) {
      const recentMatches = team.recent_matches || [];
      recentMatchesTbody.innerHTML = recentMatches.length
        ? recentMatches
            .map((m) => {
              const isHome = m.team_id === team.id;
              const oppId = isHome ? m.opponent_id : m.team_id;
              const opp = state.teams.find((t) => t.id === oppId) || { name: oppId };
              const teamWon = isHome ? m.result === "win" : m.result === "loss";
              const objs = m.objectives || {};
              return `
                <tr>
                  <td>${escapeHTML(m.played_at || "-")}</td>
                  <td>${escapeHTML(opp.name)}</td>
                  <td><span class="badge ${teamWon ? "badge-green" : "badge-red"}">${teamWon ? "胜" : "负"}</span></td>
                  <td>${m.duration_minutes} 分钟</td>
                  <td>🐉 ${objs.dragons || 0} / 👾 ${objs.barons || 0}</td>
                </tr>
              `;
            })
            .join("")
        : `<tr><td colspan="5" style="color: var(--text-muted);">暂无近期对局记录</td></tr>`;
    }

    document.getElementById("team-detail-modal").classList.add("active");
  } catch (err) {
    console.error(err);
  }
}

function renderTeamStyleRadar(team) {
  const descEl = document.getElementById("modal-style-desc");
  const obj = team.objective_rates || {};
  const styleLabels = {
    "early-aggression": "前期进攻型：高频入侵与前期越塔，强调前 15 分钟建立经济领先并控下小龙与先锋。",
    "late-macro": "运营后期型：稳健发育与视野压制，擅长 25 分钟后大龙拉扯与高胜率团战收割。",
    "skirmish": "打架乱战型：高频率小规模接团，一血参与率高，通过连续滚雪球压缩比赛时长。",
  };
  if (descEl) {
    descEl.innerHTML = `
      <div style="margin-bottom: 8px; color: var(--text-main); font-weight: 600;">${escapeHTML(styleLabels[team.style] || `风格标签：${team.style}`)}</div>
      <div>• 一血侵略率：<strong>${Math.round((team.first_blood_rate || 0) * 100)}%</strong> · 场均视野分：<strong>${team.avg_vision_score}</strong></div>
      <div>• 资源控制：小龙 <strong>${Math.round((obj.dragon || 0) * 100)}%</strong> / 先锋 <strong>${Math.round((obj.herald || 0) * 100)}%</strong> / 男爵 <strong>${Math.round((obj.baron || 0) * 100)}%</strong></div>
    `;
  }

  const canvas = document.getElementById("team-radar-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w / 2;
  const cy = h / 2 + 4;
  const radius = Math.min(w, h) / 2 - 34;

  ctx.clearRect(0, 0, w, h);

  const axes = [
    { label: "胜率", val: Math.min(1, Math.max(0.1, team.win_rate || 0.5)) },
    { label: "前期", val: Math.min(1, Math.max(0.1, team.first_blood_rate || 0.5)) },
    { label: "小龙", val: Math.min(1, Math.max(0.1, obj.dragon || 0.5)) },
    { label: "大龙", val: Math.min(1, Math.max(0.1, obj.baron || 0.5)) },
    { label: "视野", val: Math.min(1, Math.max(0.1, (team.avg_vision_score || 70) / 100)) },
  ];

  // Grid rings
  ctx.strokeStyle = "#23314d";
  ctx.lineWidth = 1;
  [0.4, 0.7, 1.0].forEach((scale) => {
    ctx.beginPath();
    axes.forEach((_, idx) => {
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
      const x = cx + Math.cos(angle) * radius * scale;
      const y = cy + Math.sin(angle) * radius * scale;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.stroke();
  });

  // Axis lines & labels
  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "center";
  axes.forEach((ax, idx) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
    const xEnd = cx + Math.cos(angle) * radius;
    const yEnd = cy + Math.sin(angle) * radius;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(xEnd, yEnd);
    ctx.stroke();

    const lx = cx + Math.cos(angle) * (radius + 16);
    const ly = cy + Math.sin(angle) * (radius + 16) + 4;
    ctx.fillText(ax.label, lx, ly);
  });

  // Data polygon
  ctx.beginPath();
  axes.forEach((ax, idx) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
    const x = cx + Math.cos(angle) * radius * ax.val;
    const y = cy + Math.sin(angle) * radius * ax.val;
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(6, 182, 212, 0.25)";
  ctx.fill();
  ctx.strokeStyle = "#06b6d4";
  ctx.lineWidth = 2;
  ctx.stroke();
}

function closeTeamModal() {
  document.getElementById("team-detail-modal").classList.remove("active");
}

// -------------------------------------------------------------
// View 3: Macro Scouting Report
// -------------------------------------------------------------
function setupScoutView() {
  if (state.teams.length > 0) {
    const scoutSelect = document.getElementById("scout-team-select");
    if (scoutSelect && !scoutSelect.value) {
      scoutSelect.value = state.teams[0].id;
    }
  }
}

async function fetchScoutReport() {
  const teamId = document.getElementById("scout-team-select").value;
  const matchesCount = parseInt(document.getElementById("scout-matches-count").value, 10) || 5;

  if (!teamId) {
    showToast("请先选择要侦察的战队", "error");
    return;
  }

  try {
    const report = await api.getScoutReport(teamId, matchesCount);
    renderScoutReport(report);
    showToast(`成功生成 ${report.team_name} 宏观侦察报告`, "success");
  } catch (err) {
    console.error(err);
  }
}

async function exportScoutReport() {
  const teamId = document.getElementById("scout-team-select").value;
  const matchesCount = parseInt(document.getElementById("scout-matches-count").value, 10) || 5;
  if (!teamId) {
    showToast("请先选择要导出报告的战队", "error");
    return;
  }
  try {
    await api.downloadScoutReport(teamId, matchesCount);
    showToast("侦察报告 JSON 已下载", "success");
  } catch (err) {
    console.error(err);
  }
}

function renderScoutReport(report) {
  document.getElementById("scout-result-panel").style.display = "block";
  const compPrefEl = document.getElementById("scout-comp-pref");
  if (compPrefEl) compPrefEl.innerText = report.comp_preference || "--";
  document.getElementById("scout-summary-text").innerText = report.style_summary || "暂无风格总结";

  document.getElementById("scout-stat-gold15").innerText = `${report.gold_diff_at_15 > 0 ? "+" : ""}${report.gold_diff_at_15}`;
  document.getElementById("scout-stat-gold15").style.color = report.gold_diff_at_15 >= 0 ? "var(--success)" : "var(--danger)";

  document.getElementById("scout-stat-vision").innerText = report.avg_vision_score;
  document.getElementById("scout-stat-fb").innerText = `${Math.round(report.first_blood_rate * 100)}%`;
  document.getElementById("scout-stat-analyzed").innerText = `${report.matches_analyzed} 场`;

  // Objective bars
  const objs = report.objective_rates || {};
  document.getElementById("bar-dragon").style.width = `${Math.round((objs.dragon || 0) * 100)}%`;
  document.getElementById("label-dragon").innerText = `${Math.round((objs.dragon || 0) * 100)}%`;

  document.getElementById("bar-herald").style.width = `${Math.round((objs.herald || 0) * 100)}%`;
  document.getElementById("label-herald").innerText = `${Math.round((objs.herald || 0) * 100)}%`;

  document.getElementById("bar-baron").style.width = `${Math.round((objs.baron || 0) * 100)}%`;
  document.getElementById("label-baron").innerText = `${Math.round((objs.baron || 0) * 100)}%`;

  // Draw Gold Diff Canvas Chart
  drawGoldDiffCurve(report.gold_diff_curve || []);
  renderObjectiveTimeline(report.objective_timeline || []);

  // Champion Preferences
  const prefTbody = document.getElementById("scout-prefs-tbody");
  prefTbody.innerHTML = (report.champion_preferences || [])
    .map(
      (c) => `
    <tr>
      <td><span class="badge badge-blue">${c.role}</span></td>
      <td><strong>${c.champion}</strong></td>
      <td>${Math.round(c.pick_rate * 100)}%</td>
      <td><div style="width: 120px; background: #23314d; height: 6px; border-radius: 3px; overflow: hidden;"><div style="width: ${Math.round(c.pick_rate * 100)}%; background: var(--accent); height: 100%;"></div></div></td>
    </tr>
  `
    )
    .join("");
}

function renderObjectiveTimeline(matches) {
  const container = document.getElementById("scout-objective-timeline");
  if (!container) return;
  if (!matches.length) {
    container.innerHTML = '<div style="color: var(--text-muted);">当前样本没有可显示的目标事件时间点。</div>';
    return;
  }

  const objectiveIcons = { dragon: "🐉", herald: "🛡️", baron: "👾" };
  container.innerHTML = matches
    .map((match) => {
      const duration = Math.max(1, Number(match.duration_minutes) || 1);
      const markers = (match.events || [])
        .map((event, index) => {
          const minute = Math.max(0, Math.min(duration, Number(event.minute) || 0));
          const position = (minute / duration) * 100;
          const objectiveName = { dragon: "小龙", herald: "先锋", baron: "男爵" }[event.objective] || event.objective;
          const color = event.is_target_team ? "var(--blue-team)" : "var(--red-team)";
          const label = `${minute} 分钟 · ${event.team_name} 获得${objectiveName}`;
          return `<span title="${escapeHTML(label)}" style="position: absolute; left: ${position}%; top: ${2 + (index % 2) * 20}px; transform: translateX(-50%); width: 23px; height: 23px; display: grid; place-items: center; border-radius: 50%; border: 1px solid ${color}; background: var(--bg-card); font-size: 13px;">${objectiveIcons[event.objective] || "●"}</span>`;
        })
        .join("");
      return `
        <div style="padding: 10px 0; border-bottom: 1px solid var(--border-color);">
          <div style="display: flex; justify-content: space-between; gap: 12px; font-size: 12px; color: var(--text-muted);">
            <strong style="color: var(--text-main);">${escapeHTML(match.match_id)} · 对阵 ${escapeHTML(match.opponent_name)}</strong>
            <span>${escapeHTML(match.played_at || "")} · ${duration.toFixed(1)} 分钟</span>
          </div>
          <div style="position: relative; height: 50px; margin: 8px 12px 0;">
            <div style="position: absolute; top: 25px; left: 0; right: 0; height: 2px; background: var(--border-color);"></div>
            ${markers}
            <span style="position: absolute; top: 32px; left: 0; font-size: 10px; color: var(--text-muted);">0m</span>
            <span style="position: absolute; top: 32px; right: 0; font-size: 10px; color: var(--text-muted);">${duration.toFixed(0)}m</span>
          </div>
        </div>
      `;
    })
    .join("");
}

function drawGoldDiffCurve(curveData) {
  const canvas = document.getElementById("gold-diff-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;

  ctx.clearRect(0, 0, width, height);

  if (!curveData || curveData.length === 0) {
    ctx.fillStyle = "#64748b";
    ctx.font = "14px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("暂无经济曲线数据", width / 2, height / 2);
    return;
  }

  const padding = 40;
  const zeroY = height / 2;

  // Draw Zero Line
  ctx.strokeStyle = "#334155";
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(padding, zeroY);
  ctx.lineTo(width - padding, zeroY);
  ctx.stroke();
  ctx.setLineDash([]);

  // Labels for Zero
  ctx.fillStyle = "#64748b";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "right";
  ctx.fillText("0 差额", padding - 6, zeroY + 4);

  const maxDiff = Math.max(
    2000,
    ...curveData.map((d) => Math.abs(d.diff))
  );

  const points = curveData.map((pt, idx) => {
    const x = padding + (idx / Math.max(1, curveData.length - 1)) * (width - 2 * padding);
    const y = zeroY - (pt.diff / maxDiff) * (height / 2 - padding);
    return { x, y, diff: pt.diff, minute: pt.minute };
  });

  // Draw filled area
  ctx.beginPath();
  ctx.moveTo(points[0].x, zeroY);
  points.forEach((p) => ctx.lineTo(p.x, p.y));
  ctx.lineTo(points[points.length - 1].x, zeroY);
  ctx.closePath();

  const isLeading = points[points.length - 1].diff >= 0;
  const grad = ctx.createLinearGradient(0, 0, 0, height);
  if (isLeading) {
    grad.addColorStop(0, "rgba(16, 185, 129, 0.25)");
    grad.addColorStop(1, "rgba(16, 185, 129, 0.0)");
  } else {
    grad.addColorStop(0, "rgba(239, 68, 68, 0.0)");
    grad.addColorStop(1, "rgba(239, 68, 68, 0.25)");
  }
  ctx.fillStyle = grad;
  ctx.fill();

  // Draw line
  ctx.beginPath();
  ctx.strokeStyle = isLeading ? "#10b981" : "#ef4444";
  ctx.lineWidth = 3;
  points.forEach((p, idx) => {
    if (idx === 0) ctx.moveTo(p.x, p.y);
    else ctx.lineTo(p.x, p.y);
  });
  ctx.stroke();

  // Draw point circles & minute labels
  points.forEach((p) => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = "#fff";
    ctx.fill();
    ctx.strokeStyle = isLeading ? "#10b981" : "#ef4444";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Text diff
    ctx.fillStyle = p.diff >= 0 ? "#34d399" : "#f87171";
    ctx.font = "bold 11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`${p.diff > 0 ? "+" : ""}${p.diff}`, p.x, p.y - 10);

    // Minute label
    ctx.fillStyle = "#94a3b8";
    ctx.font = "11px sans-serif";
    ctx.fillText(`${p.minute}m`, p.x, zeroY + 18);
  });
}

// -------------------------------------------------------------
// View 4: Fearless Draft Simulator
// -------------------------------------------------------------
async function startNewDraft() {
  const blueId = document.getElementById("draft-blue-team").value;
  const redId = document.getElementById("draft-red-team").value;
  const seriesType = document.getElementById("draft-series-type").value;
  const seriesName = document.getElementById("draft-series-name").value.trim();

  if (blueId === redId) {
    showToast("红蓝双方不能选择同一支战队", "error");
    return;
  }

  try {
    const draft = await api.createDraft(blueId, redId, seriesType, seriesName);
    state.currentDraft = draft;
    await refreshDraftResumeList();
    showToast(`选角系列赛 (${seriesType}) 创建成功！`, "success");
    renderDraftView();
    fetchDraftRecommendations();
  } catch (err) {
    console.error(err);
  }
}

async function loadDraftView() {
  try {
    await refreshDraftResumeList();
    const activeDraft = state.openDrafts.find((draft) => draft.id === state.currentDraft?.id) || state.openDrafts[0];
    state.currentDraft = activeDraft ? await api.getDraft(activeDraft.id) : null;
    renderDraftView();
    if (state.currentDraft && !state.currentDraft.game_completed) {
      fetchDraftRecommendations();
    }
  } catch (err) {
    console.error(err);
  }
}

async function refreshDraftResumeList() {
  state.openDrafts = await api.getDrafts({ status: "in_progress" });
  renderDraftResumeSelector();
}

function renderDraftResumeSelector() {
  const panel = document.getElementById("draft-resume-panel");
  const select = document.getElementById("draft-resume-select");
  if (!panel || !select) return;
  panel.style.display = state.openDrafts.length ? "block" : "none";
  document.getElementById("draft-resume-count").innerText = `${state.openDrafts.length} 场`;
  select.innerHTML = state.openDrafts
    .map((draft) => {
      const title = draft.series_name || `${draft.blue_team_name} vs ${draft.red_team_name}`;
      return `<option value="${escapeHTML(draft.id)}">${escapeHTML(title)} · ${draft.series_type} · ${draft.blue_score}:${draft.red_score} · Game ${draft.current_game}</option>`;
    })
    .join("");
  if (state.openDrafts.some((draft) => draft.id === state.currentDraft?.id)) {
    select.value = state.currentDraft.id;
  }
}

async function resumeSelectedDraft() {
  const draftId = document.getElementById("draft-resume-select")?.value;
  if (!draftId) return;
  try {
    state.currentDraft = await api.getDraft(draftId);
    renderDraftView();
    fetchDraftRecommendations();
    showToast("已恢复系列赛选角进度", "success");
  } catch (err) {
    console.error(err);
  }
}

async function renderDraftView() {
  const draft = state.currentDraft;
  const activeContainer = document.getElementById("draft-active-container");
  const emptyNotice = document.getElementById("draft-empty-notice");
  renderDraftResumeSelector();
  updateHeaderSeriesIndicator();

  if (!draft) {
    if (activeContainer) activeContainer.style.display = "none";
    if (emptyNotice) emptyNotice.style.display = "block";
    return;
  }

  if (emptyNotice) emptyNotice.style.display = "none";
  if (activeContainer) activeContainer.style.display = "block";

  const draftSelect = document.getElementById("draft-series-type");
  if (draftSelect) draftSelect.value = draft.series_type;

  // Header info
  document.getElementById("draft-blue-name").innerText = draft.blue_team_name;
  document.getElementById("draft-red-name").innerText = draft.red_team_name;
  document.getElementById("draft-score-display").innerText = `${draft.blue_score} : ${draft.red_score}`;
  document.getElementById("draft-series-meta").innerText = `${draft.series_type} · Game ${draft.current_game}`;

  // Current turn banner
  const turnBanner = document.getElementById("draft-turn-banner");
  const turnPulse = document.getElementById("turn-pulse");
  const turnText = document.getElementById("turn-label-text");
  const nextGameBtn = document.getElementById("next-game-btn-container");

  if (draft.status === "completed") {
    turnBanner.className = "turn-banner";
    turnPulse.style.display = "none";
    turnText.innerText = "系列赛已完结，可在历史页查看复盘";
    nextGameBtn.style.display = "none";
  } else if (draft.game_completed) {
    turnBanner.className = "turn-banner";
    turnPulse.style.display = "none";
    turnText.innerText = `本局选角完成！请结算胜者并进入下一局`;
    nextGameBtn.style.display = "flex";
  } else if (draft.current_turn) {
    nextGameBtn.style.display = "none";
    const ct = draft.current_turn;
    turnPulse.style.display = "block";
    turnBanner.className = `turn-banner ${ct.side === "blue" ? "blue-active" : "red-active"}`;
    turnPulse.style.backgroundColor = ct.side === "blue" ? "var(--blue-team)" : "var(--red-team)";
    turnText.innerText = `轮次 ${ct.index + 1}/20: ${ct.label}`;
  }

  // Render Slots
  const currGame = draft.games[draft.games.length - 1];
  renderBanSlots("blue-bans-row", currGame.blue_bans, 5);
  renderBanSlots("red-bans-row", currGame.red_bans, 5);
  renderPickSlots("blue-picks-list", currGame.blue_picks, "blue");
  renderPickSlots("red-picks-list", currGame.red_picks, "red");

  // Render Fearless Strip & Series History Strip
  renderFearlessLockedStrip(draft.series_picked_champions || []);
  renderDraftSeriesHistoryStrip(draft);

  // Render Champions Pool
  renderChampionsPool();
}

function renderDraftSeriesHistoryStrip(draft) {
  const strip = document.getElementById("draft-series-history-strip");
  const meta = document.getElementById("draft-series-history-meta");
  if (!strip) return;
  const games = draft.games || [];
  if (meta) {
    meta.innerText = draft.status === "completed"
      ? `共 ${games.length} 局 · 系列赛已完结`
      : `当前 Game ${draft.current_game} · 已记录 ${games.length} 局`;
  }
  strip.innerHTML = games
    .map((game) => {
      const winnerLabel = game.winner === "blue" ? "蓝方胜" : game.winner === "red" ? "红方胜" : "进行中";
      const badgeClass = game.winner === "blue" ? "badge-blue" : game.winner === "red" ? "badge-red" : "badge-gold";
      const bluePicks = (game.blue_picks || []).map((p) => p.champion_name).join(", ") || "待选";
      const redPicks = (game.red_picks || []).map((p) => p.champion_name).join(", ") || "待选";
      return `
        <div style="flex: 1; min-width: 220px; background: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 6px; padding: 8px 10px; font-size: 12px;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
            <strong>Game ${game.game_number}</strong>
            <span class="badge ${badgeClass}" style="font-size: 10px; padding: 1px 6px;">${winnerLabel}</span>
          </div>
          <div style="color: var(--blue-light); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">蓝: ${escapeHTML(bluePicks)}</div>
          <div style="color: var(--red-light); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">红: ${escapeHTML(redPicks)}</div>
        </div>
      `;
    })
    .join("");
}

function renderBanSlots(containerId, bansList, count) {
  const container = document.getElementById(containerId);
  if (!container) return;
  let html = "";
  for (let i = 0; i < count; i++) {
    const ban = bansList[i];
    if (ban) {
      html += `<div class="ban-slot filled" title="${ban.champion_name}">${ban.champion_name}</div>`;
    } else {
      html += `<div class="ban-slot">Ban ${i + 1}</div>`;
    }
  }
  container.innerHTML = html;
}

function renderPickSlots(containerId, picksList, side) {
  const container = document.getElementById(containerId);
  if (!container) return;
  const roles = ["TOP", "JUG", "MID", "ADC", "SUP"];
  const pickedRoles = new Set(picksList.map((p) => p.role).filter(Boolean));
  const remainingRoles = roles.filter((r) => !pickedRoles.has(r));
  let emptyIdx = 0;
  let html = "";
  for (let i = 0; i < 5; i++) {
    const pick = picksList[i];
    if (pick) {
      const champ = state.champions.find((c) => c.id === pick.champion_id) || {};
      const color = champ.avatar_color || (side === "blue" ? "#3b82f6" : "#ef4444");
      html += `
        <div class="pick-slot filled ${side}">
          <div class="slot-avatar" style="background-color: ${color};">${champ.name ? champ.name.substring(0, 2) : "P"}</div>
          <div class="slot-info">
            <div class="slot-champ-name">${pick.champion_name}</div>
            <div class="slot-role-label">${pick.role || roles[i]}</div>
          </div>
        </div>
      `;
    } else {
      const nextRole = remainingRoles[emptyIdx] || roles[i];
      emptyIdx += 1;
      html += `
        <div class="pick-slot">
          <div class="slot-avatar" style="background-color: #23314d; color: #64748b;">${i + 1}</div>
          <div class="slot-info">
            <div class="slot-champ-name" style="color: var(--text-dim); font-size: 13px;">等待 Pick</div>
            <div class="slot-role-label">${nextRole}</div>
          </div>
        </div>
      `;
    }
  }
  container.innerHTML = html;
}

function renderFearlessLockedStrip(seriesPicked) {
  const strip = document.getElementById("fearless-locked-strip");
  const countBadge = document.getElementById("fearless-locked-count");
  if (!strip) return;

  if (countBadge) countBadge.innerText = `${seriesPicked.length} 位`;

  if (seriesPicked.length === 0) {
    strip.innerHTML = `<span style="font-size: 12px; color: var(--text-dim);">当前第 1 局，尚未有全局锁定英雄。</span>`;
    return;
  }

  strip.innerHTML = seriesPicked
    .map((cid) => {
      const champ = state.champions.find((c) => c.id === cid) || { name: cid };
      return `<span class="badge badge-red" style="font-size: 11px;">🔒 ${champ.name}</span>`;
    })
    .join(" ");
}

function setDraftRoleFilter(role) {
  state.draftRoleFilter = role;
  document.querySelectorAll(".role-tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.role === role);
  });
  renderChampionsPool();
}

function onDraftSearchInput(val) {
  state.draftSearchQuery = val.trim().toLowerCase();
  renderChampionsPool();
}

function renderChampionsPool() {
  const container = document.getElementById("champions-pool-grid");
  if (!container || !state.currentDraft) return;

  const draft = state.currentDraft;
  const currGame = draft.games[draft.games.length - 1];
  const allCurrentGameUsed = [
    ...currGame.blue_bans,
    ...currGame.red_bans,
    ...currGame.blue_picks,
    ...currGame.red_picks,
  ].map((c) => c.champion_id);

  const seriesPicked = new Set(draft.series_picked_champions || []);
  const currentAction = draft.current_turn ? draft.current_turn.action : "pick";

  let filtered = state.champions;
  if (state.draftRoleFilter !== "ALL") {
    filtered = filtered.filter((c) => c.role === state.draftRoleFilter);
  }
  if (state.draftSearchQuery) {
    filtered = filtered.filter((c) =>
      c.name.toLowerCase().includes(state.draftSearchQuery) ||
      c.title.toLowerCase().includes(state.draftSearchQuery)
    );
  }

  container.innerHTML = filtered
    .map((c) => {
      const isCurrentUsed = allCurrentGameUsed.includes(c.id);
      const isFearlessLocked = seriesPicked.has(c.id);

      let cardClass = "champion-card";
      let lockTag = "";
      let onClickAttr = "";

      if (isCurrentUsed) {
        cardClass += " disabled";
      } else if (isFearlessLocked && currentAction === "pick") {
        cardClass += " fearless-locked";
        lockTag = `<span class="fearless-lock-tag">已选</span>`;
      } else {
        onClickAttr = `onclick="onChampionClick('${c.id}')"`;
      }

      return `
        <div class="${cardClass}" ${onClickAttr} title="${c.name} - ${c.title}">
          ${lockTag}
          <div class="champ-avatar" style="background-color: ${c.avatar_color || "#3b82f6"};">
            ${c.name.substring(0, 2)}
          </div>
          <div class="champ-name">${c.name}</div>
          <div class="champ-role">${c.role} · ${Math.round(c.win_rate * 100)}%</div>
        </div>
      `;
    })
    .join("");
}

async function onChampionClick(championId) {
  const draft = state.currentDraft;
  if (!draft || !draft.current_turn) return;

  const ct = draft.current_turn;
  try {
    let updated;
    if (ct.action === "ban") {
      updated = await api.banChampion(draft.id, championId, ct.side);
    } else {
      updated = await api.pickChampion(draft.id, championId, ct.side);
    }
    state.currentDraft = updated;
    renderDraftView();
    if (!updated.game_completed) {
      fetchDraftRecommendations();
    }
  } catch (err) {
    console.error("Action error:", err);
  }
}

async function fetchDraftRecommendations() {
  const draft = state.currentDraft;
  if (!draft || draft.game_completed) return;

  try {
    const res = await api.getRecommendations(draft.id);
    state.draftRecommendations = res.recommendations || [];
    renderRecommendations(res);
  } catch (err) {
    console.error(err);
  }
}

function renderRecommendations(recMeta = null) {
  const container = document.getElementById("recommend-cards-grid");
  const modeTitle = document.getElementById("recommend-mode-title");
  const targetRolesBadge = document.getElementById("recommend-target-roles");
  const scarcityBadge = document.getElementById("recommend-scarcity-badge");
  if (!container) return;

  if (recMeta) {
    const isBan = recMeta.action === "ban";
    if (modeTitle) {
      modeTitle.innerText = isBan
        ? "教练 Ban 位封锁推荐 (针对对手绝活与威胁)"
        : "教练 Pick 位选角推荐 (自动过滤已占位置)";
    }
    if (targetRolesBadge) {
      const rolesText = (recMeta.target_roles || []).join(" · ") || "全位置";
      targetRolesBadge.innerText = isBan ? `敌方未选: ${rolesText}` : `我方空缺: ${rolesText}`;
    }
    if (scarcityBadge) {
      const alerts = recMeta.scarcity_alert_roles || [];
      scarcityBadge.innerText = alerts.length
        ? `⚠️ 全局BP紧缺位: ${alerts.join(", ")}`
        : "Top 3 候选与决策理由";
    }
  }

  if (state.draftRecommendations.length === 0) {
    container.innerHTML = `<div style="font-size: 13px; color: var(--text-dim);">当前暂无候选推荐。</div>`;
    return;
  }

  container.innerHTML = state.draftRecommendations
    .map(
      (r, idx) => `
    <div class="recommend-card">
      <div class="recommend-card-top">
        <div style="display: flex; align-items: center; gap: 8px;">
          <span class="badge ${idx === 0 ? "badge-gold" : "badge-blue"}">Top ${idx + 1}</span>
          <strong style="font-size: 15px;">${escapeHTML(r.champion_name)}</strong>
          <span class="badge badge-blue">${escapeHTML(r.role)}</span>
        </div>
        <div style="font-weight: 800; color: var(--gold); font-size: 15px;">
          ${Math.round(r.score * 100)}分
        </div>
      </div>
      <ul class="recommend-reasons">
        ${r.reasons.map((rs) => `<li>${escapeHTML(rs)}</li>`).join("")}
      </ul>
      <button class="btn btn-secondary" style="font-size: 12px; padding: 4px 10px; margin-top: 4px;" onclick="onChampionClick('${escapeHTML(r.champion_id)}')">
        ✓ 一键选入 / 操作
      </button>
    </div>
  `
    )
    .join("");
}

async function triggerAdvanceNextGame(winnerSide) {
  const draft = state.currentDraft;
  if (!draft) return;

  try {
    const updated = await api.advanceNextGame(draft.id, winnerSide);
    state.currentDraft = updated;
    await refreshDraftResumeList();
    showToast(`成功进入 Game ${updated.current_game}！已开启全局 Fearless 锁定`, "success");
    renderDraftView();
    if (!updated.game_completed) {
      fetchDraftRecommendations();
    }
  } catch (err) {
    console.error(err);
  }
}

// -------------------------------------------------------------
// View 5: History
// -------------------------------------------------------------
async function loadHistoryView(draftId = null) {
  const container = document.getElementById("history-content-container");
  if (!container) return;
  if (draftId) state.selectedHistoryDraftId = draftId;

  try {
    const drafts = await api.getDrafts(state.historyFilters);
    const selectedDraft =
      drafts.find((draft) => draft.id === state.selectedHistoryDraftId) ||
      drafts.find((draft) => draft.id === state.currentDraft?.id) ||
      drafts[0] ||
      null;
    if (selectedDraft) state.selectedHistoryDraftId = selectedDraft.id;
    state.historyDrafts = drafts;

    const teamOptions = [
      '<option value="">全部战队</option>',
      ...state.teams.map((team) => `<option value="${escapeHTML(team.id)}" ${team.id === state.historyFilters.team_id ? "selected" : ""}>${escapeHTML(team.name)}</option>`),
    ].join("");
    container.innerHTML = `
      <div class="panel" style="margin-bottom: 18px;">
        <div class="panel-header">
          <div class="panel-title">系列赛档案与筛选</div>
          <span class="badge badge-blue">${drafts.length} 场</span>
        </div>
        <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: end; margin-bottom: 16px;">
          <div class="form-group" style="min-width: 150px;">
            <label class="form-label">状态</label>
            <select id="history-status-filter" class="form-select" onchange="updateHistoryFilters()">
              <option value="" ${state.historyFilters.status === "" ? "selected" : ""}>全部</option>
              <option value="in_progress" ${state.historyFilters.status === "in_progress" ? "selected" : ""}>进行中</option>
              <option value="completed" ${state.historyFilters.status === "completed" ? "selected" : ""}>已完结</option>
            </select>
          </div>
          <div class="form-group" style="min-width: 160px;">
            <label class="form-label">战队</label>
            <select id="history-team-filter" class="form-select" onchange="updateHistoryFilters()">${teamOptions}</select>
          </div>
          <div class="form-group" style="min-width: 120px;">
            <label class="form-label">赛制</label>
            <select id="history-type-filter" class="form-select" onchange="updateHistoryFilters()">
              <option value="" ${state.historyFilters.series_type === "" ? "selected" : ""}>全部</option>
              <option value="BO1" ${state.historyFilters.series_type === "BO1" ? "selected" : ""}>BO1</option>
              <option value="BO3" ${state.historyFilters.series_type === "BO3" ? "selected" : ""}>BO3</option>
              <option value="BO5" ${state.historyFilters.series_type === "BO5" ? "selected" : ""}>BO5</option>
            </select>
          </div>
          <div class="form-group" style="flex: 1; min-width: 180px;">
            <label class="form-label">名称或战队搜索</label>
            <input id="history-query-filter" class="form-input" value="${escapeHTML(state.historyFilters.query)}" placeholder="输入系列赛名或战队名" oninput="updateHistoryFilters()">
          </div>
        </div>
        ${drafts.length ? `
          <div style="display: grid; gap: 10px;">
            ${drafts.map((draft) => {
              const id = escapeHTML(draft.id);
              const title = draft.series_name || `${draft.blue_team_name} vs ${draft.red_team_name}`;
              return `
                <div style="padding: 10px; border: 1px solid var(--border-color); border-radius: 8px; ${draft.id === selectedDraft?.id ? "border-color: var(--gold);" : ""}">
                  <button class="btn btn-secondary" style="text-align: left; width: 100%; padding: 8px;" onclick="loadHistoryView('${id}')">
                    <div style="display: flex; justify-content: space-between; gap: 12px;">
                      <strong>${escapeHTML(title)}</strong>
                      <span class="badge ${draft.status === "completed" ? "badge-gold" : "badge-blue"}">${draft.status === "completed" ? "已完结" : "进行中"}</span>
                    </div>
                    <div style="font-size: 12px; color: var(--text-muted); margin-top: 5px;">
                      ${escapeHTML(draft.blue_team_name)} vs ${escapeHTML(draft.red_team_name)} · ${escapeHTML(draft.series_type)} · ${draft.blue_score} : ${draft.red_score} · Game ${draft.current_game}
                    </div>
                  </button>
                  <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px;">
                    ${draft.status === "in_progress" ? `<button class="btn btn-secondary" onclick="resumeDraftFromHistory('${id}')">恢复选角</button>` : ""}
                    <button class="btn btn-secondary" onclick="renameSeries('${id}')">重命名</button>
                    <button class="btn btn-secondary" onclick="exportSeries('${id}')">导出 JSON</button>
                    <button class="btn btn-secondary" onclick="deleteSeries('${id}')">删除</button>
                  </div>
                </div>
              `;
            }).join("")}
          </div>
        ` : `<div style="color: var(--text-muted); padding: 12px 0;">${state.historyFilters.status || state.historyFilters.team_id || state.historyFilters.series_type || state.historyFilters.query ? "没有符合筛选条件的系列赛。" : "暂无系列赛记录，请先在选角模拟中创建系列赛。"}</div>`}
      </div>
      <div id="history-detail-container"></div>
    `;

    if (!selectedDraft) return;

    const hist = await api.getDraftHistory(selectedDraft.id);
    const detailContainer = document.getElementById("history-detail-container");
    if (!detailContainer) return;
    detailContainer.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">系列赛复盘 (${escapeHTML(hist.series_type)})</div>
          <div style="display: flex; gap: 8px; align-items: center;">
            <span class="badge badge-gold">${hist.status === "completed" ? "已完结" : "进行中"}</span>
            <button class="btn btn-secondary" onclick="exportSeries('${escapeHTML(selectedDraft.id)}')">导出 JSON</button>
          </div>
        </div>
        <div style="margin-bottom: 16px; font-size: 16px; font-weight: 700;">
          <span style="color: var(--blue-light);">${escapeHTML(hist.blue_team.name)}</span>
          <span style="color: var(--text-muted); margin: 0 8px;">${hist.blue_team.score} : ${hist.red_team.score}</span>
          <span style="color: var(--red-light);">${escapeHTML(hist.red_team.name)}</span>
        </div>
        <div>
          ${hist.games
            .map(
              (game) => `
            <div style="background-color: var(--bg-secondary); border: 1px solid var(--border-color); border-radius: 8px; padding: 14px; margin-bottom: 12px;">
              <div style="display: flex; justify-content: space-between; margin-bottom: 8px;">
                <strong>Game ${game.game_number}</strong>
                <span class="badge ${game.winner === "blue" ? "badge-blue" : "badge-red"}">${game.winner ? (game.winner === "blue" ? "蓝方胜" : "红方胜") : "选角中"}</span>
              </div>
              <div style="font-size: 12px; color: var(--text-dim); margin-bottom: 4px;">
                蓝方 Bans: ${escapeHTML((game.blue_bans || []).map((ban) => ban.champion_name).join(", ") || "无")}
              </div>
              <div style="font-size: 12px; color: var(--text-dim); margin-bottom: 8px;">
                红方 Bans: ${escapeHTML((game.red_bans || []).map((ban) => ban.champion_name).join(", ") || "无")}
              </div>
              <div style="font-size: 13px; color: var(--text-muted); margin-bottom: 6px;">
                蓝方 Picks: ${escapeHTML((game.blue_picks || []).map((pick) => pick.champion_name).join(", ") || "无")}
              </div>
              <div style="font-size: 13px; color: var(--text-muted);">
                红方 Picks: ${escapeHTML((game.red_picks || []).map((pick) => pick.champion_name).join(", ") || "无")}
              </div>
            </div>
          `
            )
            .join("")}
        </div>
        <div style="margin-top: 12px; font-size: 12px; color: var(--text-muted);">
          全局 Fearless 已锁定英雄 (${(hist.series_picked_champions || []).length} 位):
          ${escapeHTML((hist.series_picked_champions || []).map((cid) => (state.champions.find((c) => c.id === cid)?.name || cid)).join(", ") || "无")}
        </div>
      </div>
    `;
  } catch (err) {
    console.error(err);
  }
}

function updateHistoryFilters() {
  state.historyFilters = {
    status: document.getElementById("history-status-filter")?.value || "",
    team_id: document.getElementById("history-team-filter")?.value || "",
    series_type: document.getElementById("history-type-filter")?.value || "",
    query: document.getElementById("history-query-filter")?.value.trim() || "",
  };
  clearTimeout(state.historyFilterTimeout);
  state.historyFilterTimeout = setTimeout(() => loadHistoryView(), 200);
}

async function renameSeries(draftId) {
  const draft = (state.historyDrafts || []).find((item) => item.id === draftId);
  const defaultName = draft?.series_name || `${draft?.blue_team_name || ""} vs ${draft?.red_team_name || ""}`;
  const seriesName = window.prompt("请输入新的系列赛名称（最多 80 个字符）", defaultName);
  if (seriesName === null) return;
  try {
    await api.renameDraft(draftId, seriesName);
    showToast("系列赛名称已更新", "success");
    await loadHistoryView(draftId);
  } catch (err) {
    console.error(err);
  }
}

async function deleteSeries(draftId) {
  const draft = (state.historyDrafts || []).find((item) => item.id === draftId);
  const title = draft?.series_name || `${draft?.blue_team_name || ""} vs ${draft?.red_team_name || ""}`;
  if (!window.confirm(`确定删除系列赛“${title}”及其所有选角记录吗？此操作无法撤销。`)) return;
  try {
    await api.deleteDraft(draftId);
    if (state.selectedHistoryDraftId === draftId) state.selectedHistoryDraftId = null;
    if (state.currentDraft?.id === draftId) state.currentDraft = null;
    showToast("系列赛档案已删除", "success");
    await loadHistoryView();
  } catch (err) {
    console.error(err);
  }
}

async function exportSeries(draftId) {
  try {
    await api.downloadDraftHistory(draftId);
    showToast("复盘 JSON 已下载", "success");
  } catch (err) {
    console.error(err);
  }
}

async function resumeDraftFromHistory(draftId) {
  try {
    state.currentDraft = await api.getDraft(draftId);
    navigate("draft");
  } catch (err) {
    console.error(err);
  }
}

// -------------------------------------------------------------
// On DOM Ready
// -------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initApp();
});
