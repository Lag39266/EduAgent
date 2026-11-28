async function parseResponse(response) {
  const raw = await response.text();
  if (!raw) return {};

  try {
    return JSON.parse(raw);
  } catch (_) {
    return { detail: raw };
  }
}

async function request(url, options) {
  const response = await fetch(url, options);
  const data = await parseResponse(response);
  if (!response.ok) {
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return data;
}

export function createChallenge(payload) {
  return request("/api/challenges/create", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
}

// Daily Challenge: the backend decides the repo and file for each language
// (see backend/app/services/daily.py), so we only send who the student is
// and which language they picked.
export function createDailyChallenge(studentId, language) {
  return request("/api/daily/create", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ student_id: studentId, language })
  });
}

// The languages offered on the Daily page, each with its repo's name and link.
export function getDailyLanguages() {
  return request("/api/daily/languages");
}

export function getChallenge(sessionId) {
  return request(`/api/challenges/${encodeURIComponent(sessionId)}`);
}

export function submitChallenge(sessionId, payload) {
  return request(`/api/challenges/${encodeURIComponent(sessionId)}/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
}

export function getReview(sessionId) {
  return request(`/api/challenges/${encodeURIComponent(sessionId)}/review`);
}

export function getStudentProgress(studentId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/progress`);
}

export function getStudentHistory(studentId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/history`);
}

export function setDisplayName(studentId, displayName) {
  return request(`/api/students/${encodeURIComponent(studentId)}/display-name`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ display_name: displayName })
  });
}

export function getLeaderboard(limit = 20) {
  return request(`/api/leaderboard?limit=${encodeURIComponent(limit)}`);
}
