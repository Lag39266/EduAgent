import { getReview } from "../api/challenges.js";
import { getWorkflowState, saveEvaluation, sessionIdFromLocation, stepUrl } from "../state/workflow-store.js";
import { byId, initPageMotion } from "../ui/common.js";
import { renderNav } from "../ui/nav.js";
import { renderReport } from "../ui/report.js";

function showUnavailable(message, sessionId) {
  console.warn(`[review] ${message}`);
  window.location.replace(stepUrl(sessionId ? "solve" : "create", sessionId));
}

function showReview(evaluation, taskType, progress, newBadges) {
  byId("reviewLoading").classList.add("hidden");
  byId("reviewContent").classList.remove("hidden");
  renderReport(byId("report"), evaluation, taskType, progress, newBadges);
}

async function loadReview() {
  const stored = getWorkflowState();
  const sessionId = sessionIdFromLocation() || stored.sessionId;
  if (!sessionId) {
    showUnavailable("Complete a challenge before opening Review.", "");
    return;
  }

  byId("reviewSession").textContent = `session: ${sessionId}`;
  try {
    if (stored.sessionId === sessionId && stored.evaluation) {
      showReview(
        stored.evaluation,
        stored.challenge?.task_type,
        stored.progress,
        stored.newBadges,
      );
    } else {
      const response = await getReview(sessionId);
      saveEvaluation(sessionId, response.evaluation, response.progress, response.new_badges);
      showReview(response.evaluation, response.task_type, response.progress, response.new_badges);
    }
  } catch (error) {
    showUnavailable(error.message || String(error), sessionId);
  }
}

function init() {
  initPageMotion();
  renderNav();
  loadReview();
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
