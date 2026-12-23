// ABOUTME: Tests for the Estate Board's rulings — the exact writes each verb makes and how each failure is handled.
// ABOUTME: Runs under `node --test` with a fake connector; pytest drives it so one gate covers both languages.

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const cards = require(path.join(__dirname, "..", "..", "src", "oversteward", "board", "cards.js"));

const TARGET = { owner: "NathanKrupa", repo: "grantspider", number: 7 };

/* A connector whose reads are scripted and whose writes are recorded. */
function fakeMcp({ issue, comments = [], failures = {} }) {
  const calls = [];
  let state = { ...issue, labels: [...issue.labels] };
  return {
    calls,
    current: () => state,
    async callTool(server, tool, input) {
      calls.push({ server, tool, input });
      const failure = failures[tool];
      if (failure && (failure.times === undefined || failure.times-- > 0)) {
        throw Object.assign(new Error(failure.message || "boom"), { code: failure.code });
      }
      if (tool === "issue_read" && input.method === "get") return { payload: { ...state, labels: [...state.labels] } };
      if (tool === "issue_read" && input.method === "get_comments") return { payload: comments };
      if (tool === "add_issue_comment") {
        // Listed comments carry html_url; the created one is marshalled as {id, url}.
        comments.push({ id: 1, body: input.body, html_url: "https://github.com/x/y/issues/7#issuecomment-1" });
        return { payload: { id: 1, url: "https://github.com/x/y/issues/7#issuecomment-1" } };
      }
      if (tool === "issue_write") {
        if (input.labels) state = { ...state, labels: [...input.labels] };
        if (input.state) state = { ...state, state: input.state };
        return { payload: { ...state } };
      }
      throw new Error(`unexpected tool ${tool}`);
    },
  };
}

const deps = { uuid: () => "k-1" };

test("answer: comments in /answer's form and swaps needs-input for ready-for-agent", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: ["needs-input", "bug"] } });

  const done = await cards.rule(mcp, { ...TARGET, verb: "answer", note: "Use option B.", noteRequired: true }, deps);

  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read", "add_issue_comment", "issue_write", "issue_read"]);
  assert.ok(mcp.calls.every((c) => c.server === cards.SERVER));
  const comment = mcp.calls[1].input;
  assert.equal(comment.issue_number, 7);
  assert.ok(comment.body.startsWith("[answering @nathankrupa question]:\n\nUse option B."));
  assert.ok(comment.body.endsWith("<!-- estate-board answer k-1 -->"));
  assert.deepEqual(mcp.calls[2].input, {
    method: "update", owner: "NathanKrupa", repo: "grantspider", issue_number: 7, labels: ["bug", "ready-for-agent"],
  });
  assert.equal(done.commentUrl, "https://github.com/x/y/issues/7#issuecomment-1");
  assert.equal(done.key, "k-1");
});

test("answer: a blank note is refused before any call", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: ["needs-input"] } });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "  ", noteRequired: true }, deps), { code: "note_required" });
  assert.equal(mcp.calls.length, 0);
});

test("answer: an issue that no longer carries needs-input is already settled — no write", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: ["ready-for-agent"] } });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps), { code: "already_settled" });
  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read"]);
});

test("close: comments and closes as completed; an empty note is allowed", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: ["epic:x"] } });

  await cards.rule(mcp, { ...TARGET, verb: "close", note: "", noteRequired: false }, deps);

  assert.equal(mcp.calls[1].input.body, "[board ruling: closed — every child is closed]\n\n<!-- estate-board close k-1 -->");
  assert.deepEqual(mcp.calls[2].input, {
    method: "update", owner: "NathanKrupa", repo: "grantspider", issue_number: 7, state: "closed", state_reason: "completed",
  });
});

test("shelve: closes as not planned", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: [] } });

  await cards.rule(mcp, { ...TARGET, verb: "shelve", note: "Superseded by the new crawler.", noteRequired: true }, deps);

  assert.equal(mcp.calls[2].input.state_reason, "not_planned");
  assert.ok(mcp.calls[1].input.body.includes("Superseded by the new crawler."));
});

test("reopen: requires a closed issue and reopens it", async () => {
  const mcp = fakeMcp({ issue: { state: "closed", labels: [] } });

  await cards.rule(mcp, { ...TARGET, verb: "reopen", note: "", noteRequired: false }, deps);
  assert.deepEqual(mcp.calls[2].input, {
    method: "update", owner: "NathanKrupa", repo: "grantspider", issue_number: 7, state: "open",
  });

  const open = fakeMcp({ issue: { state: "open", labels: [] } });
  await assert.rejects(cards.rule(open, { ...TARGET, verb: "reopen", note: "", noteRequired: false }, deps), { code: "already_settled" });
});

test("close on an already-closed issue is settled, not re-closed", async () => {
  const mcp = fakeMcp({ issue: { state: "closed", labels: [] } });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "close", note: "", noteRequired: false }, deps), { code: "already_settled" });
  assert.equal(mcp.calls.length, 1);
});

test("a ruling GitHub does not show afterwards is unconfirmed, never reported done", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: ["needs-input"] } });
  // The label write ADDS instead of replacing: needs-input survives beside ready-for-agent.
  const write = mcp.callTool.bind(mcp);
  mcp.callTool = async (server, tool, input) => {
    if (tool === "issue_write") {
      mcp.calls.push({ server, tool, input });
      mcp.current().labels.push(...input.labels.filter((l) => !mcp.current().labels.includes(l)));
      return { payload: {} };
    }
    return write(server, tool, input);
  };

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps), (err) => {
    assert.equal(err.code, "unconfirmed");
    assert.equal(err.commentUrl, "https://github.com/x/y/issues/7#issuecomment-1");
    return true;
  });
});

test("an ambiguous comment failure is resolved by finding the marker, not by commenting again", async () => {
  const mcp = fakeMcp({
    issue: { state: "open", labels: ["needs-input"] },
    comments: [{ id: 9, body: "older\n\n<!-- estate-board answer k-1 -->", html_url: "https://github.com/x/y/issues/7#issuecomment-9" }],
    failures: { add_issue_comment: { code: "server_unavailable", times: 1 } },
  });

  const done = await cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps);

  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read", "add_issue_comment", "issue_read", "issue_write", "issue_read"]);
  assert.equal(mcp.calls[2].input.method, "get_comments");
  assert.equal(done.commentUrl, "https://github.com/x/y/issues/7#issuecomment-9");
});

test("an ambiguous comment failure with no marker on the issue is surfaced with its code and stops", async () => {
  const mcp = fakeMcp({
    issue: { state: "open", labels: ["needs-input"] },
    failures: { add_issue_comment: { code: "upstream_error" } },
  });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps), { code: "upstream_error" });
  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read", "add_issue_comment", "issue_read"]);
});

test("an issue the server marshals without a labels key is readable, not bad_payload", async () => {
  const mcp = fakeMcp({ issue: { state: "open", labels: [] } });
  const read = mcp.callTool.bind(mcp);
  mcp.callTool = async (server, tool, input) => {
    const result = await read(server, tool, input);
    if (tool === "issue_read" && input.method === "get") delete result.payload.labels;
    return result;
  };

  await cards.rule(mcp, { ...TARGET, verb: "shelve", note: "unbroken", noteRequired: true }, deps);

  assert.equal(mcp.calls[2].input.state_reason, "not_planned");
});

test("a definite failure of the state write after the comment posted does not invite a second comment", async () => {
  const mcp = fakeMcp({
    issue: { state: "open", labels: ["needs-input"] },
    failures: { issue_write: { code: "tool_error", message: "403 Resource not accessible by integration" } },
  });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps), (err) => {
    assert.equal(err.code, "state_write_failed");
    assert.equal(err.cause, "tool_error");
    assert.equal(err.commentUrl, "https://github.com/x/y/issues/7#issuecomment-1");
    return true;
  });
  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read", "add_issue_comment", "issue_write"]);
  assert.equal(cards.copyFor({ code: "state_write_failed", message: "m" }).again, false);
  assert.match(cards.copyFor({ code: "state_write_failed", message: "m" }).text, /posted/);
});

test("a definite failure (GitHub 403) passes through with its code and makes no further write", async () => {
  const mcp = fakeMcp({
    issue: { state: "open", labels: ["needs-input"] },
    failures: { add_issue_comment: { code: "tool_error", message: "403 Resource not accessible by integration" } },
  });

  await assert.rejects(cards.rule(mcp, { ...TARGET, verb: "answer", note: "x", noteRequired: true }, deps), { code: "tool_error" });
  assert.deepEqual(mcp.calls.map((c) => c.tool), ["issue_read", "add_issue_comment"]);
});

test("an ambiguous state write is settled by the confirming read", async () => {
  const mcp = fakeMcp({
    issue: { state: "open", labels: [] },
    failures: { issue_write: { code: "server_unavailable" } },
  });
  // The write "failed" but GitHub applied it: the confirming read sees closed.
  const read = mcp.callTool.bind(mcp);
  let reads = 0;
  mcp.callTool = async (server, tool, input) => {
    if (tool === "issue_read" && input.method === "get" && ++reads === 2) {
      mcp.calls.push({ server, tool, input });
      return { payload: { state: "closed", labels: [] } };
    }
    return read(server, tool, input);
  };

  const done = await cards.rule(mcp, { ...TARGET, verb: "close", note: "", noteRequired: false }, deps);
  assert.equal(done.key, "k-1");
});

test("copy: each failure the viewer can fix names the fix and whether to tap again", () => {
  const forbidden = cards.copyFor({ code: "tool_error", message: "403 Resource not accessible by integration" });
  assert.match(forbidden.text, /github\.com\/apps\/claude/);
  assert.equal(forbidden.again, true);

  assert.match(cards.copyFor({ code: "needs_reauth" }).text, /Settings → Connectors/);
  assert.equal(cards.copyFor({ code: "already_settled", message: "x" }).again, false);
  assert.equal(cards.copyFor({ code: "unconfirmed", message: "x" }).again, false);
  assert.equal(cards.copyFor({ code: "not_granted" }).again, false);
  assert.match(cards.copyFor({ code: "server_unavailable" }).text, /Tap again/);
  assert.match(cards.copyFor({ code: "something_new", message: "m" }).text, /something_new/);
});

// --- a ruling on an epic and its open children (OS#516) ---

const EPIC = { owner: "NathanKrupa", repo: "grantspider", number: 7, verb: "shelve", note: "Superseded.", noteRequired: true, children: [8, 9] };

/* A connector over several issues. `failures` throw before the write lands; `lost` throw after it. */
function fakeRepo({ states, failures = [], lost = [] }) {
  const issues = new Map(Object.entries(states).map(([n, state]) => [Number(n), { state, labels: [], comments: [] }]));
  const calls = [];
  const writes = [];
  const take = (list, tool, number) => {
    const at = list.findIndex((f) => f.tool === tool && f.number === number);
    return at < 0 ? null : list.splice(at, 1)[0];
  };
  const raise = (failure) => {
    if (failure) throw Object.assign(new Error(failure.message || "boom"), { code: failure.code });
  };
  return {
    calls,
    writes,
    issue: (n) => issues.get(n),
    async callTool(server, tool, input, options) {
      const number = input.issue_number;
      const issue = issues.get(number);
      calls.push({ tool, number, input, options });
      if (tool === "issue_read") {
        raise(take(failures, tool, number));
        const { comments, ...rest } = issue;
        return { payload: input.method === "get" ? { ...rest } : [...comments] };
      }
      raise(take(failures, tool, number));
      writes.push(`${tool === "issue_write" ? "close" : "comment"} ${number}`);
      const url = `https://github.com/x/y/issues/${number}#issuecomment-1`;
      if (tool === "add_issue_comment") issue.comments.push({ id: 1, body: input.body, html_url: url });
      else if (!take(lost, "ignored", number)) Object.assign(issue, { state: input.state, reason: input.state_reason });
      raise(take(lost, tool, number));
      return { payload: { id: 1, url } };
    },
  };
}

function counted() {
  let n = 0;
  return { uuid: () => `k-${(n += 1)}` };
}

test("shelve closes each open child, then the epic, under one marker", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "open", 9: "open" } });

  const done = await cards.rule(repo, EPIC, counted());

  assert.deepEqual(repo.writes, ["comment 8", "close 8", "comment 9", "close 9", "comment 7", "close 7"]);
  for (const n of [7, 8, 9]) {
    assert.equal(repo.issue(n).reason, "not_planned");
    assert.deepEqual(repo.issue(n).comments.map((c) => c.body), [
      "[board ruling: shelved]\n\nSuperseded.\n\n<!-- estate-board shelve k-1 -->",
    ]);
  }
  assert.equal(done.commentUrl, "https://github.com/x/y/issues/7#issuecomment-1");
});

test("a child closed since the board was built is left alone", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "closed", 9: "open" } });

  await cards.rule(repo, EPIC, counted());

  assert.deepEqual(repo.writes, ["comment 9", "close 9", "comment 7", "close 7"]);
});

test("a ruling that stops midway leaves the epic open, and resumes without commenting twice", async () => {
  const repo = fakeRepo({
    states: { 7: "open", 8: "open", 9: "open" },
    failures: [{ tool: "issue_write", number: 9, code: "tool_error", message: "502" }],
  });
  const deps = counted();

  const err = await cards.rule(repo, EPIC, deps).then(() => assert.fail("it stopped"), (e) => e);

  assert.equal(repo.issue(7).state, "open");
  assert.deepEqual(err.stopped, { number: 9, done: 1, total: 3 });
  const copy = cards.copyFor(err);
  assert.equal(copy.again, true);
  assert.match(copy.text, /Stopped at #9, with 1 of 3 issues settled\. GitHub reported: 502 Tap again/);

  await cards.rule(repo, { ...EPIC, key: err.key }, deps);

  for (const n of [7, 8, 9]) {
    assert.equal(repo.issue(n).state, "closed");
    assert.equal(repo.issue(n).comments.length, 1);
    assert.match(repo.issue(n).comments[0].body, /shelve k-1 -->$/);
  }
});

test("a comment that landed though the connector did not answer is found, not repeated", async () => {
  const repo = fakeRepo({
    states: { 7: "open", 8: "open", 9: "open" },
    lost: [{ tool: "add_issue_comment", number: 9, code: "server_unavailable" }],
  });

  await cards.rule(repo, EPIC, counted());

  assert.equal(repo.issue(9).comments.length, 1);
  assert.equal(repo.issue(7).state, "closed");
});

test("a child GitHub does not show closed stops the ruling before the epic", async () => {
  const repo = fakeRepo({
    states: { 7: "open", 8: "open", 9: "open" },
    lost: [{ tool: "ignored", number: 9 }],
  });

  await assert.rejects(cards.rule(repo, EPIC, counted()), (err) => {
    assert.equal(err.code, "unconfirmed");
    assert.equal(err.stopped.number, 9);
    return true;
  });
  assert.equal(repo.issue(7).state, "open");
  assert.equal(repo.issue(7).comments.length, 0);
});

test("a resumed ruling whose epic did close is done, not already settled", async () => {
  const repo = fakeRepo({
    states: { 7: "open", 8: "open", 9: "open" },
    lost: [{ tool: "issue_write", number: 7, code: "tool_error" }],
  });
  const deps = counted();
  const err = await cards.rule(repo, EPIC, deps).then(() => assert.fail("it stopped"), (e) => e);

  await cards.rule(repo, { ...EPIC, key: err.key }, deps);

  assert.equal(repo.issue(7).comments.length, 1);
});

test("close-children closes the open children of a closed epic and never writes to the epic", async () => {
  const repo = fakeRepo({ states: { 7: "closed", 8: "open", 9: "open" } });

  await cards.rule(repo, { ...EPIC, verb: "close-children", note: "", noteRequired: false }, counted());

  assert.deepEqual(repo.writes, ["comment 8", "close 8", "comment 9", "close 9"]);
  assert.equal(repo.issue(8).reason, "not_planned");
  assert.equal(repo.issue(8).comments[0].body, "[board ruling: closed with the epic]\n\n<!-- estate-board close-children k-1 -->");
});

test("close-children with no child named writes nothing, the epic included", async () => {
  const repo = fakeRepo({ states: { 7: "closed" } });

  await cards.rule(repo, { ...EPIC, verb: "close-children", note: "", noteRequired: false, children: [] }, counted());

  assert.deepEqual(repo.writes, []);
});

test("close-children on an epic that was reopened writes nothing", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "open", 9: "open" } });

  await assert.rejects(
    cards.rule(repo, { ...EPIC, verb: "close-children", note: "", noteRequired: false }, counted()),
    { code: "already_settled" },
  );
  assert.deepEqual(repo.writes, []);
});

test("a resumed close-children on an epic reopened between the taps writes nothing", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "open", 9: "open" } });

  await assert.rejects(
    cards.rule(repo, { ...EPIC, verb: "close-children", note: "", noteRequired: false, key: "k-1" }, counted()),
    { code: "already_settled" },
  );
  assert.deepEqual(repo.writes, []);
});

test("close-children leaves an epic reopened while it runs open", async () => {
  const repo = fakeRepo({ states: { 7: "closed", 8: "open", 9: "open" } });
  const call = repo.callTool.bind(repo);
  repo.callTool = async (server, tool, input, options) => {
    if (tool === "issue_write") repo.issue(7).state = "open";
    return call(server, tool, input, options);
  };

  await cards.rule(repo, { ...EPIC, verb: "close-children", note: "", noteRequired: false }, counted());

  assert.equal(repo.issue(7).state, "open");
  assert.deepEqual(repo.issue(7).comments, []);
});

test("every read of a ruling is a fresh one", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "open" } });

  await cards.rule(repo, { ...EPIC, children: [8] }, counted());

  const reads = repo.calls.filter((c) => c.tool === "issue_read").map((c) => [c.number, c.options]);
  const before = { cache: false };
  const after = { cache: { refresh: true } };
  assert.deepEqual(reads, [[7, before], [8, before], [8, after], [7, before], [7, after]]);
});

test("a stopped ruling is offered again only where a second tap can help", () => {
  const stopped = { number: 9, done: 1, total: 3 };
  const copy = (code, extra) => cards.copyFor({ code, message: "raw", stopped, ...extra });

  for (const code of ["blocked_by_policy", "approval_required", "not_granted", "capability_disabled", "capability_removed"]) {
    const alone = cards.copyFor({ code, message: "raw" }).text;
    for (const seen of [copy(code), copy("state_write_failed", { cause: code })]) {
      assert.equal(seen.again, false, code);
      assert.equal(seen.text, `Stopped at #9, with 1 of 3 issues settled. ${alone}`);
    }
  }
  assert.equal(copy("unconfirmed").again, true);
  assert.match(copy("unconfirmed").text, /settled\. raw Tap again to carry on/);
  assert.equal(copy("state_write_failed").again, true);
  assert.match(copy("state_write_failed").text, /GitHub reported: raw Tap again to carry on/);
});

test("a rejection that is not an Error keeps its code and message", async () => {
  const repo = fakeRepo({ states: { 7: "open", 8: "open" } });
  const call = repo.callTool.bind(repo);
  repo.callTool = async (server, tool, input, options) => {
    if (tool === "add_issue_comment") throw { code: "needs_reauth", message: "lapsed" };
    return call(server, tool, input, options);
  };

  await assert.rejects(cards.rule(repo, EPIC, counted()), (err) => {
    assert.ok(err instanceof Error);
    assert.deepEqual([err.code, err.message, err.stopped.number, err.key], ["needs_reauth", "lapsed", 8, "k-1"]);
    return true;
  });
});

test("the card sends its children, and a second tap sends the key of the ruling it resumes", async () => {
  const repo = fakeRepo({
    states: { 7: "open", 8: "open", 9: "open" },
    failures: [{ tool: "issue_write", number: 9, code: "tool_error" }],
  });
  const button = { dataset: { verb: "shelve", noteRequired: "1", children: "8,9" } };
  const status = { textContent: "", appendChild() {} };
  const parts = { button, ".status": status, textarea: { value: "Superseded." } };
  let submit;
  const form = {
    dataset: {},
    elements: [button],
    classList: { add() {}, remove() {} },
    closest: () => ({ dataset: { owner: "NathanKrupa", repo: "grantspider", number: "7" } }),
    querySelector: (selector) => parts[selector],
    addEventListener: (_name, handler) => { submit = handler; },
  };
  const restore = globalThis.document;
  globalThis.document = { createElement: () => ({}) };
  try {
    cards.wire({ querySelectorAll: () => [form] }, async () => repo);
    await submit({ preventDefault() {} });
    assert.match(status.textContent, /Stopped at #9/);
    assert.equal(button.disabled, false);
    await submit({ preventDefault() {} });
  } finally {
    globalThis.document = restore;
  }
  assert.match(status.textContent, /Done/);
  assert.deepEqual([7, 8, 9].map((n) => repo.issue(n).comments.length), [1, 1, 1]);
});
