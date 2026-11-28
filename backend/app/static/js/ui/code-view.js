// The read-only code panel on the Solve page.
//
// The backend sends the challenge file with marker comments in it, like:
//     # EXPLAIN_TARGET_START:focus_1   ...   # EXPLAIN_TARGET_END:focus_1
//     # BLANK_START:blank_1 / # BLANK:blank_1 / # BLANK_END:blank_1
// Those markers are needed behind the scenes (grading and submitting use
// them), but students shouldn't have to read them. So instead of dumping the
// raw text into a textarea, this draws the code line by line and:
//   - hides every marker line
//   - highlights the "explain this part" lines, with a label above them
//   - turns the BLANK into a visible "Missing code" gap
//   - adds line numbers
//   - scrolls the highlighted part into view
//
// To change how it LOOKS, edit the "Solve page code viewer" section at the
// bottom of styles.css. This file only decides WHAT goes on each row.

// Matches a whole marker line, e.g. "    # BLANK:blank_1" or "// EXPLAIN_TARGET_END:focus_1".
// The order matters: BLANK_START / BLANK_END must be checked before plain BLANK.
const MARKER_LINE =
  /^(\s*)(?:#|\/\/)\s*(EXPLAIN_TARGET_START|EXPLAIN_TARGET_END|BLANK_START|BLANK_END|BLANK):/;

function splitIntoLines(text) {
  const normalized = String(text || "").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  // A file's final newline isn't a real line, so don't draw an empty row for it.
  const body = normalized.endsWith("\n") ? normalized.slice(0, -1) : normalized;
  if (!body) {
    return [];
  }
  return body.split("\n");
}

function makeRow(className, numberText) {
  const row = document.createElement("div");
  row.className = `code-row ${className}`.trim();
  const number = document.createElement("span");
  number.className = "code-ln";
  number.textContent = numberText;
  row.appendChild(number);
  return row;
}

function makeIcon(name) {
  const icon = document.createElement("i");
  icon.className = `ph ph-${name}`;
  icon.setAttribute("aria-hidden", "true");
  return icon;
}

/**
 * Draw `text` into `container` as a readable code view.
 *
 * options.missingLineCount: how many lines were removed for the BLANK, if
 * known. Used for the gap's label and to keep later line numbers matching
 * the original file.
 *
 * options.hint: a short sentence saying what the missing code should do.
 * Shown under the gap's label. Leave empty to show no hint.
 *
 * Returns how many lines of code the file really has (markers excluded,
 * removed lines included), for the "N lines" caption.
 */
export function renderCodeView(container, text, options = {}) {
  const missingLineCount = Number.isInteger(options.missingLineCount) ? options.missingLineCount : 0;
  const hint = typeof options.hint === "string" ? options.hint.trim() : "";

  container.replaceChildren();

  let lineNumber = 0;
  let insideExplainPart = false;
  let explainLabelShown = false;

  splitIntoLines(text).forEach((line) => {
    const marker = line.match(MARKER_LINE);

    if (marker) {
      const indent = marker[1];
      const markerName = marker[2];

      if (markerName === "EXPLAIN_TARGET_START") {
        insideExplainPart = true;
        if (!explainLabelShown) {
          const labelRow = makeRow("is-label", "");
          const tag = document.createElement("span");
          tag.className = "code-tag";
          tag.style.paddingLeft = `${indent.length}ch`;
          tag.append(makeIcon("arrow-down"), document.createTextNode(" Explain this part"));
          labelRow.appendChild(tag);
          container.appendChild(labelRow);
          explainLabelShown = true;
        }
      } else if (markerName === "EXPLAIN_TARGET_END") {
        insideExplainPart = false;
      } else if (markerName === "BLANK") {
        // The single visible "gap" row that stands in for the removed lines.
        const gapRow = makeRow("is-gap", "…");
        const gap = document.createElement("span");
        gap.className = "code-gap";
        gap.style.paddingLeft = `${indent.length}ch`;
        let label = " Missing code: write it in the answer box";
        if (missingLineCount === 1) {
          label = " Missing code (1 line): write it in the answer box";
        } else if (missingLineCount > 1) {
          label = ` Missing code (${missingLineCount} lines): write it in the answer box`;
        }
        const title = document.createElement("span");
        title.className = "code-gap-title";
        title.append(makeIcon("pencil-simple"), document.createTextNode(label));
        gap.appendChild(title);
        // Second line: what the missing code should do (from the AI, or a
        // backup hint made by challenge_graph.py - never the answer itself).
        if (hint) {
          const hintLine = document.createElement("span");
          hintLine.className = "code-gap-hint";
          hintLine.append(makeIcon("lightbulb"), document.createTextNode(` Hint: ${hint}`));
          gap.appendChild(hintLine);
        }
        gapRow.appendChild(gap);
        container.appendChild(gapRow);
        // Skip ahead so the lines after the gap keep their original numbers.
        lineNumber = lineNumber + missingLineCount;
      }
      // BLANK_START and BLANK_END just get hidden - nothing to draw.
      return;
    }

    lineNumber = lineNumber + 1;
    let rowClass = "";
    if (insideExplainPart) {
      rowClass = "is-target";
    }
    const row = makeRow(rowClass, String(lineNumber));
    const code = document.createElement("code");
    code.className = "code-text";
    code.textContent = line;
    row.appendChild(code);
    container.appendChild(row);
  });

  // Bring the part the student needs to look at into view.
  const focusRow = container.querySelector(".is-label, .is-target, .is-gap");
  if (focusRow) {
    window.requestAnimationFrame(() => {
      container.scrollTop = Math.max(0, focusRow.offsetTop - container.clientHeight / 4);
    });
  } else {
    container.scrollTop = 0;
  }

  return lineNumber;
}

/** Line count the student would recognise: no markers, removed lines included. */
export function visibleLineCount(text, missingLineCount = 0) {
  let count = 0;
  splitIntoLines(text).forEach((line) => {
    const marker = line.match(MARKER_LINE);
    if (!marker) {
      count = count + 1;
    } else if (marker[2] === "BLANK") {
      count = count + missingLineCount;
    }
  });
  return count;
}

function blankFor(challenge, path) {
  const blanks = Array.isArray(challenge?.blanks) ? challenge.blanks : [];
  return blanks.find((item) => item && item.file_path === path) || null;
}

// Challenges built before hints existed stored one of these fixed sentences
// as their "hint". They don't help, so they're not shown.
const OLD_PLACEHOLDER_HINTS = [
  "Replace the BLANK lines with the missing code.",
  "Complete the BLANK-marked region and remove placeholder markers.",
];

/** The hint for this file's BLANK, or "" if there isn't a useful one. */
export function hintFor(challenge, path) {
  const blank = blankFor(challenge, path);
  if (!blank || typeof blank.hint !== "string") {
    return "";
  }
  const hint = blank.hint.trim();
  if (OLD_PLACEHOLDER_HINTS.includes(hint)) {
    return "";
  }
  return hint;
}

/** How many lines were removed for this file's BLANK, from the challenge data. */
export function missingLineCountFor(challenge, path) {
  const blank = blankFor(challenge, path);
  if (!blank) {
    return 0;
  }
  const start = Number(blank.start_line);
  const end = Number(blank.end_line);
  if (Number.isInteger(start) && Number.isInteger(end) && end >= start) {
    return end - start + 1;
  }
  return 0;
}
