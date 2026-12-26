/**
 * DraftLens Frontend Application Logic
 */

const SVG_ICONS = {
  lock: `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>`,
  dragon: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l6 7-3 11H9L6 10l6-7z"/></svg>`,
  herald: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`,
  baron: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15 9 22 9 16.5 14 18.5 21 12 17 5.5 21 7.5 14 2 9 9 9 12 2"/></svg>`,
  chevronRight: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"/></svg>`,
  check: `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>`,
};

const STYLE_LABELS = {
  "early-aggression": "前期进攻",
  "late-macro": "运营后期",
  skirmish: "打架型",
};

let state = {
  currentRoute: "overview",
  teams: [],
  champions: [],
  currentDraft: null,
  draftAnalysis: null,
  openDrafts: [],
  selectedHistoryDraftId: null,
  historyFilters: { status: "", team_id: "", series_type: "", query: "" },
  historyFilterTimeout: null,
  draftRecommendations: [],
  draftRecommendProfile: "balanced",
  draftRoleFilter: "ALL",
  draftSearchQuery: "",
  activeTeamModal: null,
  scoutMode: "single",
  lastMatchupPair: null,
};

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function renderObjectiveChips(objs = {}) {
  const d = objs.dragons ?? 0;
  const h = objs.heralds ?? 0;
  const b = objs.barons ?? 0;
  return `
    <span class="obj-chip-group">
      <span class="obj-chip" title="小龙">D<strong>${d}</strong></span>
      <span class="obj-chip" title="先锋">H<strong>${h}</strong></span>
      <span class="obj-chip" title="男爵">B<strong>${b}</strong></span>
    </span>
  `;
}

// -------------------------------------------------------------
// Router
// -------------------------------------------------------------
function navigate(route) {
  const validRoutes = ["overview", "teams", "scout", "draft", "history"];
  const target = validRoutes.includes(route) ? route : "overview";
  state.currentRoute = target;
  if (window.location.hash !== `#${target}`) {
    window.location.hash = target;
  }

  const topNav = document.getElementById("top-nav");
  if (topNav) topNav.classList.remove("mobile-open");
  const navToggle = document.getElementById("mobile-nav-toggle");
  if (navToggle) navToggle.setAttribute("aria-expanded", "false");

  document.querySelectorAll(".nav-link").forEach((link) => {
    const isActive = link.dataset.route === target;
    link.classList.toggle("active", isActive);
    if (isActive) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });

  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${target}`);
  });

  if (target === "overview") loadOverview();
  if (target === "teams") loadTeams();
  if (target === "scout") setupScoutView();
  if (target === "draft") loadDraftView();
  if (target === "history") loadHistoryView();
}

function quickScoutTeam(teamId) {
  navigate("scout");
  const scoutSelect = document.getElementById("scout-team-select");
  if (scoutSelect && teamId) {
    scoutSelect.value = teamId;
    fetchScoutReport();
  }
}

function toggleMobileNav() {
  const topNav = document.getElementById("top-nav");
  const navToggle = document.getElementById("mobile-nav-toggle");
  if (!topNav) return;
  const isOpen = topNav.classList.toggle("mobile-open");
  if (navToggle) navToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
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

// Close team modal on Escape key
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeTeamModal();
  }
});

// -------------------------------------------------------------
// Data Init (parallel fetch removes waterfall on initial render)
// -------------------------------------------------------------
async function initApp() {
  const hash = window.location.hash.replace("#", "") || "overview";
  try {
    const initialFetches = [api.getTeams(), api.getChampions()];
    if (hash === "overview") {
      initialFetches.push(api.getMatches("", 10), api.getStats());
    }
    const results = await Promise.all(initialFetches);
    state.teams = results[0];
    state.champions = results[1];
    populateTeamSelects();

    if (hash === "overview" && results.length === 4) {
      state.currentRoute = "overview";
      renderOverviewData(results[2], results[3]);
      document.querySelectorAll(".nav-link").forEach((link) => {
        const isActive = link.dataset.route === "overview";
        link.classList.toggle("active", isActive);
        if (isActive) {
          link.setAttribute("aria-current", "page");
        } else {
          link.removeAttribute("aria-current");
        }
      });
      document.querySelectorAll(".view-section").forEach((sec) => {
        sec.classList.toggle("active", sec.id === "view-overview");
      });
    } else {
      navigate(hash);
    }
  } catch (err) {
    console.error("Initialization error:", err);
    const tbody = document.getElementById("overview-matches-tbody");
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="7" style="color: var(--red-light);">加载数据失败，请确认本地后端服务已启动后刷新页面。</td></tr>`;
    }
  }
}

function populateTeamSelects() {
  const scoutSelect = document.getElementById("scout-team-select");
  const blueSelect = document.getElementById("draft-blue-team");
  const redSelect = document.getElementById("draft-red-team");
  const matchupOur = document.getElementById("matchup-our-team");
  const matchupOpp = document.getElementById("matchup-opp-team");
  if (!scoutSelect || !blueSelect || !redSelect) return;

  const options = state.teams
    .map((t) => `<option value="${escapeHTML(t.id)}">${escapeHTML(t.name)} (${escapeHTML(STYLE_LABELS[t.style] || t.style)})</option>`)
    .join("");

  scoutSelect.innerHTML = options;
  blueSelect.innerHTML = options;
  redSelect.innerHTML = options;
  if (state.teams.length > 1) redSelect.selectedIndex = 1;
  if (matchupOur && matchupOpp) {
    matchupOur.innerHTML = options;
    matchupOpp.innerHTML = options;
    if (state.teams.length > 1) matchupOpp.selectedIndex = 1;
  }
}

// -------------------------------------------------------------
// View 1: Overview
// -------------------------------------------------------------
function renderOverviewData(matches, stats) {
  const setTxt = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.innerText = val;
  };
  setTxt("stat-teams", stats.team_count);
  setTxt("stat-players", stats.player_count);
  setTxt("stat-champions", stats.champion_count);
  setTxt("stat-matches", stats.match_count);
  setTxt("stat-series", stats.series_count);

  const tbody = document.getElementById("overview-matches-tbody");
  if (!tbody) return;

  if (!matches || matches.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="color: var(--text-muted); text-align: center; padding: 24px;">暂无历史对局记录。</td></tr>`;
    return;
  }

  tbody.innerHTML = matches
    .map((m) => {
      const team = state.teams.find((t) => t.id === m.team_id) || { name: m.team_id };
      const opp = state.teams.find((t) => t.id === m.opponent_id) || { name: m.opponent_id };
      const isWin = m.result === "win";
      const dateStr = (m.played_at || "-").split(" ")[0];
      return `
        <tr>
          <td style="color: var(--text-muted);">${escapeHTML(dateStr)}</td>
          <td><strong>${escapeHTML(team.name)}</strong></td>
          <td>${escapeHTML(opp.name)}</td>
          <td><span class="badge ${isWin ? "badge-green" : "badge-red"}">${isWin ? "胜" : "负"}</span></td>
          <td>${Number(m.duration_minutes).toFixed(1)} min</td>
          <td>${renderObjectiveChips(m.objectives || {})}</td>
          <td><button type="button" class="table-action-btn" onclick="quickScoutTeam('${escapeHTML(m.team_id)}')">侦察主队</button></td>
        </tr>
      `;
    })
    .join("");
}

async function loadOverview() {
  try {
    const [matches, stats] = await Promise.all([api.getMatches("", 10), api.getStats()]);
    renderOverviewData(matches, stats);
  } catch (err) {
    console.error(err);
  }
}

// -------------------------------------------------------------
// View 2: Teams
// -------------------------------------------------------------
async function loadTeams(filterStyle = "") {
  document.querySelectorAll(".team-filter-btn").forEach((btn) => {
    btn.classList.toggle("active", (btn.dataset.style || "") === filterStyle);
  });

  try {
    const teams = await api.getTeams(filterStyle);
    const container = document.getElementById("teams-grid-container");
    if (!container) return;

    container.innerHTML = teams
      .map(
        (t) => `
      <div class="team-card" role="button" tabindex="0" onclick="openTeamModal('${escapeHTML(t.id)}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();openTeamModal('${escapeHTML(t.id)}');}">
        <div class="team-card-header">
          <div>
            <div class="team-name">${escapeHTML(t.name)}</div>
            <div class="team-region">${escapeHTML(t.region)}</div>
          </div>
          <span class="badge badge-blue">${escapeHTML(STYLE_LABELS[t.style] || t.style)}</span>
        </div>
        <div class="team-meta-list">
          <div>胜率：<strong style="color: var(--text-main);">${Math.round(t.win_rate * 100)}%</strong> · 场均 ${t.avg_game_minutes} min</div>
          <div>一血率：${Math.round(t.first_blood_rate * 100)}% · 场均视野：${t.avg_vision_score}</div>
        </div>
        <div class="team-card-link">查看选手名单与近况 ${SVG_ICONS.chevronRight}</div>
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

    document.getElementById("modal-team-name").innerText = `${team.name} · ${STYLE_LABELS[team.style] || team.style}`;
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
              return `
                <tr>
                  <td>${escapeHTML((m.played_at || "-").split(" ")[0])}</td>
                  <td>${escapeHTML(opp.name)}</td>
                  <td><span class="badge ${teamWon ? "badge-green" : "badge-red"}">${teamWon ? "胜" : "负"}</span></td>
                  <td>${Number(m.duration_minutes).toFixed(1)} min</td>
                  <td>${renderObjectiveChips(m.objectives || {})}</td>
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
  const styleDesc = {
    "early-aggression": "前期进攻型：高频入侵与前期越塔，强调前 15 分钟建立经济领先并控下小龙与先锋。",
    "late-macro": "运营后期型：稳健发育与视野压制，擅长 25 分钟后大龙拉扯与高胜率团战收割。",
    skirmish: "打架乱战型：高频率小规模接团，一血参与率高，通过连续滚雪球压缩比赛时长。",
  };
  if (descEl) {
    descEl.innerHTML = `
      <div style="margin-bottom: 8px; color: var(--text-main); font-weight: 600;">${escapeHTML(styleDesc[team.style] || `风格标签：${team.style}`)}</div>
      <div>一血侵略率：<strong style="color: var(--text-main);">${Math.round((team.first_blood_rate || 0) * 100)}%</strong> · 场均视野分：<strong style="color: var(--text-main);">${team.avg_vision_score}</strong></div>
      <div>资源控制：小龙 <strong style="color: var(--text-main);">${Math.round((obj.dragon || 0) * 100)}%</strong> / 先锋 <strong style="color: var(--text-main);">${Math.round((obj.herald || 0) * 100)}%</strong> / 男爵 <strong style="color: var(--text-main);">${Math.round((obj.baron || 0) * 100)}%</strong></div>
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

  ctx.strokeStyle = "#cbd5e1";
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

  ctx.fillStyle = "#4b5668";
  ctx.font = "12px sans-serif";
  ctx.textAlign = "center";
  axes.forEach((ax, idx) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
    const xEnd = cx + Math.cos(angle) * radius;
    const yEnd = cy + Math.sin(angle) * radius;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(xEnd, yEnd);
    ctx.stroke();

    const lx = cx + Math.cos(angle) * (radius + 17);
    const ly = cy + Math.sin(angle) * (radius + 17) + 4;
    ctx.fillText(ax.label, lx, ly);
  });

  ctx.beginPath();
  axes.forEach((ax, idx) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / axes.length;
    const x = cx + Math.cos(angle) * radius * ax.val;
    const y = cy + Math.sin(angle) * radius * ax.val;
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(30, 86, 160, 0.14)";
  ctx.fill();
  ctx.strokeStyle = "#1e56a0";
  ctx.lineWidth = 2;
  ctx.stroke();
}

function closeTeamModal() {
  const modal = document.getElementById("team-detail-modal");
  if (modal) modal.classList.remove("active");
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
    const matchupOur = document.getElementById("matchup-our-team");
    const matchupOpp = document.getElementById("matchup-opp-team");
    if (matchupOur && !matchupOur.value) matchupOur.value = state.teams[0].id;
    if (matchupOpp && !matchupOpp.value && state.teams.length > 1) matchupOpp.value = state.teams[1].id;
  }
  switchScoutMode(state.scoutMode || "single");
}

function switchScoutMode(mode) {
  const target = mode === "matchup" ? "matchup" : "single";
  state.scoutMode = target;
  const singlePane = document.getElementById("scout-mode-single");
  const matchupPane = document.getElementById("scout-mode-matchup");
  const tabSingle = document.getElementById("scout-tab-single");
  const tabMatchup = document.getElementById("scout-tab-matchup");
  if (singlePane) singlePane.style.display = target === "single" ? "block" : "none";
  if (matchupPane) matchupPane.style.display = target === "matchup" ? "block" : "none";
  if (tabSingle) {
    tabSingle.classList.toggle("active", target === "single");
    tabSingle.setAttribute("aria-selected", target === "single" ? "true" : "false");
  }
  if (tabMatchup) {
    tabMatchup.classList.toggle("active", target === "matchup");
    tabMatchup.setAttribute("aria-selected", target === "matchup" ? "true" : "false");
  }
}

async function fetchMatchupScout() {
  const ourId = document.getElementById("matchup-our-team")?.value;
  const oppId = document.getElementById("matchup-opp-team")?.value;
  const matchesCount = parseInt(document.getElementById("matchup-matches-count")?.value, 10) || 10;
  if (!ourId || !oppId) {
    showToast("请选择我方与对手战队", "error");
    return;
  }
  if (ourId === oppId) {
    showToast("我方战队与对手不能相同", "error");
    return;
  }
  try {
    const report = await api.getMatchupScoutReport(ourId, oppId, matchesCount);
    state.lastMatchupPair = { ourId, oppId };
    renderMatchupScout(report);
    showToast(`已生成 ${report.team_name} vs ${report.opponent_name} 赛前简报`, "success");
  } catch (err) {
    console.error(err);
  }
}

async function exportMatchupScout() {
  const ourId = document.getElementById("matchup-our-team")?.value;
  const oppId = document.getElementById("matchup-opp-team")?.value;
  const matchesCount = parseInt(document.getElementById("matchup-matches-count")?.value, 10) || 10;
  if (!ourId || !oppId || ourId === oppId) {
    showToast("请先选择两支不同的战队", "error");
    return;
  }
  try {
    await api.downloadMatchupScoutReport(ourId, oppId, matchesCount);
    showToast("赛前对阵简报 JSON 已下载", "success");
  } catch (err) {
    console.error(err);
  }
}

function launchDraftFromMatchup() {
  const ourId = state.lastMatchupPair?.ourId || document.getElementById("matchup-our-team")?.value;
  const oppId = state.lastMatchupPair?.oppId || document.getElementById("matchup-opp-team")?.value;
  navigate("draft");
  const blueSel = document.getElementById("draft-blue-team");
  const redSel = document.getElementById("draft-red-team");
  if (blueSel && ourId) blueSel.value = ourId;
  if (redSel && oppId) redSel.value = oppId;
}

function renderMatchupScout(report) {
  const empty = document.getElementById("matchup-empty-notice");
  const panel = document.getElementById("matchup-result-panel");
  if (empty) empty.style.display = "none";
  if (panel) panel.style.display = "block";

  const clash = report.style_clash || {};
  const deltas = report.macro_deltas || {};
  const h2h = report.head_to_head || {};

  document.getElementById("matchup-timing-badge").innerText = clash.timing_window || "--";
  document.getElementById("matchup-clash-headline").innerText = clash.headline || "--";
  document.getElementById("matchup-win-conditions").innerHTML = (clash.win_conditions || [])
    .map((line) => `<li>${escapeHTML(line)}</li>`)
    .join("");

  const h2hVal = document.getElementById("matchup-stat-h2h");
  if (h2h.matches_count > 0) {
    h2hVal.innerText = `${h2h.wins} : ${h2h.losses}`;
  } else {
    h2hVal.innerText = "0 场";
  }
  document.getElementById("matchup-stat-h2h-note").innerText = h2h.matches_count > 0
    ? `直接交手胜率 ${Math.round((h2h.win_rate || 0) * 100)}% · 场均 ${h2h.avg_duration_minutes}m`
    : "样例库暂无直接交手记录";

  const gd = Number(deltas.gold_diff_at_15 || 0);
  const gdEl = document.getElementById("matchup-stat-gd15");
  gdEl.innerText = `${gd > 0 ? "+" : ""}${gd}`;
  gdEl.style.color = gd >= 0 ? "var(--success-light)" : "var(--red-light)";
  document.getElementById("matchup-stat-gd15-sub").innerText =
    `我方 ${report.our_summary.gold_diff_at_15 > 0 ? "+" : ""}${report.our_summary.gold_diff_at_15} vs 对手 ${report.opponent_summary.gold_diff_at_15 > 0 ? "+" : ""}${report.opponent_summary.gold_diff_at_15}`;

  const vd = Number(deltas.avg_vision_score || 0);
  const vdEl = document.getElementById("matchup-stat-vision");
  vdEl.innerText = `${vd > 0 ? "+" : ""}${vd.toFixed(1)}`;
  vdEl.style.color = vd >= 0 ? "var(--success-light)" : "var(--red-light)";
  document.getElementById("matchup-stat-vision-sub").innerText =
    `我方 ${report.our_summary.avg_vision_score} vs 对手 ${report.opponent_summary.avg_vision_score}`;

  const dr = Math.round((deltas.dragon_rate || 0) * 100);
  const br = Math.round((deltas.baron_rate || 0) * 100);
  const fb = Math.round((deltas.first_blood_rate || 0) * 100);
  document.getElementById("matchup-stat-obj").innerText = `D ${dr >= 0 ? "+" : ""}${dr}% / B ${br >= 0 ? "+" : ""}${br}%`;
  document.getElementById("matchup-stat-obj-sub").innerText = `一血率差值 ${fb >= 0 ? "+" : ""}${fb}%`;

  const bpContainer = document.getElementById("matchup-ban-blueprint");
  bpContainer.innerHTML = (report.target_ban_blueprint || [])
    .map((item, idx) => `
      <div class="recommend-card">
        <div class="recommend-card-top">
          <div style="display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
            <span class="badge ${idx === 0 ? "badge-red" : "badge-gold"}">Ban ${idx + 1}</span>
            <strong style="font-size: 15px;">${escapeHTML(item.champion_name)}</strong>
            <span class="badge badge-muted">${escapeHTML(item.role)}</span>
          </div>
          <div class="recommend-score">${(item.threat_score * 100).toFixed(1)}</div>
        </div>
        <div style="display: flex; gap: 6px; flex-wrap: wrap;">
          <span class="badge ${item.contested ? "badge-gold" : "badge-red"}">${item.contested ? "双方争抢" : "对手独有威胁"}</span>
          <span class="badge badge-muted">${escapeHTML(item.player_name)}</span>
        </div>
        <ul class="recommend-reasons">
          ${(item.reasons || []).map((r) => `<li>${escapeHTML(r)}</li>`).join("")}
        </ul>
      </div>
    `)
    .join("");

  const rolesTbody = document.getElementById("matchup-roles-tbody");
  rolesTbody.innerHTML = (report.role_matchups || [])
    .map((row) => {
      const kdaDiff = Number(row.kda_delta || 0);
      const kdaColor = kdaDiff >= 0 ? "var(--success-light)" : "var(--red-light)";
      const contestedHtml = row.contested_champions.length
        ? row.contested_champions.map((c) => `<span class="pool-chip contested">${escapeHTML(c.champion_name)}</span>`).join("")
        : `<span style="color: var(--text-dim); font-size: 12px;">无重叠</span>`;
      const threatsHtml = row.opponent_threats
        .map((c) => `<span class="pool-chip threat">${escapeHTML(c.champion_name)} ${Math.round(c.comfort * 100)}%</span>`)
        .join("");
      const edgesHtml = row.our_comfort_edges
        .map((c) => `<span class="pool-chip edge">${escapeHTML(c.champion_name)} ${Math.round(c.comfort * 100)}%</span>`)
        .join("");
      return `
        <tr>
          <td><span class="badge badge-blue">${escapeHTML(row.role)}</span></td>
          <td>
            <strong>${escapeHTML(row.our_player)}</strong> vs ${escapeHTML(row.opponent_player)}
            <span style="margin-left: 6px; color: ${kdaColor}; font-weight: 600;">${kdaDiff >= 0 ? "+" : ""}${kdaDiff.toFixed(2)}</span>
          </td>
          <td><div class="chip-wrap">${contestedHtml}</div></td>
          <td><div class="chip-wrap">${threatsHtml}</div></td>
          <td><div class="chip-wrap">${edgesHtml}</div></td>
        </tr>
      `;
    })
    .join("");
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
    showToast(`已生成 ${report.team_name} 宏观侦察报告`, "success");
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
  const empty = document.getElementById("scout-empty-notice");
  if (empty) empty.style.display = "none";
  document.getElementById("scout-result-panel").style.display = "block";

  const compPrefEl = document.getElementById("scout-comp-pref");
  if (compPrefEl) compPrefEl.innerText = report.comp_preference || "--";
  document.getElementById("scout-summary-text").innerText = report.style_summary || "暂无风格总结";

  const goldEl = document.getElementById("scout-stat-gold15");
  goldEl.innerText = `${report.gold_diff_at_15 > 0 ? "+" : ""}${report.gold_diff_at_15}`;
  goldEl.style.color = report.gold_diff_at_15 >= 0 ? "var(--success-light)" : "var(--red-light)";

  document.getElementById("scout-stat-vision").innerText = report.avg_vision_score;
  document.getElementById("scout-stat-fb").innerText = `${Math.round(report.first_blood_rate * 100)}%`;
  document.getElementById("scout-stat-analyzed").innerText = `${report.matches_analyzed} 场`;

  const objs = report.objective_rates || {};
  document.getElementById("bar-dragon").style.width = `${Math.round((objs.dragon || 0) * 100)}%`;
  document.getElementById("label-dragon").innerText = `${Math.round((objs.dragon || 0) * 100)}%`;
  document.getElementById("bar-herald").style.width = `${Math.round((objs.herald || 0) * 100)}%`;
  document.getElementById("label-herald").innerText = `${Math.round((objs.herald || 0) * 100)}%`;
  document.getElementById("bar-baron").style.width = `${Math.round((objs.baron || 0) * 100)}%`;
  document.getElementById("label-baron").innerText = `${Math.round((objs.baron || 0) * 100)}%`;

  const timelineBadge = document.getElementById("scout-timeline-badge");
  if (timelineBadge) {
    if (report.objective_timeline_is_estimated) {
      timelineBadge.className = "badge badge-gold";
      timelineBadge.innerText = "包含估算时点 (旧记录补全)";
    } else {
      timelineBadge.className = "badge badge-muted";
      timelineBadge.innerText = "内置样例存储时点";
    }
  }

  drawGoldDiffCurve(report.gold_diff_curve || []);
  renderObjectiveTimeline(report.objective_timeline || []);

  const prefTbody = document.getElementById("scout-prefs-tbody");
  prefTbody.innerHTML = (report.champion_preferences || [])
    .map(
      (c) => `
    <tr>
      <td><span class="badge badge-blue">${escapeHTML(c.role)}</span></td>
      <td><strong>${escapeHTML(c.champion)}</strong></td>
      <td>${Math.round(c.pick_rate * 100)}%</td>
      <td><div style="width: 140px; background: var(--bg-inset); height: 7px; border-radius: 4px; overflow: hidden;"><div style="width: ${Math.round(c.pick_rate * 100)}%; background: var(--accent); height: 100%;"></div></div></td>
    </tr>
  `
    )
    .join("");
}

function renderObjectiveTimeline(matches) {
  const container = document.getElementById("scout-objective-timeline");
  if (!container) return;
  if (!matches.length) {
    container.innerHTML = '<div style="color: var(--text-muted); font-size: 13px;">当前样本没有可显示的目标事件时间点。</div>';
    return;
  }

  container.innerHTML = matches
    .map((match) => {
      const duration = Math.max(1, Number(match.duration_minutes) || 1);
      const markers = (match.events || [])
        .map((event, index) => {
          const minute = Math.max(0, Math.min(duration, Number(event.minute) || 0));
          const position = (minute / duration) * 100;
          const objectiveName = { dragon: "小龙", herald: "先锋", baron: "男爵" }[event.objective] || event.objective;
          const color = event.is_target_team ? "var(--blue-light)" : "var(--red-light)";
          const label = `${minute} 分钟 · ${event.team_name} 获得${objectiveName}${event.estimated ? " (估算)" : ""}`;
          const iconSvg = SVG_ICONS[event.objective] || "";
          return `<span title="${escapeHTML(label)}" style="position: absolute; left: ${position}%; top: ${2 + (index % 2) * 22}px; transform: translateX(-50%); width: 24px; height: 24px; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; border: 1.5px solid ${color}; background: var(--bg-secondary); color: ${color};">${iconSvg}</span>`;
        })
        .join("");
      return `
        <div style="padding: 10px 0; border-bottom: 1px solid var(--border-subtle);">
          <div style="display: flex; justify-content: space-between; gap: 12px; font-size: 12px; color: var(--text-muted);">
            <strong style="color: var(--text-main);">${escapeHTML(match.match_id)} · 对阵 ${escapeHTML(match.opponent_name)}</strong>
            <span class="tabular">${escapeHTML((match.played_at || "").split(" ")[0])} · ${duration.toFixed(1)} min</span>
          </div>
          <div style="position: relative; height: 54px; margin: 8px 12px 0;">
            <div style="position: absolute; top: 26px; left: 0; right: 0; height: 2px; background: var(--border-color);"></div>
            ${markers}
            <span class="tabular" style="position: absolute; top: 34px; left: 0; font-size: 11px; color: var(--text-dim);">0m</span>
            <span class="tabular" style="position: absolute; top: 34px; right: 0; font-size: 11px; color: var(--text-dim);">${duration.toFixed(0)}m</span>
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
    ctx.fillStyle = "#5d6a7e";
    ctx.font = "14px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("暂无经济曲线数据", width / 2, height / 2);
    return;
  }

  const padding = 44;
  const zeroY = height / 2;

  ctx.strokeStyle = "#cbd5e1";
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.beginPath();
  ctx.moveTo(padding, zeroY);
  ctx.lineTo(width - padding, zeroY);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = "#5d6a7e";
  ctx.font = "11px sans-serif";
  ctx.textAlign = "right";
  ctx.fillText("0", padding - 12, zeroY + 4);

  const maxDiff = Math.max(800, Math.ceil(Math.max(...curveData.map((d) => Math.abs(d.diff))) / 200) * 200);
  const points = curveData.map((pt, idx) => ({
    x: padding + (idx / Math.max(1, curveData.length - 1)) * (width - 2 * padding),
    y: zeroY - (pt.diff / maxDiff) * (height / 2 - padding),
    diff: pt.diff,
    minute: pt.minute,
  }));

  ctx.beginPath();
  ctx.moveTo(points[0].x, zeroY);
  points.forEach((p) => ctx.lineTo(p.x, p.y));
  ctx.lineTo(points[points.length - 1].x, zeroY);
  ctx.closePath();

  const isLeading = points[points.length - 1].diff >= 0;
  const grad = ctx.createLinearGradient(0, 0, 0, height);
  if (isLeading) {
    grad.addColorStop(0, "rgba(21, 115, 71, 0.16)");
    grad.addColorStop(1, "rgba(21, 115, 71, 0.0)");
  } else {
    grad.addColorStop(0, "rgba(180, 35, 47, 0.0)");
    grad.addColorStop(1, "rgba(180, 35, 47, 0.16)");
  }
  ctx.fillStyle = grad;
  ctx.fill();

  ctx.beginPath();
  ctx.strokeStyle = isLeading ? "#157347" : "#b4232f";
  ctx.lineWidth = 2.5;
  points.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
  ctx.stroke();

  points.forEach((p) => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
    ctx.strokeStyle = isLeading ? "#157347" : "#b4232f";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = p.diff >= 0 ? "#0f5836" : "#931c26";
    ctx.font = "bold 11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(`${p.diff > 0 ? "+" : ""}${p.diff}`, p.x, p.y - 10);

    ctx.fillStyle = "#5d6a7e";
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
    showToast(`选角系列赛 (${seriesType}) 创建成功`, "success");
    renderDraftView();
    refreshDraftInsights();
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
    if (state.currentDraft) refreshDraftInsights();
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
  panel.style.display = state.openDrafts.length ? "flex" : "none";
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
    refreshDraftInsights();
    showToast("已恢复系列赛选角进度", "success");
  } catch (err) {
    console.error(err);
  }
}

async function refreshDraftInsights() {
  const draft = state.currentDraft;
  if (!draft) return;
  await fetchDraftAnalysis();
  if (!draft.game_completed && draft.status !== "completed") {
    await fetchDraftRecommendations();
  }
}

async function fetchDraftAnalysis() {
  const draft = state.currentDraft;
  if (!draft) return;
  try {
    const analysis = await api.getDraftAnalysis(draft.id);
    state.draftAnalysis = analysis;
    renderDraftAnalysis(analysis);
  } catch (err) {
    console.error(err);
  }
}

function renderDraftAnalysis(analysis) {
  if (!analysis) return;
  const blueWr = Math.round((analysis.blue.matchup_winrate || 0.5) * 100);
  const redWr = 100 - blueWr;
  const blueEdge = (analysis.blue.edge_score * 100).toFixed(1);
  const redEdge = (analysis.red.edge_score * 100).toFixed(1);

  document.getElementById("edge-blue-label").innerText = `蓝方综合 ${blueEdge} · 对阵胜率 ${blueWr}%`;
  document.getElementById("edge-red-label").innerText = `红方综合 ${redEdge} · 对阵胜率 ${redWr}%`;
  document.getElementById("edge-blue-metrics").innerText =
    `协同 ${analysis.blue.ally_synergy >= 0 ? "+" : ""}${analysis.blue.ally_synergy.toFixed(2)} · 克制 ${analysis.blue.counter_delta >= 0 ? "+" : ""}${analysis.blue.counter_delta.toFixed(2)} · 绝活 ${analysis.blue.comfort_hits}`;
  document.getElementById("edge-red-metrics").innerText =
    `协同 ${analysis.red.ally_synergy >= 0 ? "+" : ""}${analysis.red.ally_synergy.toFixed(2)} · 克制 ${analysis.red.counter_delta >= 0 ? "+" : ""}${analysis.red.counter_delta.toFixed(2)} · 绝活 ${analysis.red.comfort_hits}`;

  const bar = document.getElementById("edge-bar-blue");
  if (bar) {
    const blueShare = Math.min(90, Math.max(10, 50 + (analysis.edge_diff || 0) * 180));
    bar.style.width = `${blueShare}%`;
  }

  const badge = document.getElementById("edge-favored-badge");
  if (badge) {
    if (analysis.favored_side === "blue") {
      badge.className = "badge badge-blue";
      badge.innerText = "蓝方阵容占优";
    } else if (analysis.favored_side === "red") {
      badge.className = "badge badge-red";
      badge.innerText = "红方阵容占优";
    } else {
      badge.className = "badge badge-muted";
      badge.innerText = "双方均势";
    }
  }

  const poolHealth = document.getElementById("fearless-pool-health");
  if (poolHealth && Array.isArray(analysis.fearless_pool)) {
    poolHealth.innerHTML = analysis.fearless_pool
      .map((item) => {
        const cls = item.scarcity ? "badge-red" : "badge-muted";
        return `<span class="badge ${cls} tabular" title="全局锁定 ${item.series_locked} / 本局已用 ${item.current_used}">${escapeHTML(item.role)} 剩 ${item.available}</span>`;
      })
      .join("");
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

  document.getElementById("draft-blue-name").innerText = draft.blue_team_name;
  document.getElementById("draft-red-name").innerText = draft.red_team_name;
  document.getElementById("draft-score-display").innerText = `${draft.blue_score} : ${draft.red_score}`;
  document.getElementById("draft-series-meta").innerText = `${draft.series_type} · Game ${draft.current_game}`;

  const undoBtn = document.getElementById("draft-undo-btn");
  if (undoBtn) {
    undoBtn.disabled = draft.status === "completed" || draft.current_turn_index <= 0;
  }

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
    turnText.innerText = "本局选角完成，请结算胜者并进入下一局";
    nextGameBtn.style.display = "flex";
  } else if (draft.current_turn) {
    nextGameBtn.style.display = "none";
    const ct = draft.current_turn;
    turnPulse.style.display = "block";
    turnBanner.className = `turn-banner ${ct.side === "blue" ? "blue-active" : "red-active"}`;
    turnPulse.style.backgroundColor = ct.side === "blue" ? "var(--blue-team)" : "var(--red-team)";
    turnText.innerText = `轮次 ${ct.index + 1}/20: ${ct.label}`;
  }

  const currGame = draft.games[draft.games.length - 1];
  renderBanSlots("blue-bans-row", currGame.blue_bans, 5);
  renderBanSlots("red-bans-row", currGame.red_bans, 5);
  renderPickSlots("blue-picks-list", currGame.blue_picks, "blue");
  renderPickSlots("red-picks-list", currGame.red_picks, "red");

  renderFearlessLockedStrip(draft.series_picked_champions || []);
  renderDraftSeriesHistoryStrip(draft);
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
        <div style="flex: 1; min-width: 150px; background: var(--bg-primary); border: 1px solid var(--border-color); border-radius: 6px; padding: 5px 9px; font-size: 11px;">
          <div style="display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 2px;">
            <strong>G${game.game_number}</strong>
            <span class="badge ${badgeClass}" style="padding: 1px 6px; font-size: 10px;">${winnerLabel}</span>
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
      html += `<div class="ban-slot filled" title="${escapeHTML(ban.champion_name)}">${escapeHTML(ban.champion_name)}</div>`;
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
      const color = champ.avatar_color || (side === "blue" ? "#1e56a0" : "#b4232f");
      html += `
        <div class="pick-slot filled ${side}">
          <div class="slot-avatar" style="background-color: ${color};">${escapeHTML(champ.name ? champ.name.substring(0, 2) : "P")}</div>
          <div class="slot-info">
            <div class="slot-champ-name">${escapeHTML(pick.champion_name)}</div>
            <div class="slot-role-label">${escapeHTML(pick.role || roles[i])}</div>
          </div>
        </div>
      `;
    } else {
      const nextRole = remainingRoles[emptyIdx] || roles[i];
      emptyIdx += 1;
      html += `
        <div class="pick-slot">
          <div class="slot-avatar empty-avatar">${i + 1}</div>
          <div class="slot-info">
            <div class="slot-champ-name" style="color: var(--text-dim);">等待 Pick</div>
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
      return `<span class="badge badge-red">${SVG_ICONS.lock} ${escapeHTML(champ.name)}</span>`;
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
        lockTag = `<span class="fearless-lock-tag">已锁</span>`;
      } else if (isFearlessLocked && currentAction === "ban") {
        lockTag = `<span class="fearless-lock-tag ban-warning">已选</span>`;
        onClickAttr = `onclick="onChampionClick('${escapeHTML(c.id)}')"`;
      } else {
        onClickAttr = `onclick="onChampionClick('${escapeHTML(c.id)}')"`;
      }

      return `
        <div class="${cardClass}" ${onClickAttr} title="${escapeHTML(c.name)} - ${escapeHTML(c.title)}">
          ${lockTag}
          <div class="champ-avatar" style="background-color: ${c.avatar_color || "#1e56a0"};">
            ${escapeHTML(c.name.substring(0, 2))}
          </div>
          <div class="champ-name">${escapeHTML(c.name)}</div>
          <div class="champ-role">${escapeHTML(c.role)} · ${Math.round(c.win_rate * 100)}%</div>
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
    const updated = ct.action === "ban"
      ? await api.banChampion(draft.id, championId, ct.side)
      : await api.pickChampion(draft.id, championId, ct.side);
    state.currentDraft = updated;
    renderDraftView();
    refreshDraftInsights();
  } catch (err) {
    console.error("Action error:", err);
  }
}

async function undoLastDraftTurn() {
  const draft = state.currentDraft;
  if (!draft) return;
  try {
    const updated = await api.undoDraftTurn(draft.id);
    state.currentDraft = updated;
    showToast("已撤销上一手禁选操作", "info");
    renderDraftView();
    refreshDraftInsights();
  } catch (err) {
    console.error("Undo error:", err);
  }
}

function onRecommendProfileChange(profile) {
  state.draftRecommendProfile = profile || "balanced";
  fetchDraftRecommendations();
}

async function fetchDraftRecommendations() {
  const draft = state.currentDraft;
  if (!draft || draft.game_completed) return;
  try {
    const res = await api.getRecommendations(draft.id, state.draftRecommendProfile);
    state.draftRecommendations = res.recommendations || [];
    renderRecommendations(res);
  } catch (err) {
    console.error(err);
  }
}

function renderScoreBreakdown(bd) {
  if (!bd) return "";
  const items = bd.mode === "ban"
    ? [
        { label: "版本威胁", color: "#1e56a0", data: bd.meta_threat },
        { label: "阻断协同", color: "#4f7ab8", data: bd.enemy_synergy },
        { label: "克制威胁", color: "#b4232f", data: bd.counter_threat },
        { label: "对手绝活", color: "#a66c00", data: bd.enemy_comfort },
      ]
    : [
        { label: "对阵胜率", color: "#1e56a0", data: bd.winrate },
        { label: "队伍协同", color: "#4f7ab8", data: bd.synergy },
        { label: "对线克制", color: "#157347", data: bd.counter },
        { label: "选手绝活", color: "#a66c00", data: bd.comfort },
      ];

  return `
    <div class="breakdown-grid">
      ${items.map(({ label, color, data }) => {
        if (!data) return "";
        const pct = Math.max(0, Math.min(100, Math.round((data.raw || 0) * 100)));
        const contrib = Math.round((data.contribution || 0) * 1000) / 10;
        return `
          <div class="breakdown-item">
            <div class="breakdown-label-row">
              <span>${label}</span>
              <span>+${contrib.toFixed(1)}</span>
            </div>
            <div class="breakdown-bar">
              <div class="breakdown-fill" style="width: ${pct}%; background-color: ${color};"></div>
            </div>
          </div>
        `;
      }).join("")}
    </div>
  `;
}

function renderRecommendations(recMeta = null) {
  const container = document.getElementById("recommend-cards-grid");
  const modeTitle = document.getElementById("recommend-mode-title");
  const targetRolesBadge = document.getElementById("recommend-target-roles");
  const scarcityBadge = document.getElementById("recommend-scarcity-badge");
  const guardBadge = document.getElementById("recommend-guard-badge");
  if (!container) return;

  if (recMeta) {
    const isBan = recMeta.action === "ban";
    if (modeTitle) {
      modeTitle.innerText = isBan
        ? "Ban 位封锁推荐 (自动跳过 Fearless 已锁英雄)"
        : "Pick 位选角推荐 (自动补齐未占位置)";
    }
    if (targetRolesBadge) {
      const rolesText = (recMeta.target_roles || []).join(" / ") || "全位置";
      targetRolesBadge.innerText = isBan ? `敌方未选: ${rolesText}` : `我方空缺: ${rolesText}`;
    }
    if (scarcityBadge) {
      const alerts = recMeta.scarcity_alert_roles || [];
      const pinches = recMeta.pinch_target_roles || [];
      if (pinches.length) {
        scarcityBadge.className = "badge badge-red";
        scarcityBadge.innerText = `绝杀封锁位: ${pinches.join(", ")}`;
      } else if (alerts.length) {
        scarcityBadge.className = "badge badge-red";
        scarcityBadge.innerText = `全局BP紧缺位: ${alerts.join(", ")}`;
      } else if (recMeta.excluded_fearless_count > 0) {
        scarcityBadge.className = "badge badge-gold";
        scarcityBadge.innerText = `已排除 ${recMeta.excluded_fearless_count} 位锁定英雄`;
      } else {
        scarcityBadge.className = "badge badge-gold";
        scarcityBadge.innerText = "Top 3 候选与因素拆解";
      }
    }
    if (guardBadge) {
      if (recMeta.self_choke_guarded_count > 0) {
        guardBadge.style.display = "inline-flex";
        guardBadge.innerText = `自锁保护已跳过 ${recMeta.self_choke_guarded_count} 位`;
      } else {
        guardBadge.style.display = "none";
      }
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
        <div style="display: flex; align-items: center; gap: 7px; flex-wrap: wrap;">
          <span class="badge ${idx === 0 ? "badge-gold" : "badge-blue"}">Top ${idx + 1}</span>
          <strong style="font-size: 15px;">${escapeHTML(r.champion_name)}</strong>
          <span class="badge badge-muted">${escapeHTML(r.role)}</span>
          ${r.scarcity_priority ? `<span class="badge badge-red">紧缺保底</span>` : ""}
          ${r.pinch_target ? `<span class="badge badge-red">绝杀封锁</span>` : ""}
        </div>
        <div class="recommend-score">${(r.score * 100).toFixed(1)}</div>
      </div>
      ${renderScoreBreakdown(r.score_breakdown)}
      <ul class="recommend-reasons">
        ${r.reasons.map((rs) => `<li>${escapeHTML(rs)}</li>`).join("")}
      </ul>
      <button type="button" class="btn btn-secondary btn-sm" onclick="onChampionClick('${escapeHTML(r.champion_id)}')">
        ${SVG_ICONS.check} 一键执行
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
    showToast(updated.status === "completed" ? "系列赛已完结，可在历史页复盘" : `已进入 Game ${updated.current_game}，全局锁定已更新`, "success");
    renderDraftView();
    refreshDraftInsights();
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
        <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin-bottom: 16px;">
          <div class="form-group" style="min-width: 140px;">
            <label class="form-label" for="history-status-filter">状态</label>
            <select id="history-status-filter" class="form-select" onchange="updateHistoryFilters()">
              <option value="" ${state.historyFilters.status === "" ? "selected" : ""}>全部</option>
              <option value="in_progress" ${state.historyFilters.status === "in_progress" ? "selected" : ""}>进行中</option>
              <option value="completed" ${state.historyFilters.status === "completed" ? "selected" : ""}>已完结</option>
            </select>
          </div>
          <div class="form-group" style="min-width: 160px;">
            <label class="form-label" for="history-team-filter">战队</label>
            <select id="history-team-filter" class="form-select" onchange="updateHistoryFilters()">${teamOptions}</select>
          </div>
          <div class="form-group" style="min-width: 120px;">
            <label class="form-label" for="history-type-filter">赛制</label>
            <select id="history-type-filter" class="form-select" onchange="updateHistoryFilters()">
              <option value="" ${state.historyFilters.series_type === "" ? "selected" : ""}>全部</option>
              <option value="BO1" ${state.historyFilters.series_type === "BO1" ? "selected" : ""}>BO1</option>
              <option value="BO3" ${state.historyFilters.series_type === "BO3" ? "selected" : ""}>BO3</option>
              <option value="BO5" ${state.historyFilters.series_type === "BO5" ? "selected" : ""}>BO5</option>
            </select>
          </div>
          <div class="form-group" style="flex: 1; min-width: 180px;">
            <label class="form-label" for="history-query-filter">名称或战队搜索</label>
            <input id="history-query-filter" class="form-input" value="${escapeHTML(state.historyFilters.query)}" placeholder="输入系列赛名或战队名" oninput="updateHistoryFilters()">
          </div>
        </div>
        ${drafts.length ? `
          <div class="history-archive-scroll">
            ${drafts.map((draft) => {
              const id = escapeHTML(draft.id);
              const title = draft.series_name || `${draft.blue_team_name} vs ${draft.red_team_name}`;
              return `
                <div class="history-row-card ${draft.id === selectedDraft?.id ? "selected" : ""}">
                  <button type="button" class="history-row-trigger" onclick="loadHistoryView('${id}')">
                    <span class="history-row-info">
                      <span class="history-row-title">${escapeHTML(title)}</span>
                      <span class="history-row-meta">
                        ${escapeHTML(draft.blue_team_name)} vs ${escapeHTML(draft.red_team_name)} · ${escapeHTML(draft.series_type)} · ${draft.blue_score}:${draft.red_score} · G${draft.current_game}
                      </span>
                    </span>
                    <span class="badge ${draft.status === "completed" ? "badge-gold" : "badge-blue"}">${draft.status === "completed" ? "已完结" : "进行中"}</span>
                  </button>
                  <div class="history-row-actions">
                    ${draft.status === "in_progress" ? `<button type="button" class="btn btn-secondary btn-sm" onclick="resumeDraftFromHistory('${id}')">恢复</button>` : ""}
                    <button type="button" class="btn btn-secondary btn-sm" onclick="renameSeries('${id}')">重命名</button>
                    <button type="button" class="btn btn-secondary btn-sm" onclick="exportSeries('${id}')">导出</button>
                    <button type="button" class="btn btn-secondary btn-sm btn-ghost-danger" onclick="deleteSeries('${id}')">删除</button>
                  </div>
                </div>
              `;
            }).join("")}
          </div>
        ` : `<div style="color: var(--text-muted); font-size: 13px; padding: 12px 0;">${state.historyFilters.status || state.historyFilters.team_id || state.historyFilters.series_type || state.historyFilters.query ? "没有符合筛选条件的系列赛。" : "暂无系列赛记录，请先在选角模拟中创建系列赛。"}</div>`}
      </div>
      <div id="history-detail-container"></div>
    `;

    if (!selectedDraft) return;

    const hist = await api.getDraftHistory(selectedDraft.id);
    const detailContainer = document.getElementById("history-detail-container");
    if (!detailContainer) return;

    const summary = hist.series_summary || {};
    const remainingChips = summary.remaining_by_role
      ? Object.entries(summary.remaining_by_role)
          .map(([r, cnt]) => `<span class="role-rem-chip">${escapeHTML(r)} ${cnt}</span>`)
          .join("")
      : "--";

    detailContainer.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">系列赛复盘 (${escapeHTML(hist.series_type)})</div>
          <div style="display: flex; gap: 8px; align-items: center;">
            <span class="badge badge-gold">${hist.status === "completed" ? "已完结" : "进行中"}</span>
            <button type="button" class="btn btn-secondary btn-sm" onclick="exportSeries('${escapeHTML(selectedDraft.id)}')">导出 JSON</button>
          </div>
        </div>
        <div style="margin-bottom: 16px; font-size: 16px; font-weight: 700;" class="tabular">
          <span style="color: var(--blue-light);">${escapeHTML(hist.blue_team.name)}</span>
          <span style="color: var(--text-muted); margin: 0 10px;">${hist.blue_team.score} : ${hist.red_team.score}</span>
          <span style="color: var(--red-light);">${escapeHTML(hist.red_team.name)}</span>
        </div>

        <div class="series-summary-grid">
          <div class="summary-mini-card">
            <div class="summary-mini-label">已结算局数</div>
            <div class="summary-mini-val">${summary.completed_games ?? 0} / ${hist.total_games}</div>
          </div>
          <div class="summary-mini-card">
            <div class="summary-mini-label">已用独特英雄</div>
            <div class="summary-mini-val">${summary.unique_champions_picked ?? 0} / ${summary.total_champion_pool ?? 60}</div>
          </div>
          <div class="summary-mini-card">
            <div class="summary-mini-label">蓝 / 红绝活命中</div>
            <div class="summary-mini-val">${summary.blue_comfort_picks ?? 0} / ${summary.red_comfort_picks ?? 0}</div>
          </div>
          <div class="summary-mini-card">
            <div class="summary-mini-label">各位置剩余池</div>
            <div class="role-rem-chips">${remainingChips}</div>
          </div>
        </div>

        <div>
          ${hist.games
            .map(
              (game) => `
            <div style="background-color: var(--bg-primary); border: 1px solid var(--border-color); border-radius: 8px; padding: 14px; margin-bottom: 10px;">
              <div style="display: flex; justify-content: space-between; margin-bottom: 8px;">
                <strong>Game ${game.game_number}</strong>
                <span class="badge ${game.winner === "blue" ? "badge-blue" : game.winner === "red" ? "badge-red" : "badge-muted"}">${game.winner ? (game.winner === "blue" ? "蓝方胜" : "红方胜") : "选角中"}</span>
              </div>
              <div style="font-size: 12px; color: var(--text-dim); margin-bottom: 3px;">
                蓝方 Bans: ${escapeHTML((game.blue_bans || []).map((ban) => ban.champion_name).join(", ") || "无")}
              </div>
              <div style="font-size: 12px; color: var(--text-dim); margin-bottom: 7px;">
                红方 Bans: ${escapeHTML((game.red_bans || []).map((ban) => ban.champion_name).join(", ") || "无")}
              </div>
              <div style="font-size: 13px; color: var(--text-muted); margin-bottom: 4px;">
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
