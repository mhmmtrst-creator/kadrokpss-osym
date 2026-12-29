// ayar.js ve watch.js: ayar dosyası ya da ilan listesi değişince telefonların uyandırılması.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const ayar = require("../ayar");

const dir = (text) => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), "ayar-"));
  if (text !== null) fs.writeFileSync(path.join(d, ayar.FILE), text);
  return d;
};

test("the key follows the content, not the layout of the file", () => {
  const a = ayar.key(dir('{"osymTercih":{"version":1},"macRules":true}'));
  const b = ayar.key(dir('{\n  "osymTercih": {"version": 1},\n  "macRules": true\n}\n'));
  const c = ayar.key(dir('{"osymTercih":{"version":2},"macRules":true}'));
  assert.match(a, /^[0-9a-f]{40}$/);
  assert.equal(a, b);
  assert.notEqual(a, c);
});

test("a missing, broken or odd file wakes nobody", () => {
  for (const d of [dir(null), dir("{"), dir("[]"), dir("null"), dir('"x"')]) {
    assert.equal(ayar.key(d), null);
    assert.equal(ayar.plan("eski", ayar.key(d), false), "yok");
  }
});

test("phones are woken only when a known file changed, and never at night", () => {
  assert.equal(ayar.plan("a", "a", false), "yok");
  assert.equal(ayar.plan(null, "a", false), "ilk");
  assert.equal(ayar.plan(undefined, "a", true), "ilk");
  assert.equal(ayar.plan("a", "b", false), "uyandir");
  assert.equal(ayar.plan("a", "b", true), "gece");
});

test("the repository's own settings file is readable, and the CDN's five minutes are waited out", () => {
  assert.match(ayar.key(path.join(__dirname, "..")), /^[0-9a-f]{40}$/);
  assert.ok(ayar.CDN_MS > 300_000 && ayar.CDN_MS < 10 * 60_000);
});

const AYAR = "server/ayarWatch", ILAN = "server/ilanWatch";
const day = new Date("2026-12-29T13:00:00Z"), night = new Date("2026-12-29T21:30:00Z"), morning = new Date("2026-12-30T04:01:00Z");
const own = ayar.key(path.join(__dirname, ".."));

/** watch.js with a pretend Firebase that remembers what is written; writing and sending can be made to fail. */
function pretend(store = {}) {
  const p = { store, sent: [], waits: [], writes: 0, writeFails: false, sendFails: false };
  const doc = (name) => ({
    // As in Firestore, what was read does not change when the document is written again.
    get: async () => { const exists = name in store, was = store[name]; return { exists, get: (k) => (was || {})[k], data: () => was }; },
    set: async (v) => { p.writes++; if (p.writeFails) throw new Error("RESOURCE_EXHAUSTED"); store[name] = v; },
    delete: async () => { delete store[name]; },
  });
  const admin = {
    apps: [1], initializeApp() {},
    messaging: () => ({ send: async (m) => { if (p.sendFails) throw new Error("FCM kapalı"); p.sent.push(m); } }),
    firestore: Object.assign(() => ({ doc }), { FieldValue: { serverTimestamp: () => "şimdi" } }),
  };
  const Module = require("node:module");
  const load = Module._load;
  Module._load = function (name, ...rest) { return name === "firebase-admin" ? admin : name === "cheerio" ? {} : load.call(this, name, ...rest); };
  const file = require.resolve("../watch");
  delete require.cache[file];
  try {
    p.watch = require("../watch");
  } finally {
    Module._load = load;
    delete require.cache[file];
  }
  /** One run of the settings job; [times] is what the clock shows, one look after the other (the last one stays). */
  p.settings = (...times) => p.watch.runSettings(() => {}, () => (times.length > 1 ? times.shift() : times[0]), async (ms) => { p.waits.push(ms); });
  return p;
}

/** A run while ÖSYM's site is down. */
async function osymDown(p, at) {
  const real = global.fetch;
  global.fetch = async () => { throw new Error("ÖSYM kapalı"); };
  try {
    await assert.rejects(p.watch.run(() => {}, () => at), /ÖSYM kapalı/);
  } finally {
    global.fetch = real;
  }
}

test("a changed settings file wakes the phones once, silently, after the CDN's old copy is gone", async () => {
  const p = pretend({ [AYAR]: { key: "eski" } });
  await p.settings(day);
  assert.deepEqual(p.waits, [ayar.CDN_MS]);
  assert.equal(p.sent.length, 1);
  assert.equal(p.sent[0].topic, "ilanlar");
  assert.equal(p.sent[0].data.type, "listings");
  assert.equal(p.sent[0].notification, undefined);
  assert.equal(p.store[AYAR].key, own);
  await p.settings(day);
  assert.deepEqual([p.sent.length, p.waits.length], [1, 1]);
});

test("the first run only remembers; the same file sends nothing", async () => {
  const p = pretend();
  await p.settings(day);
  assert.deepEqual([p.sent.length, p.waits.length, p.store[AYAR].key], [0, 0, own]);
  await p.settings(day);
  assert.deepEqual([p.sent.length, p.waits.length, p.writes], [0, 0, 1]);
});

test("a change made at night waits for the morning, also when the wait itself runs into the night", async () => {
  const p = pretend({ [AYAR]: { key: "eski" } });
  await p.settings(night);
  assert.deepEqual([p.sent.length, p.waits.length, p.store[AYAR].key], [0, 0, "eski"]);
  // 22.57 when the run starts, 23.02 when the wait is over.
  await p.settings(new Date("2026-12-29T19:57:00Z"), new Date("2026-12-29T20:02:30Z"));
  assert.deepEqual([p.sent.length, p.waits.length, p.store[AYAR].key], [0, 1, "eski"]);
  await p.settings(morning);
  assert.deepEqual([p.sent.length, p.store[AYAR].key], [1, own]);
});

test("while nothing can be written nobody is woken, however often the job runs; then once", async () => {
  const p = pretend({ [AYAR]: { key: "eski" }, [ILAN]: { seen: [] } });
  p.writeFails = true;
  for (let i = 0; i < 4; i++) {
    await assert.rejects(p.settings(day), /RESOURCE_EXHAUSTED/);
    await osymDown(p, day);
  }
  assert.equal(p.sent.length, 0);
  p.writeFails = false;
  for (let i = 0; i < 3; i++) {
    await p.settings(day);
    await osymDown(p, day);
  }
  assert.equal(p.sent.length, 2);
});

test("a wake-up that could not be sent is tried again by the next run", async () => {
  const p = pretend({ [AYAR]: { key: "eski" }, [ILAN]: { seen: ["a|b|c"] } });
  p.sendFails = true;
  await assert.rejects(p.settings(day), /FCM kapalı/);
  await osymDown(p, day);
  assert.deepEqual(p.store, { [AYAR]: { key: "eski" }, [ILAN]: { seen: ["a|b|c"] } });
  p.sendFails = false;
  await p.settings(day);
  await osymDown(p, day);
  assert.equal(p.sent.length, 2);
  assert.equal(p.store[AYAR].key, own);
  assert.ok(p.store[ILAN].seen.length > 1);
});

test("ÖSYM's site down: the listings' wake-up still goes out once, not at night, and the run ends in error", async () => {
  const p = pretend({ [AYAR]: { key: "eski" }, [ILAN]: { seen: [] } });
  await osymDown(p, night);
  assert.deepEqual([p.sent.length, p.store[ILAN].seen.length], [0, 0]);
  await osymDown(p, day);
  await osymDown(p, day);
  assert.equal(p.sent.length, 1);
  assert.equal(p.sent[0].topic, "ilanlar");
  // The settings file is another job's work (osym.yml, ayar): its wait must not hold the news back.
  assert.equal(p.store[AYAR].key, "eski");
});

test("the workflow gives the settings file a queue of its own, today's copy of it, and time for the wait", () => {
  const yml = fs.readFileSync(path.join(__dirname, "..", ".github", "workflows", "osym.yml"), "utf8");
  const [, watch, settings] = yml.match(/\n  watch:\n([\s\S]*?)\n  ayar:\n([\s\S]*)$/);
  assert.match(watch, /group: osym\n/);
  assert.match(watch, /run: node cli\.js\n/);
  assert.match(settings, /group: ayar\n/);
  assert.match(settings, /ref: main\n/);
  assert.match(settings, /runSettings\(\)/);
  assert.ok(Number(settings.match(/timeout-minutes: (\d+)/)[1]) * 60_000 > ayar.CDN_MS + 3 * 60_000);
  assert.match(yml, /- "app-config\.json"\n/);
});
