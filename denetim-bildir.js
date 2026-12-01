// Okuma denetiminin e-posta bildirimi (2026-12-01). GitHub başarısız olan işi depo sahibine e-postayla bildirir; bu betik
// osym.yml'in SON adımında çalışır ve yalnızca bu yüklemeyle ai/denetim.json'a YENİ giren "çözülemeyen" ilan varsa hata
// verir. Böylece her yeni sorun için bir e-posta gider; aynı ilan sonraki yüklemelerde yeniden bildirilmez.
//
// Kullanım: node denetim-bildir.js <önceki denetim.json> <yeni denetim.json>
// (dosya yoksa ya da bozuksa boş liste sayılır: denetim hiç çalışmamış bir depo hata vermez)
const fs = require("node:fs");

/** Bir denetim.json'daki çözülemeyen ilanlar; okunamayan dosya boş listedir. */
function unresolved(file) {
  try {
    const rows = JSON.parse(fs.readFileSync(file, "utf8")).unresolved;
    return Array.isArray(rows) ? rows.filter((r) => r && typeof r.id === "string") : [];
  } catch {
    return [];
  }
}

/** Öncekinde olmayan (kimliğine göre) yeni girenler. */
function added(before, after) {
  const known = new Set(before.map((r) => r.id));
  return after.filter((r) => !known.has(r.id));
}

/** E-postada ve iş kaydında görünecek Türkçe ileti. */
function message(rows) {
  const lines = [`Okuma denetimi: ${rows.length} ilanın okumasında çözülemeyen sorun var. Elle bakılmalı:`, ""];
  for (const r of rows) {
    lines.push(`• ${r.institution || "?"} — ${r.title || "?"} (ai/ilan/${r.id}.json)`);
    if (r.why) lines.push(`    Neden çözülemedi: ${r.why}`);
    for (const f of (Array.isArray(r.flags) ? r.flags : []).slice(0, 6)) lines.push(`    - ${String(f).slice(0, 400)}`);
    if (Array.isArray(r.flags) && r.flags.length > 6) lines.push(`    … ve ${r.flags.length - 6} işaret daha`);
  }
  lines.push("", "Okumayı düzeltince (yeni read_at) ya da doğru bulup dosyaya \"denetim_tamam\": true yazınca ilan listeden düşer.");
  return lines.join("\n");
}

if (require.main === module) {
  const [before, after] = process.argv.slice(2);
  const rows = added(unresolved(before), unresolved(after));
  if (rows.length) {
    const text = message(rows);
    console.error(text);
    // GitHub'ın iş özetinde ve bildiriminde görünen hata satırı (tek satır olmalı).
    console.log(`::error title=Okuma denetimi::${rows.map((r) => `${r.institution || "?"} - ${r.title || "?"}`).join("; ").slice(0, 900)}`);
    process.exit(1);
  }
  console.log("Okuma denetimi: yeni çözülemeyen ilan yok");
}

module.exports = { unresolved, added, message };
