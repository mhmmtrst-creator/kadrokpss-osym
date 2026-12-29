// Ayar dosyası (app-config.json): telefonlar yeni ÖSYM tercih kılavuzunu, uzaktan anahtarları ve benzerlerini buradan
// öğrenir. Dosyaya açılışta ve arka planda belli aralıklarla kendileri bakar; dosya değişince sunucu onlara ayrıca
// "şimdi kontrol et" der (watch.js runSettings, ilan.message). Neden: 2026-12-29'da KPSS-2026/3 kılavuzu 15:23'te
// yayınlandı, dosyayı birkaç dakika önce okumuş telefonlar bir saat boyunca göremedi (kullanıcı: "telefonlar bizim
// istediğimiz bir zamanda da bakabilsin").
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");

const FILE = "app-config.json";

/**
 * raw.githubusercontent.com bir dosyanın eski halini en çok beş dakika verir (cache-control: max-age=300). Uyandırma bu
 * süre dolmadan giderse telefon eskisini okur; yarım dakika pay bırakılır.
 */
const CDN_MS = 330_000;

/** Dosyanın özeti; okunamıyorsa ya da bozuksa null (o zaman kimse uyandırılmaz). Boşluk ve satır düzeni sayılmaz. */
function key(dir) {
  try {
    const parsed = JSON.parse(fs.readFileSync(path.join(dir, FILE), "utf8"));
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    return crypto.createHash("sha1").update(JSON.stringify(parsed)).digest("hex");
  } catch {
    return null;
  }
}

/**
 * Ne yapılacağı: [now] dosyanın özeti, [old] son uyandırmadaki, [quiet] gece mi.
 * "yok": değişmemiş ya da okunamamış. "ilk": kayıt yokmuş, yalnızca hatırlanır. "gece": sabahki ilk çalışmaya kalır
 * (hatırlanmaz, sabah yine değişmiş sayılır). "uyandir": telefonlara haber verilir.
 */
function plan(old, now, quiet) {
  if (!now || old === now) return "yok";
  if (!old) return "ilk";
  return quiet ? "gece" : "uyandir";
}

module.exports = { FILE, CDN_MS, key, plan };
