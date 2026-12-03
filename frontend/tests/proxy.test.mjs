import assert from "node:assert/strict";
import test from "node:test";
import { forwardToBackend } from "../lib/proxy.ts";

test("browsing allows cold start while generation retains its provider budget", async (t) => {
  process.env.MODEL_API_URL = "https://backend.example";
  const budgets = [];
  t.mock.method(AbortSignal, "timeout", (ms) => { budgets.push(ms); return new AbortController().signal; });
  t.mock.method(globalThis, "fetch", async () => Response.json({ results: [] }));
  await forwardToBackend(new Request("https://app.example/api/recommendations", { method: "POST", body: "{}" }), "/recommendations");
  await forwardToBackend(new Request("https://app.example/api/agent/feedback", { method: "POST", body: "{}" }), "/agent/feedback");
  await forwardToBackend(new Request("https://app.example/api/agent/chat", { method: "POST", body: "{}" }), "/agent/chat");
  assert.deepEqual(budgets, [45000, 10000, 250000]);
});

test("a backend timeout remains retryable with an actionable error", async (t) => {
  process.env.MODEL_API_URL = "https://backend.example";
  t.mock.method(globalThis, "fetch", async () => { throw new DOMException("Timed out", "TimeoutError"); });
  const response = await forwardToBackend(new Request("https://app.example/api/ready"), "/ready");
  assert.equal(response.status, 504);
  assert.match((await response.json()).error, /starting up; please retry/);
});
