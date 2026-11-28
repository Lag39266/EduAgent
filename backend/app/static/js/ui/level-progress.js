// The level progress bar shown on the Practice (daily) and Profile pages.
//
//   Level 3                          25 / 100 XP · 75 XP to Level 4
//   [██████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░]
//
// The numbers come from the backend (level_progress() in
// services/gamification.py), so the bar always matches the real level rules.
// To change how it LOOKS, edit the "Level progress bar" section of styles.css.

// Used only if the backend didn't send the numbers (e.g. an older server).
// Must match XP_PER_LEVEL in services/gamification.py.
const FALLBACK_XP_PER_LEVEL = 100;

function readNumbers(progress) {
  const totalXp = Number(progress?.total_xp) || 0;
  const level = Number(progress?.level) || 1;

  let xpPerLevel = Number(progress?.xp_per_level);
  if (!Number.isFinite(xpPerLevel) || xpPerLevel <= 0) {
    xpPerLevel = FALLBACK_XP_PER_LEVEL;
  }

  let xpIntoLevel = Number(progress?.xp_into_level);
  if (!Number.isFinite(xpIntoLevel)) {
    xpIntoLevel = totalXp % xpPerLevel;
  }

  return { level, xpPerLevel, xpIntoLevel, xpToNext: xpPerLevel - xpIntoLevel };
}

/** Draw the bar into `container`, replacing whatever was there. */
export function renderLevelProgress(container, progress) {
  if (!container) {
    return;
  }
  const { level, xpPerLevel, xpIntoLevel, xpToNext } = readNumbers(progress);
  const percent = Math.max(0, Math.min(100, (xpIntoLevel / xpPerLevel) * 100));
  const nextLevel = level + 1;

  const wrapper = document.createElement("div");
  wrapper.className = "level-progress";

  // Top line: "Level 3" on the left, the XP numbers on the right.
  const header = document.createElement("div");
  header.className = "level-progress-header";
  const levelLabel = document.createElement("strong");
  levelLabel.textContent = `Level ${level}`;
  const numbers = document.createElement("span");
  numbers.textContent = `${xpIntoLevel} / ${xpPerLevel} XP · ${xpToNext} XP to Level ${nextLevel}`;
  header.append(levelLabel, numbers);

  // The bar itself: a grey track with a coloured fill inside it.
  const track = document.createElement("div");
  track.className = "level-progress-track";
  track.setAttribute("role", "progressbar");
  track.setAttribute("aria-label", `Progress to level ${nextLevel}`);
  track.setAttribute("aria-valuemin", "0");
  track.setAttribute("aria-valuemax", String(xpPerLevel));
  track.setAttribute("aria-valuenow", String(xpIntoLevel));
  const fill = document.createElement("div");
  fill.className = "level-progress-fill";
  fill.style.width = `${percent}%`;
  track.appendChild(fill);

  wrapper.append(header, track);
  container.replaceChildren(wrapper);
}
