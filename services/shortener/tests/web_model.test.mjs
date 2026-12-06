import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError, Cabinet, createApi } from "../src/shortener/web/model.js";

const link = { code: "demo", target_url: "https://example.com" };

test("uses the documented API routes, cookie transport, and payloads", async () => {
  const calls = [];
  const api = createApi(async (path, options) => {
    calls.push([path, options]);
    return options.method === "DELETE" ? new Response(null, { status: 204 }) : Response.json({});
  });

  await api.register({ login: "owner", password: "pass" });
  await api.login({ login: "owner", password: "pass" });
  await api.listLinks();
  await api.createLink({ target_url: link.target_url });
  await api.changeLink("a b", link.target_url);
  assert.equal(await api.deleteLink("a b"), undefined);
  await api.statistics("a b");

  assert.deepEqual(calls.map(([path, options]) => [
    path, options.method, options.body === undefined ? undefined : JSON.parse(options.body),
  ]), [
    ["/api/auth/register", "POST", { login: "owner", password: "pass" }],
    ["/api/auth/login", "POST", { login: "owner", password: "pass" }],
    ["/api/links", "GET", undefined],
    ["/api/links", "POST", { target_url: link.target_url }],
    ["/api/links/a%20b", "PATCH", { target_url: link.target_url }],
    ["/api/links/a%20b", "DELETE", undefined],
    ["/api/links/a%20b/stats", "GET", undefined],
  ]);
  assert(calls.every(([, options]) => options.credentials === "same-origin"));
});

test("exposes API and connection errors", async () => {
  const denied = createApi(async () => Response.json({ error: "unauthorized" }, { status: 401 }));
  await assert.rejects(denied.listLinks(), (error) =>
    error instanceof ApiError && error.status === 401 && error.code === "unauthorized");
  const offline = createApi(async () => { throw new Error("offline"); });
  await assert.rejects(offline.listLinks(), { status: 0, code: "network_error" });
});

test("the list changes only after the server confirms the operation", async () => {
  const updated = { ...link, target_url: "https://example.org" };
  const model = new Cabinet({
    listLinks: async () => [],
    createLink: async (data) => {
      assert.deepEqual(data, { target_url: link.target_url });
      return link;
    },
    changeLink: async () => updated,
    deleteLink: async () => { throw new ApiError(503, "cache_invalidation_unavailable"); },
  });

  await model.load();
  await model.createLink(link.target_url, "");
  await model.changeLink(link.code, updated.target_url);
  await assert.rejects(model.deleteLink(link.code), { status: 503 });
  assert.deepEqual(model.links, [updated]);
  model.api.deleteLink = async () => {};
  await model.deleteLink(link.code);
  assert.deepEqual(model.links, []);
});
