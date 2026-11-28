import { getLeaderboard } from "../api/challenges.js";
import { getStudentId } from "../domain/student.js";
import { byId, initPageMotion, makeIcon } from "../ui/common.js";
import { renderNav } from "../ui/nav.js";

function renderLeaderboard(entries) {
  const list = byId("leaderboardList");
  list.replaceChildren();

  const myStudentId = getStudentId();

  entries.forEach((entry) => {
    const item = document.createElement("li");
    item.className = "leaderboard-row";
    if (entry.student_id === myStudentId) {
      item.classList.add("is-you");
    }

    const rank = document.createElement("span");
    rank.className = "leaderboard-rank";
    rank.textContent = `#${entry.rank}`;

    // Middle column: "Zer0  Level 3  [You]" - the level sits right after the
    // name, in bold (styled by .leaderboard-level in styles.css).
    const name = document.createElement("span");
    name.className = "leaderboard-name";
    name.textContent = entry.display_name;

    const level = document.createElement("strong");
    level.className = "leaderboard-level";
    level.textContent = `Level ${entry.level}`;
    name.append(" ", level);

    if (entry.student_id === myStudentId) {
      const youTag = document.createElement("span");
      youTag.className = "pill";
      youTag.textContent = "You";
      name.append(" ", youTag);
    }

    // Right column: XP and streak pills.
    const stats = document.createElement("span");
    stats.className = "leaderboard-stats";
    const xpPill = document.createElement("span");
    xpPill.className = "pill";
    xpPill.textContent = `${entry.total_xp} XP`;
    const streakPill = document.createElement("span");
    streakPill.className = "pill";
    streakPill.append(
      makeIcon("fire"),
      document.createTextNode(` ${entry.current_streak}`),
    );
    stats.append(xpPill, streakPill);

    item.append(rank, name, stats);
    list.appendChild(item);
  });
}

async function loadLeaderboard() {
  try {
    const entries = await getLeaderboard(50);
    byId("leaderboardLoading").classList.add("hidden");

    if (!entries.length) {
      byId("leaderboardEmpty").classList.remove("hidden");
      return;
    }

    renderLeaderboard(entries);
    byId("leaderboardContent").classList.remove("hidden");
  } catch (error) {
    byId("leaderboardLoading").classList.add("hidden");
    byId("leaderboardEmpty").classList.remove("hidden");
    console.warn(`[leaderboard] ${error.message || error}`);
  }
}

function init() {
  initPageMotion();
  renderNav();
  loadLeaderboard();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
