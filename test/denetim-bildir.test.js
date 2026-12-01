const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync, spawnSync } = require("node:child_process");
const bildir = require("../denetim-bildir");

const script = path.join(__dirname, "..", "denetim-bildir.js");
const row = (id, extra = {}) => ({ id, institution: "BİR KURUM", title: "5 MEMUR ALACAK", flags: ["Toplam tutmuyor."], first_seen: "2026-12-01T10:00:00Z", why: "korunan okuma", ...extra });

function file(rows) {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "denetim-")), "denetim.json");
  if (rows !== undefined) fs.writeFileSync(f, typeof rows === "string" ? rows : JSON.stringify({ schema: 1, checked_at: "x", unresolved: rows }));
  return f;
}

test("only listings that are new in this push are reported", () => {
  assert.deepEqual(bildir.added([row("a")], [row("a"), row("b")]).map((r) => r.id), ["b"]);
  assert.deepEqual(bildir.added([row("a"), row("b")], [row("b")]), []);
  // The same listing with new flags is not a new problem: one mail per listing.
  assert.deepEqual(bildir.added([row("a")], [row("a", { flags: ["başka"] })]), []);
});

test("a missing or broken file is an empty list", () => {
  assert.deepEqual(bildir.unresolved(file()), []);
  assert.deepEqual(bildir.unresolved(file("<html>404</html>")), []);
  assert.deepEqual(bildir.unresolved(file('{"unresolved": "yok"}')), []);
});

test("the step fails with a Turkish message naming the new listings, and only then", () => {
  const r = spawnSync(process.execPath, [script, file([row("a")]), file([row("a"), row("b", { institution: "İÇİŞLERİ BAKANLIĞI", title: "1170 SÖZLEŞMELİ PERSONEL ALACAK" })])], { encoding: "utf8" });
  assert.equal(r.status, 1);
  assert.match(r.stderr, /İÇİŞLERİ BAKANLIĞI — 1170 SÖZLEŞMELİ PERSONEL ALACAK \(ai\/ilan\/b\.json\)/);
  assert.match(r.stderr, /Neden çözülemedi: korunan okuma/);
  assert.doesNotMatch(r.stderr, /ilan\/a\.json/);
  assert.match(r.stdout, /^::error title=Okuma denetimi::İÇİŞLERİ BAKANLIĞI - 1170/m);
  // Nothing new (same list, a shorter list, no file at all): the step passes.
  for (const [before, after] of [[file([row("a")]), file([row("a")])], [file([row("a"), row("b")]), file([row("a")])], [file(), file()], [file([row("a")]), file()]]) {
    assert.match(execFileSync(process.execPath, [script, before, after], { encoding: "utf8" }), /yeni çözülemeyen ilan yok/);
  }
  // The first file ever: everything in it is new.
  assert.equal(spawnSync(process.execPath, [script, file(), file([row("a")])]).status, 1);
});
