const STORAGE_KEY = "eduagent_student_id";

function generateFallbackId() {
  // Only used if crypto.randomUUID() is not available (very old browsers).
  // Not cryptographically strong, but this id is just a random label, not a
  // secret, so that is fine here.
  let id = "";
  let i = 0;
  while (i < 32) {
    id += Math.floor(Math.random() * 16).toString(16);
    i = i + 1;
  }
  return id;
}

function createNewStudentId() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") {
    return window.crypto.randomUUID();
  } else {
    return generateFallbackId();
  }
}

export function getStudentId() {
  const existingId = window.localStorage.getItem(STORAGE_KEY);
  if (existingId) {
    return existingId;
  } else {
    const newId = createNewStudentId();
    window.localStorage.setItem(STORAGE_KEY, newId);
    return newId;
  }
}
