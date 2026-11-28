import {
  getStudentHistory,
  getStudentProgress,
  setDisplayName,
} from "../api/challenges.js";
import { BADGE_CATALOG } from "../domain/badges.js";
import { getStudentId } from "../domain/student.js";
import { byId, initPageMotion, makeIcon, setLog, showToast } from "../ui/common.js";
import { renderLevelProgress } from "../ui/level-progress.js";
import { renderNav } from "../ui/nav.js";

function renderStats(progress) {
  // The bar shows the level itself, so there's no separate "Level N" pill.
  renderLevelProgress(byId("profileLevelProgress"), progress);

  const pills = byId("profilePills");
  pills.replaceChildren();
  [
    `${progress.total_xp} XP total`,
    `Streak: ${progress.current_streak} day${progress.current_streak === 1 ? "" : "s"}`,
    `Longest streak: ${progress.longest_streak}`,
    `${progress.total_submissions} submission${progress.total_submissions === 1 ? "" : "s"}`,
    `${progress.perfect_score_count} perfect score${progress.perfect_score_count === 1 ? "" : "s"}`,
  ].forEach((text) => {
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = text;
    pills.appendChild(pill);
  });

  if (progress.has_custom_name) {
    byId("displayNameInput").value = progress.display_name;
  }
}

function renderBadges(earnedBadgeIds) {
  const grid = byId("badgeGrid");
  grid.replaceChildren();

  BADGE_CATALOG.forEach((badge) => {
    const earned = earnedBadgeIds.includes(badge.id);

    const item = document.createElement("li");
    item.className = "badge-tile";
    if (!earned) item.classList.add("locked");

    const icon = document.createElement("span");
    icon.className = "badge-tile-icon";
    icon.appendChild(makeIcon(earned ? "medal" : "lock-simple"));

    const name = document.createElement("strong");
    name.textContent = badge.name;

    const description = document.createElement("span");
    description.textContent = badge.description;

    item.append(icon, name, description);
    grid.appendChild(item);
  });
}

function renderHistory(history) {
  const list = byId("historyList");
  list.replaceChildren();

  if (!history.length) {
    byId("historyEmpty").classList.remove("hidden");
    return;
  }

  history.forEach((entry) => {
    const item = document.createElement("li");
    item.className = "history-row";

    const repo = document.createElement("span");
    repo.className = "history-repo";
    repo.textContent = entry.repo;

    const meta = document.createElement("span");
    meta.className = "history-meta";
    const when = new Date(entry.created_at);
    meta.textContent = `${entry.task_type} · ${when.toLocaleDateString()}`;

    const score = document.createElement("span");
    score.className = "pill";
    score.textContent = `${entry.score}/100`;

    item.append(repo, meta, score);
    list.appendChild(item);
  });
}

function bindDisplayNameForm(studentId) {
  byId("displayNameForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = byId("displayNameInput").value.trim();
    if (!value) return;

    try {
      await setDisplayName(studentId, value);
      showToast("Display name saved.");
    } catch (error) {
      setLog(byId("profileLoading"), error.message || String(error), "error");
    }
  });
}

async function loadProfile() {
  const studentId = getStudentId();
  bindDisplayNameForm(studentId);

  try {
    const [progress, history] = await Promise.all([
      getStudentProgress(studentId),
      getStudentHistory(studentId),
    ]);

    byId("profileLoading").classList.add("hidden");
    renderStats(progress);
    renderBadges(progress.badges);
    renderHistory(history);
    byId("profileContent").classList.remove("hidden");
  } catch (error) {
    byId("profileLoading").classList.add("hidden");
    console.warn(`[profile] ${error.message || error}`);
  }
}

function init() {
  initPageMotion();
  renderNav();
  loadProfile();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
