// ABOUTME: The Estate Board's decision cards — each tap is one ruling written to GitHub through the viewer's connector.
// ABOUTME: The ruling (rule) is pure and testable under node; the DOM wiring (wire) is the only part that touches a page.

/*
 * A ruling is one comment carrying the decision plus one state change, made
 * with the viewer's own GitHub connector. A ruling on an epic makes the same
 * pair on each open child first and on the epic last, so one that stops midway
 * leaves an open epic with fewer children, never a closed one over open ones. The page holds no state of its own:
 * it reads the issue before writing (labels may have moved since the board
 * was built), writes, then reads again and reports only what GitHub shows.
 *
 * Every comment carries an idempotency marker. A write that fails ambiguously
 * (the connector did not answer) is resolved by looking for that marker on the
 * issue rather than by writing again. One ruling has one marker on every issue it
 * touches; tapping again after it stopped midway sends the same one.
 */

const SERVER = "GitHub";
const TOOLS = { read: "issue_read", comment: "add_issue_comment", write: "issue_write" };
const NEEDS_INPUT = "needs-input";
const READY_FOR_AGENT = "ready-for-agent";

/* Errors on which the tool may still have run — the connector's own ruling. */
const AMBIGUOUS = new Set(["server_unavailable", "upstream_error", "cancelled", "rate_limited"]);

const VERBS = {
  // The exact form /answer posts, so a re-dispatched agent reads both alike.
  answer: {
    heading: "[answering @nathankrupa question]:",
    requires: "open",
    requiresLabel: NEEDS_INPUT,
    change: (issue) => ({
      labels: [...issue.labels.filter((l) => l !== NEEDS_INPUT), READY_FOR_AGENT],
    }),
    settled: (issue) =>
      issue.state === "open" &&
      !issue.labels.includes(NEEDS_INPUT) &&
      issue.labels.includes(READY_FOR_AGENT),
  },
  close: {
    heading: "[board ruling: closed — every child is closed]",
    requires: "open",
    change: () => ({ state: "closed", state_reason: "completed" }),
    settled: (issue) => issue.state === "closed",
  },
  shelve: {
    heading: "[board ruling: shelved]",
    requires: "open",
    change: () => ({ state: "closed", state_reason: "not_planned" }),
    settled: (issue) => issue.state === "closed",
  },
  "close-children": {
    heading: "[board ruling: closed with the epic]",
    requires: "closed",
    // The epic is closed already: only its children are written to.
    childrenOnly: true,
    change: () => ({ state: "closed", state_reason: "not_planned" }),
    settled: (issue) => issue.state === "closed",
  },
  reopen: {
    heading: "[board ruling: reopened]",
    requires: "closed",
    change: () => ({ state: "open" }),
    settled: (issue) => issue.state === "open",
  },
};

function fail(code, message, extra) {
  return Object.assign(new Error(message), { code }, extra || {});
}

/* Built by concatenation: an HTML comment opener written literally inside an
 * inline script changes how the HTML parser reads the rest of the script. */
function marker(verb, key) {
  return "<" + "!-- estate-board " + verb + " " + key + " --" + ">";
}

async function readIssue(mcp, target, options) {
  const result = await mcp.callTool(
    SERVER,
    TOOLS.read,
    { method: "get", owner: target.owner, repo: target.repo, issue_number: target.number },
    options,
  );
  const issue = result.payload;
  if (!issue || typeof issue.state !== "string") {
    throw fail("bad_payload", "GitHub answered in a shape this page does not understand.");
  }
  // The server omits `labels` on an issue that has none.
  return { ...issue, labels: Array.isArray(issue.labels) ? issue.labels : [] };
}

/* A created comment arrives as {id, url}; a listed one as {id, body, html_url}. */
function commentUrl(comment) {
  if (!comment) return null;
  return comment.url || comment.html_url || null;
}

async function findComment(mcp, target, text) {
  for (let page = 1; page <= 10; page += 1) {
    const result = await mcp.callTool(
      SERVER,
      TOOLS.read,
      {
        method: "get_comments",
        owner: target.owner,
        repo: target.repo,
        issue_number: target.number,
        perPage: 100,
        page,
      },
      { cache: false },
    );
    const comments = Array.isArray(result.payload) ? result.payload : [];
    const hit = comments.find((c) => typeof c.body === "string" && c.body.includes(text));
    if (hit) return hit;
    if (comments.length < 100) return null;
  }
  return null;
}

/* One issue's share of a ruling: the comment, the change, and the read that confirms it. */
async function writeOne(mcp, target, before, ruling) {
  const { spec, body, mark, resuming } = ruling;
  const args = { owner: target.owner, repo: target.repo, issue_number: target.number };
  let comment = resuming ? await findComment(mcp, target, mark) : null;
  if (!comment) {
    try {
      comment = (await mcp.callTool(SERVER, TOOLS.comment, { ...args, body })).payload;
    } catch (err) {
      if (!AMBIGUOUS.has(err && err.code)) throw err;
      comment = await findComment(mcp, target, mark);
      if (!comment) throw err;
    }
  }

  try {
    await mcp.callTool(SERVER, TOOLS.write, { method: "update", ...args, ...spec.change(before) });
  } catch (err) {
    if (!AMBIGUOUS.has(err && err.code)) {
      // The ruling is on the issue; a second tap would post it twice.
      throw fail("state_write_failed", (err && err.message) || String(err), {
        cause: err && err.code,
        commentUrl: commentUrl(comment),
      });
    }
  }

  const after = await readIssue(mcp, target, { cache: { refresh: true } });
  if (!spec.settled(after)) {
    throw fail("unconfirmed", "The ruling was sent but GitHub does not show it yet.", {
      commentUrl: commentUrl(comment),
    });
  }
  return comment;
}

/* Rule on each issue in turn. The error that stops it says where, and carries the key to go on with. */
async function writeEach(mcp, targets, ruling, key) {
  let comment = null;
  for (const [done, target] of targets.entries()) {
    try {
      const before = await readIssue(mcp, target, { cache: false });
      // Closed since the board was built, or by this ruling before it stopped.
      if (ruling.spec.settled(before)) continue;
      comment = await writeOne(mcp, target, before, ruling);
    } catch (err) {
      const stopped = { number: target.number, done, total: targets.length };
      const failure = err instanceof Error ? err : fail(err && err.code, (err && err.message) || String(err));
      throw Object.assign(failure, { key, stopped });
    }
  }
  return comment;
}

/**
 * Make one ruling. Resolves `{key, commentUrl}` once GitHub shows the change;
 * rejects with an error carrying `code` — the connector's codes pass through,
 * plus `note_required`, `already_settled`, `bad_payload` and `unconfirmed`.
 *
 * `request.children` are the epic's open children, ruled on before the epic.
 * A ruling with children that stops midway rejects with `key` and `stopped`;
 * the same request with that `key` carries on and comments on nothing twice.
 */
async function rule(mcp, request, deps) {
  const { owner, repo, number, verb, noteRequired } = request;
  const children = request.children || [];
  const resuming = Boolean(request.key);
  const note = (request.note || "").trim();
  const spec = VERBS[verb];
  if (!spec) throw fail("bad_verb", `No such ruling: ${verb}`);
  if (noteRequired && !note) throw fail("note_required", "This ruling needs its reason on the record.");
  const target = { owner, repo, number };
  const uuid = (deps && deps.uuid) || (() => crypto.randomUUID());

  const before = await readIssue(mcp, target, { cache: false });
  if (before.state !== spec.requires && !(resuming && spec.settled(before))) {
    throw fail("already_settled", `The issue is already ${before.state} on GitHub.`);
  }
  if (spec.requiresLabel && !before.labels.includes(spec.requiresLabel)) {
    throw fail("already_settled", `The issue no longer carries ${spec.requiresLabel} — it was answered elsewhere.`);
  }

  const key = request.key || uuid();
  const mark = marker(verb, key);
  const body = [spec.heading, note, mark].filter(Boolean).join("\n\n");
  const ruling = { spec, body, mark, resuming };
  if (!children.length && !spec.childrenOnly) {
    return { key, commentUrl: commentUrl(await writeOne(mcp, target, before, ruling)) };
  }
  const targets = children.map((child) => ({ owner, repo, number: child }));
  if (!spec.childrenOnly) targets.push(target);
  return { key, commentUrl: commentUrl(await writeEach(mcp, targets, ruling, key)) };
}

/* What to tell the viewer for each failure — and whether the card may be tapped again. */
function copyFor(err) {
  if (!(err && err.stopped)) return copyForCode(err);
  const { number, done, total } = err.stopped;
  const { text, again } = copyForStop(err);
  const next = again ? " Tap again to carry on; nothing is posted twice." : "";
  return { text: `Stopped at #${number}, with ${done} of ${total} issues settled. ${text}${next}`, again };
}

/* Why a ruling over several issues stopped. A second tap looks for each comment
 * before posting it, so the two failures that follow a posted comment may be tapped
 * again here, unless what refused the change would refuse it every time. */
function copyForStop(err) {
  if (err.code === "unconfirmed") return { text: err.message, again: true };
  if (err.code === "state_write_failed") {
    return copyForCode({ code: err.cause || "tool_error", message: err.message });
  }
  return copyForCode(err);
}

function copyForCode(err) {
  const code = (err && err.code) || "upstream_error";
  const message = (err && err.message) || "";
  switch (code) {
    case "note_required":
      return { text: message, again: true };
    case "already_settled":
      return { text: `${message} Rebuild the board to see the current queue.`, again: false };
    case "unconfirmed":
      return { text: `${message} Open the issue on GitHub before tapping again.`, again: false };
    case "state_write_failed":
      return { text: `The ruling is posted, but GitHub refused the change that follows it: ${message} Finish it on GitHub.`, again: false };
    case "needs_reauth":
      return { text: "GitHub's credentials have lapsed. Reconnect GitHub in claude.ai → Settings → Connectors, then tap again.", again: true };
    case "server_not_connected":
    case "selection_required":
      return { text: "No GitHub connector answers for this view. Add or choose GitHub in claude.ai → Settings → Connectors.", again: true };
    case "not_in_manifest":
      return { text: "This page was not allowed to use GitHub in this view. Allow it when claude.ai asks, then tap again.", again: true };
    case "blocked_by_policy":
    case "approval_required":
      return { text: "Organisation policy blocks this write from a page.", again: false };
    case "tool_error":
      if (/not accessible by integration/i.test(message)) {
        return {
          text: "GitHub refused the write: the connector can read but not write. Install the Claude GitHub App (github.com/apps/claude) on the account with these repositories, then tap again.",
          again: true,
        };
      }
      return { text: `GitHub reported: ${message}`, again: true };
    case "server_unavailable":
    case "upstream_error":
    case "rate_limited":
    case "cancelled":
      return { text: "GitHub did not answer, and nothing of this ruling was found on the issue. Tap again in a moment.", again: true };
    case "not_granted":
    case "capability_disabled":
    case "capability_removed":
      return { text: "This view cannot reach connectors. Open the board in claude.ai.", again: false };
    case "bad_payload":
      return { text: message, again: false };
    default:
      return { text: `Could not write to GitHub (${code}). ${message}`.trim(), again: true };
  }
}

/* Bind every card on the page. `use` is `window.claude.use`, resolved lazily at tap time. */
function wire(root, use) {
  for (const form of root.querySelectorAll("form.card")) {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const li = form.closest("li");
      const button = form.querySelector("button");
      const status = form.querySelector(".status");
      const request = {
        owner: li.dataset.owner,
        repo: li.dataset.repo,
        number: Number(li.dataset.number),
        verb: button.dataset.verb,
        noteRequired: button.dataset.noteRequired === "1",
        note: form.querySelector("textarea").value,
        children: (button.dataset.children || "").split(",").filter(Boolean).map(Number),
        key: form.dataset.key,
      };
      form.classList.add("pending");
      for (const el of form.elements) el.disabled = true;
      status.textContent = "Pending — writing to GitHub…";
      const mcp = await use("mcp");
      if (!mcp) {
        status.textContent = copyFor({ code: "not_granted" }).text;
        form.classList.remove("pending");
        for (const el of form.elements) el.disabled = false;
        return;
      }
      try {
        const done = await rule(mcp, request);
        form.classList.remove("pending");
        form.classList.add("done");
        li.dataset.state = "done";
        status.textContent = "Done — on GitHub. ";
        if (done.commentUrl) {
          const a = document.createElement("a");
          a.href = done.commentUrl;
          a.textContent = "View the ruling";
          status.appendChild(a);
        }
      } catch (err) {
        const copy = copyFor(err);
        if (err && err.stopped) form.dataset.key = err.key;
        form.classList.remove("pending");
        form.classList.add("failed");
        status.textContent = copy.text + " ";
        if (err && err.commentUrl) {
          const a = document.createElement("a");
          a.href = err.commentUrl;
          a.textContent = "View the comment";
          status.appendChild(a);
        }
        if (copy.again) for (const el of form.elements) el.disabled = false;
      }
    });
  }
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { rule, copyFor, wire, VERBS, SERVER, TOOLS, AMBIGUOUS, marker, commentUrl };
} else if (typeof document !== "undefined") {
  wire(document, (name) => (window.claude && window.claude.use ? window.claude.use(name) : Promise.resolve(null)));
}
