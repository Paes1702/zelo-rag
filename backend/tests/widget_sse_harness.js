// Test harness for the SSE parser inside app/static/widget.js.
//
// It loads the real widget.js (with a stubbed `window`/`document`, since the
// file is written for the browser) and exercises its exported `parseSseEvent`
// exactly the way createWidget's read loop does — so this tests the shipped
// parser, not a re-implementation of it.
//
// Modes:
//   node widget_sse_harness.js --selftest    -> run assertions, print OK
//   node widget_sse_harness.js --replay      -> read an SSE stream on stdin,
//                                               print {answer, conversationId}
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const vm = require("vm");

function loadWidget() {
  const source = fs.readFileSync(path.join(__dirname, "..", "app", "static", "widget.js"), "utf8");
  const sandbox = { window: {}, document: undefined, console };
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return sandbox.window.Zelo;
}

// Mirrors createWidget's read loop, using the widget's own buffer splitter and
// event parser. Feeds the stream in small chunks so event blocks are split
// across reads, the way a real network stream arrives.
function replay(streamText, Zelo, chunkSize = 7) {
  let answer = "";
  let conversationId = null;
  let buffer = "";
  for (let i = 0; i < streamText.length; i += chunkSize) {
    buffer += streamText.slice(i, i + chunkSize);
    const { blocks, rest } = Zelo.splitSseBuffer(buffer);
    buffer = rest;
    for (const block of blocks) {
      const parsed = Zelo.parseSseEvent(block);
      if (parsed === null) continue;
      if (parsed.event === "message") answer += parsed.data;
      if (parsed.event === "done") conversationId = parsed.data;
    }
  }
  return { answer, conversationId };
}

function assertEvent(actual, expected, label) {
  // vm-context objects have a different Object prototype, so deepStrictEqual
  // would reject them on identity alone — compare the fields instead.
  assert.strictEqual(actual.event, expected.event, label + " (event)");
  assert.strictEqual(actual.data, expected.data, label + " (data)");
}

function selftest(Zelo) {
  // A single leading space after "data:" is the SSE field separator and is the
  // only whitespace that may be stripped. LLM deltas routinely start with a
  // space; trimming the field destroys every inter-token space.
  assertEvent(Zelo.parseSseEvent("event: message\ndata:  o"), { event: "message", data: " o" }, "leading space");

  // Trailing whitespace is payload too, not decoration.
  assert.strictEqual(Zelo.parseSseEvent("event: message\ndata: roteador ").data, "roteador ");

  // sse-starlette splits a multi-line payload into one `data:` line per line.
  // Reading only the first drops everything after the first newline.
  assertEvent(
    Zelo.parseSseEvent("event: message\ndata: linha um\ndata: linha dois"),
    { event: "message", data: "linha um\nlinha dois" },
    "multi-line data"
  );

  // CRLF line endings, which is what sse-starlette actually puts on the wire.
  assertEvent(
    Zelo.parseSseEvent("event: message\r\ndata:  o"),
    { event: "message", data: " o" },
    "crlf"
  );

  // An event block with no explicit `event:` field defaults to "message".
  assert.strictEqual(Zelo.parseSseEvent("data: oi").event, "message");

  // Comment-only / empty blocks yield nothing.
  assert.strictEqual(Zelo.parseSseEvent(": ping"), null);
  assert.strictEqual(Zelo.parseSseEvent(""), null);

  // CRLF event boundaries must be recognised, or nothing is ever parsed at all.
  const crlfSplit = Zelo.splitSseBuffer("event: message\r\ndata: a\r\n\r\nevent: message\r\ndata: b");
  assert.strictEqual(crlfSplit.blocks.length, 1);
  assert.strictEqual(crlfSplit.rest, "event: message\r\ndata: b");

  // End to end: deltas whose leading spaces must survive reassembly.
  const stream =
    "event: message\r\ndata: Reinicie\r\n\r\n" +
    "event: message\r\ndata:  o\r\n\r\n" +
    "event: message\r\ndata:  roteador\r\n\r\n" +
    "event: done\r\ndata: 11111111-2222-3333-4444-555555555555\r\n\r\n";
  const result = replay(stream, Zelo);
  assert.strictEqual(result.answer, "Reinicie o roteador");
  assert.strictEqual(result.conversationId, "11111111-2222-3333-4444-555555555555");

  process.stdout.write("OK\n");
}

const Zelo = loadWidget();
const mode = process.argv[2];

if (mode === "--selftest") {
  selftest(Zelo);
} else if (mode === "--replay") {
  let input = "";
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => (input += chunk));
  process.stdin.on("end", () => {
    process.stdout.write(JSON.stringify(replay(input, Zelo)));
  });
} else {
  throw new Error("unknown mode: " + mode);
}
