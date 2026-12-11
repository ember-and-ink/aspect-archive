"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { loadModules, plain, SAUCEPAN_SRC_DIR } = require("./helpers/load-src");

// client-saucepan.js only declares at load time; lorebookIds reads the page's
// /lorebook/<id> links through document.querySelectorAll, stubbed here.
function load(hrefs = []) {
  const document = { querySelectorAll: () => hrefs.map((href) => ({ href })) };
  const mods = loadModules(["client-saucepan.js"], ["SaucepanClient"], { document }, SAUCEPAN_SRC_DIR);
  return mods.SaucepanClient;
}

const A = "aaaaaaaa-1111-4111-8111-111111111111";
const B = "bbbbbbbb-2222-4222-8222-222222222222";
const C = "cccccccc-3333-4333-8333-333333333333";

test("lorebookIds takes the API listing's ids, in listing order", () => {
  const client = load();
  assert.deepEqual(plain(client.lorebookIds([{ id: B, name: "b" }, { id: A, name: "a" }])), [B, A]);
});

test("lorebookIds appends page links the listing did not cover, without duplicates", () => {
  const client = load([`https://saucepan.ai/lorebook/${A}`, `https://saucepan.ai/lorebook/${C}`]);
  assert.deepEqual(plain(client.lorebookIds([{ id: A }, { id: B }])), [A, B, C]);
});

test("lorebookIds falls back to page links when the listing is empty or missing", () => {
  const client = load([`https://saucepan.ai/lorebook/${A}`]);
  assert.deepEqual(plain(client.lorebookIds([])), [A]);
  assert.deepEqual(plain(client.lorebookIds()), [A]);
});

test("lorebookIds skips listing rows without a string id", () => {
  const client = load();
  assert.deepEqual(plain(client.lorebookIds([null, {}, { id: 7 }, { id: A }])), [A]);
});
