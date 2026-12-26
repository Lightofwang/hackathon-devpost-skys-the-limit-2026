/**
 * DraftLens Frontend API Client
 */

const API_BASE = "/api";

const TOAST_ICONS = {
  error: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#b4232f" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>`,
  success: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#157347" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><polyline points="9 12 11 14 15 10"/></svg>`,
  info: `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#1e56a0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>`,
};

function escapeToastText(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[ch]);
}

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.setAttribute("role", type === "error" ? "alert" : "status");
  const icon = TOAST_ICONS[type] || TOAST_ICONS.info;
  toast.innerHTML = `<span class="toast-icon">${icon}</span><div>${escapeToastText(message)}</div>`;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transition = "opacity 0.25s ease";
    setTimeout(() => toast.remove(), 260);
  }, 4000);
}

async function request(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint}`;
  try {
    const res = await fetch(url, {
      headers: {
        "Content-Type": "application/json",
        ...options.headers,
      },
      ...options,
    });

    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      const errMsg = data.detail || `请求失败 (HTTP ${res.status})`;
      showToast(errMsg, "error");
      throw new Error(errMsg);
    }
    return data;
  } catch (err) {
    if (!err.message.includes("HTTP")) {
      showToast(err.message || "网络请求异常", "error");
    }
    throw err;
  }
}

const api = {
  getHealth: () => request("/health"),
  getGridStatus: () => request("/grid/status"),
  getStats: () => request("/stats"),
  getTeams: (style = "") => request(style ? `/teams?style=${encodeURIComponent(style)}` : "/teams"),
  getTeamDetail: (id) => request(`/teams/${id}`),
  getPlayers: (teamId = "") => request(teamId ? `/players?team_id=${teamId}` : "/players"),
  getMatches: (teamId = "", limit = 20) => request(`/matches?team_id=${teamId}&limit=${limit}`),
  getChampions: (role = "") => request(role ? `/champions?role=${encodeURIComponent(role)}` : "/champions"),
  getScoutReport: (teamId, matches = 5) => request(`/scout/${teamId}?matches=${matches}`),
  getMatchupScoutReport: (teamId, opponentId, matches = 10) =>
    request(`/scout/matchup?team_id=${encodeURIComponent(teamId)}&opponent_id=${encodeURIComponent(opponentId)}&matches=${matches}`),
  downloadMatchupScoutReport: async (teamId, opponentId, matches = 10) => {
    let response;
    try {
      response = await fetch(
        `${API_BASE}/scout/matchup/export?team_id=${encodeURIComponent(teamId)}&opponent_id=${encodeURIComponent(opponentId)}&matches=${matches}`
      );
    } catch (err) {
      showToast("下载对阵简报失败，请检查网络连接", "error");
      throw err;
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const message = data.detail || `请求失败 (HTTP ${response.status})`;
      showToast(message, "error");
      throw new Error(message);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `draftlens-matchup-${teamId}-vs-${opponentId}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  downloadScoutReport: async (teamId, matches = 5) => {
    let response;
    try {
      response = await fetch(`${API_BASE}/scout/${encodeURIComponent(teamId)}/export?matches=${matches}`);
    } catch (err) {
      showToast("下载侦察报告失败，请检查网络连接", "error");
      throw err;
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const message = data.detail || `请求失败 (HTTP ${response.status})`;
      showToast(message, "error");
      throw new Error(message);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `draftlens-scout-${teamId}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  createDraft: (blueId, redId, seriesType = "BO3", seriesName = "") =>
    request("/draft", {
      method: "POST",
      body: JSON.stringify({ blue_team_id: blueId, red_team_id: redId, series_type: seriesType, series_name: seriesName }),
    }),
  getDrafts: (filters = {}) => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
      if (value) params.set(key, value);
    });
    const query = params.toString();
    return request(query ? `/draft?${query}` : "/draft");
  },
  getDraft: (draftId) => request(`/draft/${draftId}`),
  getDraftAnalysis: (draftId) => request(`/draft/${draftId}/analysis`),
  renameDraft: (draftId, seriesName) =>
    request(`/draft/${draftId}`, {
      method: "PATCH",
      body: JSON.stringify({ series_name: seriesName }),
    }),
  deleteDraft: (draftId) => request(`/draft/${draftId}`, { method: "DELETE" }),
  undoDraftTurn: (draftId) => request(`/draft/${draftId}/undo`, { method: "POST" }),
  banChampion: (draftId, championId, side) =>
    request(`/draft/${draftId}/ban`, {
      method: "POST",
      body: JSON.stringify({ champion_id: championId, side: side }),
    }),
  pickChampion: (draftId, championId, side) =>
    request(`/draft/${draftId}/pick`, {
      method: "POST",
      body: JSON.stringify({ champion_id: championId, side: side }),
    }),
  getRecommendations: (draftId, profile = "balanced", role = "") => {
    const params = new URLSearchParams();
    if (profile) params.set("profile", profile);
    if (role) params.set("role", role);
    const qs = params.toString();
    return request(qs ? `/draft/${draftId}/recommend?${qs}` : `/draft/${draftId}/recommend`, {
      method: "POST",
    });
  },
  advanceNextGame: (draftId, winner = null) =>
    request(`/draft/${draftId}/next-game`, {
      method: "POST",
      body: JSON.stringify({ winner: winner }),
    }),
  getDraftHistory: (draftId) => request(`/draft/${draftId}/history`),
  downloadDraftHistory: async (draftId) => {
    let response;
    try {
      response = await fetch(`${API_BASE}/draft/${draftId}/history/export`);
    } catch (err) {
      showToast("下载复盘失败，请检查网络连接", "error");
      throw err;
    }
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const message = data.detail || `请求失败 (HTTP ${response.status})`;
      showToast(message, "error");
      throw new Error(message);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `draftlens-${draftId}-history.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};

window.api = api;
window.showToast = showToast;
