import {
  createDailyChallenge,
  getDailyLanguages,
  getStudentProgress,
} from "../api/challenges.js";
import { getStudentId } from "../domain/student.js";
import { startWorkflow, stepUrl } from "../state/workflow-store.js";
import { byId, initPageMotion, setButtonLoading, setLog } from "../ui/common.js";
import { renderLevelProgress } from "../ui/level-progress.js";
import { renderNav } from "../ui/nav.js";

// Mirrors gamification.DAILY_BONUS_XP on the backend. There is no endpoint
// for this single number, so it is just kept in sync by hand for now.
const DAILY_BONUS_XP = 15;

// Remembers the last language picked on this browser, so students don't
// have to re-pick it every day.
const LANGUAGE_STORAGE_KEY = "eduagent_daily_language";

// Filled from /api/daily/languages: [{ language, label, repo_name, repo_url }, ...]
let dailyLanguages = [];

function rememberedLanguage() {
  try {
    return window.localStorage.getItem(LANGUAGE_STORAGE_KEY) || "";
  } catch (_) {
    return "";
  }
}

function rememberLanguage(language) {
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch (_) {
    // Not being able to remember it is fine - it just defaults next time.
  }
}

function selectedLanguageInfo() {
  const language = byId("dailyLanguage").value;
  const match = dailyLanguages.find((item) => item.language === language);
  if (match) {
    return match;
  } else {
    return null;
  }
}

// Point the "Today's challenge comes from ..." link at the picked language's repo.
function updateSourceLink() {
  const info = selectedLanguageInfo();
  if (!info) {
    return;
  }
  const link = byId("dailySourceLink");
  link.href = info.repo_url;
  link.textContent = info.repo_name;
}

async function loadLanguages() {
  try {
    dailyLanguages = await getDailyLanguages();
  } catch (error) {
    // Keep the Python option that's already in the HTML.
    console.warn(`[daily] couldn't load languages: ${error.message || error}`);
    dailyLanguages = [];
    return;
  }
  if (!dailyLanguages.length) {
    return;
  }

  const select = byId("dailyLanguage");
  select.replaceChildren();
  dailyLanguages.forEach((item) => {
    const option = document.createElement("option");
    option.value = item.language;
    option.textContent = item.label;
    select.appendChild(option);
  });

  const saved = rememberedLanguage();
  if (saved && dailyLanguages.some((item) => item.language === saved)) {
    select.value = saved;
  }
  updateSourceLink();
}

function todayUtcString() {
  // Matches datetime.now(timezone.utc).date().isoformat() on the backend.
  const now = new Date();
  const year = now.getUTCFullYear();
  const month = String(now.getUTCMonth() + 1).padStart(2, "0");
  const day = String(now.getUTCDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addPill(container, text) {
  const pill = document.createElement("span");
  pill.className = "pill";
  pill.textContent = text;
  container.appendChild(pill);
}

function renderDailyStatus(progress) {
  const hasActivityToday = progress.last_activity_date === todayUtcString();

  if (hasActivityToday) {
    byId("dailyStatusCopy").textContent =
      "You've already submitted something today. Your streak and bonus are locked in.";
    byId("dailyCta").querySelector("span").textContent = "Do today's challenge again";
  } else if (progress.current_streak > 0) {
    byId("dailyStatusCopy").textContent =
      `You have a ${progress.current_streak}-day streak going. Submit today to keep it alive and earn a bonus.`;
    byId("dailyCta").querySelector("span").textContent = "Keep your streak going";
  } else {
    byId("dailyStatusCopy").textContent =
      "No activity yet today. Submit a challenge to start (or restart) your streak.";
    byId("dailyCta").querySelector("span").textContent = "Start today's challenge";
  }

  const pills = byId("dailyPills");
  pills.replaceChildren();
  addPill(pills, hasActivityToday ? "Today: done" : "Today: not yet");
  addPill(pills, `Daily bonus: +${DAILY_BONUS_XP} XP`);
  addPill(pills, `Current streak: ${progress.current_streak} day${progress.current_streak === 1 ? "" : "s"}`);
  addPill(pills, `Longest streak: ${progress.longest_streak}`);

  renderLevelProgress(byId("dailyLevelProgress"), progress);

  if (hasActivityToday) {
    byId("dailyStreakCopy").textContent =
      "Come back tomorrow (after midnight UTC) to extend your streak by another day.";
  } else if (progress.current_streak > 0) {
    byId("dailyStreakCopy").textContent =
      "If you don't submit anything today, your streak resets back to 1 the next time you submit.";
  } else {
    byId("dailyStreakCopy").textContent =
      "Every streak starts with a single submission. Today is as good a day as any.";
  }
}

async function loadDaily() {
  const studentId = getStudentId();
  try {
    const progress = await getStudentProgress(studentId);
    byId("dailyLoading").classList.add("hidden");
    renderDailyStatus(progress);
    byId("dailyContent").classList.remove("hidden");
  } catch (error) {
    byId("dailyLoading").classList.add("hidden");
    byId("dailyStatusCopy").textContent =
      "Couldn't load today's status. Building a challenge will still count toward your streak.";
    byId("dailyContent").classList.remove("hidden");
    console.warn(`[daily] ${error.message || error}`);
  }
}

// Runs when the student clicks the big button. Works just like the Create
// page's "Generate challenge" button, except the backend picks the repo and
// file instead of the student. On success it jumps straight to /solve.
async function handleStartDaily() {
  const button = byId("dailyCta");
  const language = byId("dailyLanguage").value;
  const info = selectedLanguageInfo();
  let source = "the course repo";
  if (info) {
    source = info.repo_name;
  }

  setButtonLoading(button, true, "Building today's challenge");
  setLog(byId("dailyLog"), `Picking today's example from ${source} and building your challenge…`);

  try {
    const challenge = await createDailyChallenge(getStudentId(), language);
    startWorkflow(challenge);
    setLog(byId("dailyLog"), "Challenge ready. Opening your workspace…", "success");
    window.location.replace(stepUrl("solve", challenge.session_id));
  } catch (error) {
    setLog(byId("dailyLog"), error.message || String(error), "error");
  } finally {
    setButtonLoading(button, false);
  }
}

function init() {
  initPageMotion();
  renderNav();
  byId("dailyCta").addEventListener("click", handleStartDaily);
  byId("dailyLanguage").addEventListener("change", () => {
    rememberLanguage(byId("dailyLanguage").value);
    updateSourceLink();
  });
  loadLanguages();
  loadDaily();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
