// Runs with Node's own test runner: npm test
import test from "node:test";
import assert from "node:assert/strict";
import { TILES, buildTowers, dataNumbers, layerLabel, mix, niceUnit, splitNumbers, stateCode } from "../src/towers.ts";

const VIEW = { w: 1012, h: 760, cx: 545, cy: 392, scale: 97, yaw: 11, pitch: 58, dist: 26, layer: 0.092, gap: 0.3 };
const BEDS = new Map(Object.entries({ LD: 362.3, AN: 350.5, CH: 329.9, LA: 268.2, SK: 264.6, HP: 222.9, GA: 215.3, PB: 62.2, MH: 21.7, BR: 21.1 }));
const get = (ts, code) => ts.find((t) => t.code === code);

test("36 states and UTs, each on its own square", () => {
  assert.equal(TILES.length, 36);
  assert.equal(new Set(TILES.map((t) => t[0])).size, 36);
  assert.equal(new Set(TILES.map((t) => `${t[2]},${t[3]}`)).size, 36);
});

test("state names and codes are found in any spelling", () => {
  assert.equal(stateCode("Jammu & Kashmir"), "JK");
  assert.equal(stateCode("tamil nadu"), "TN");
  assert.equal(stateCode("up"), "UP");
  assert.equal(stateCode("India"), undefined);
});

test("one layer is a round number and the tallest tower stays small", () => {
  assert.equal(niceUnit(20.76, 21), 1);
  assert.equal(niceUnit(362.3, 15), 25);
  for (const max of [0.004, 0.9, 7, 94.2, 1717, 20758.7, 241970000]) {
    const layers = max / niceUnit(max, 15);
    assert.ok(layers <= 15.0001 && layers > 5, `${max} gives ${layers} layers`);
  }
  assert.equal(niceUnit(0, 15), 1);
});

test("a tower has one layer per unit, and the last one is a part layer", () => {
  const ts = buildTowers(new Map([["UP", 20.76], ["BR", 8], ["GA", 0.08]]), 1, VIEW);
  assert.equal(get(ts, "UP").layers.length, 21);
  assert.equal(get(ts, "BR").layers.length, 8);
  assert.equal(get(ts, "GA").layers.length, 1);
  assert.equal(get(ts, "TN").value, null);
  assert.equal(get(ts, "TN").layers.length, 0);
});

test("a bigger value always reaches higher", () => {
  const top = (v) => get(buildTowers(new Map([["UP", v], ["KL", 40]]), 1, VIEW), "UP").top[1];
  assert.ok(top(20) < top(12) && top(12) < top(11.5) && top(11.5) < top(3));
});

test("a code behind a tall tower slides to the part you can see", () => {
  const ts = buildTowers(BEDS, 25, VIEW);
  assert.ok(get(ts, "PB").text && get(ts, "PB").text.size < 34); // Chandigarh stands in front of Punjab
  assert.equal(get(ts, "LD").text.size, 34);
  assert.equal(ts.filter((t) => t.value !== null && !t.text).length, 0);
});

test("no broken numbers in any path, from any angle", () => {
  for (const yaw of [-40, -10, 0, 10, 40]) {
    const s = JSON.stringify(buildTowers(BEDS, 25, { ...VIEW, yaw }));
    assert.ok(!/NaN|Infinity/.test(s));
  }
  assert.ok(!/NaN/.test(JSON.stringify(buildTowers(new Map([["UP", 0]]), 1, VIEW))));
});

test("negative numbers are drawn flat, never as a tall tower", () => {
  const ts = buildTowers(new Map([["UP", -12], ["BR", 30]]), 1, VIEW, true);
  assert.equal(get(ts, "UP").layers.length, 1);
  assert.equal(get(ts, "BR").layers.length, 1);
});

test("the caption says what one layer is", () => {
  assert.equal(layerLabel(25, "beds_per_lakh"), "One layer is 25 beds per lakh.");
  assert.equal(layerLabel(1, "million_tonnes"), "One layer is 1 million tonnes.");
  assert.equal(layerLabel(5, "pct_measles"), "One layer is 5%.");
  assert.equal(layerLabel(2, "ptr_secondary"), "One layer is 2.");
});

test("only numbers from the data light up in an answer", () => {
  const d = dataNumbers(["state", "year", "million_tonnes"], [["Uttar Pradesh", 2024, 20.76], ["Telangana", 2024, 17.45]]);
  const hits = splitNumbers("In 2024-25, the top 5: 20.8 million tonnes, then 17.4 or 99.9.", d).filter((p) => p.hit).map((p) => p.text);
  assert.deepEqual(hits, ["20.8", "17.4"]);
  const ptr = dataNumbers(["ptr"], [[40], [30], [25]]);
  assert.deepEqual(splitNumbers("Norm 30:1. In 2024-25 Jharkhand had 40.", ptr).filter((p) => p.hit).map((p) => p.text), ["40"]);
  const big = dataNumbers(["rice"], [[14360.9]]);
  assert.deepEqual(splitNumbers("Punjab grew 14,360.9 thousand tonnes.", big).filter((p) => p.hit).map((p) => p.text), ["14,360.9"]);
});

test("mix stays inside the two colours", () => {
  assert.equal(mix("000000", "ffffff", -1), "#000000");
  assert.equal(mix("000000", "ffffff", 2), "#ffffff");
});
