// ÖSYM duyurularını okur; takip edilen bir sınavın sonucu, yerleştirmesi, cevap anahtarı veya giriş
// belgesi çıkınca o sınavı takip eden telefonlara (FCM konusu osym_<sınav>) anında haber verir.
// Telefondaki OsymWatchWorker yedek olarak çalışmaya devam eder; aynı duyuru telefonda iki kez bildirilmez.
// GitHub Actions (cli.js, 5 dakikada bir) ya da Firebase Functions (index.js) çalıştırır.
const admin = require("firebase-admin");
const osym = require("./osym");
const ilan = require("./ilan");
const maclist = require("./macliste");
const ayar = require("./ayar");

if (!admin.apps.length) admin.initializeApp();

const UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36 KadroKPSS";

async function get(url) {
  const r = await fetch(url, { headers: { "User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9" }, signal: AbortSignal.timeout(60_000) });
  if (!r.ok) throw new Error(`HTTP ${r.status} ${url}`);
  return { body: await r.text(), url: r.url };
}

function istanbulDay() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul" }).format(new Date());
}

async function read(today) {
  const [list, home] = await Promise.allSettled([get(osym.LIST_URL), get(osym.HOME_URL)]);
  const out = [];
  if (list.status === "fulfilled") out.push(...osym.parse(list.value.body));
  if (home.status === "fulfilled") {
    const w = osym.welcome(home.value.body, home.value.url, today);
    if (w) out.push(w);
    out.push(...osym.parse(home.value.body, home.value.url));
  }
  if (list.status === "rejected" && home.status === "rejected") throw list.reason;
  const seen = new Set();
  return out.filter((n) => !seen.has(n.url) && seen.add(n.url));
}

/** Bir duyuruyu ilgilendirdiği sınavların konularına gönderir (FCM koşulu en çok 5 konu alır). */
async function send(n) {
  const topics = n.exams.map((e) => `'osym_${e}' in topics`);
  for (let i = 0; i < topics.length; i += 5) {
    await admin.messaging().send({
      condition: topics.slice(i, i + 5).join(" || "),
      data: { type: "osym", title: n.title, url: n.url, day: n.day || "" },
      android: { priority: "high", ttl: 24 * 3600 * 1000 },
      apns: osym.apns(n),
    });
  }
}

/**
 * Bir çalışma: ÖSYM duyuruları, sonra Kamu İlan. İkisi birbirinden bağımsız: ÖSYM okunamayınca ilanlara hiç bakılmıyordu
 * (2026-12-29'a kadar); şimdi yine bakılır, hata en sonda bildirilir. Ayar dosyası (runSettings) ayrı bir iştir
 * (osym.yml › ayar): beş buçuk dakikalık beklemesi bu haberleri geciktirmez.
 */
async function run(log = console.log, clock = () => new Date()) {
  let failed = null;
  try {
    await runOsym(log);
  } catch (e) {
    failed = e;
    log("ÖSYM okunamadı:", e.message || e);
  }
  try {
    await runListings(log, clock());
  } catch (e) {
    log("Kamu İlan okunamadı:", e.message || e);
  }
  if (failed) throw failed;
}

async function runOsym(log) {
  const today = istanbulDay();
  const notices = (await read(today)).filter((n) => n.kind && n.exams.length);
  const ref = admin.firestore().doc("server/osymWatch");
  const snap = await ref.get();
  const first = !snap.exists;
  const seen = new Set(snap.exists ? snap.get("seen") || [] : []);
  // İlk çalışmada yalnızca bugünkü duyurular haber sayılır.
  const fresh = osym.fresh(notices, seen, today, first).sort((a, b) => (b.day || "").localeCompare(a.day || ""));
  let sent = 0;
  for (const n of fresh.slice(0, 6)) {
    await send(n);
    sent++;
    log("Gönderildi:", n.title, n.exams.join(","));
  }
  // Sayfalarda şu an olan her şey hatırlanır; eskiler küme büyüyünce yer açar.
  const current = new Set(osym.remembered(notices));
  const older = [...seen].filter((x) => !current.has(x));
  const keep = [...current, ...older.slice(-Math.max(0, 1500 - current.size))];
  await ref.set({ seen: keep, at: admin.firestore.FieldValue.serverTimestamp() });
  log(`${notices.length} ilgili duyuru okundu, ${sent} yeni bildirim.`);
}

/**
 * Önce hatırlar ([next]), sonra "ilanlar" konusundaki telefonları uyandırır. Sıra önemli: kayıt yazılamıyorsa (Firestore
 * kotası, 2026-11-19) kimse uyandırılmaz; tersi olsaydı her çalışma aynı şeyi yeni sanıp telefonları yeniden uyandırırdı.
 * Haber gitmezse eski kayıt ([snap]) geri konur, sonraki çalışma yeniden dener.
 */
async function rememberThenWake(ref, snap, next, count, log) {
  await ref.set({ ...next, at: admin.firestore.FieldValue.serverTimestamp() });
  try {
    await admin.messaging().send(ilan.message(count));
  } catch (e) {
    await (snap.exists ? ref.set(snap.data()) : ref.delete()).catch((x) => log("Eski kayıt geri konamadı:", x.message || x));
    throw e;
  }
}

/**
 * Ayar dosyası (app-config.json) değiştiyse "ilanlar" konusundaki telefonlara "şimdi kontrol et" der (ayar.js). Metni
 * olmayan aynı uyandırmadır (ilan.message): telefon dosyayı kendisi okur, yeni kılavuzu kendisi bildirir. Gece (23–07)
 * gönderilmez, sabahki ilk çalışmaya kalır. Dosyanın eski kopyası dağıtım sunucusunda beş dakika kalabildiği için o
 * kadar beklenir, sonra saate ve kayda yeniden bakılır. Uyanınca Android 1.5.0 dosyayı ancak 3 saatten eskiyse okur,
 * iPhone 1.1.7 hiç okumaz; sonraki sürümler her uyandırmada okur ("şimdi oku").
 */
async function runSettings(log = console.log, clock = () => new Date(), wait = (ms) => new Promise((r) => setTimeout(r, ms))) {
  const key = ayar.key(__dirname);
  const ref = admin.firestore().doc("server/ayarWatch");
  const look = async () => {
    const snap = await ref.get();
    return { snap, what: ayar.plan(snap.exists ? snap.get("key") : null, key, ilan.quiet(clock())) };
  };
  let { snap, what } = await look();
  if (what === "uyandir") {
    await wait(ayar.CDN_MS);
    ({ snap, what } = await look());
  }
  if (what === "yok") {
    log("Ayar dosyası: değişiklik yok.");
  } else if (what === "gece") {
    log("Ayar dosyası değişti; gece, telefonlara sabah haber verilecek.");
  } else if (what === "ilk") {
    await ref.set({ key, at: admin.firestore.FieldValue.serverTimestamp() });
    log("Ayar dosyası ilk kez görüldü, hatırlandı.");
  } else {
    await rememberThenWake(ref, snap, { key }, 1, log);
    log("Ayar dosyası değişti, telefonlar uyandırıldı.");
  }
}

/**
 * Kamu İlan'da yeni ilan varsa "ilanlar" konusundaki telefonları uyandırır (ilan.js). Gece (23–07)
 * gönderilmez ve yeni ilanlar hatırlananlara eklenmez: sabahki ilk çalışma onları yine yeni sayar.
 * Liste Mac'ten gelir (macliste.js, ai/durum.json): portal GitHub'a 403 veriyor ve Mac'in kaydı yapay zekâ
 * okumalarıyla birlikte geldiği için uyanan telefon okumayı hazır bulur. Dosya yoksa portal denenir.
 */
async function runListings(log = console.log, now = new Date()) {
  const mac = maclist.rows(__dirname);
  const rows = mac || ilan.parse((await get(ilan.BASE)).body);
  const source = mac ? "Mac listesi" : "portal";
  if (!rows.length) {
    log(`Kamu İlan (${source}): liste boş, bir şey yapılmadı.`);
    return;
  }
  const ref = admin.firestore().doc("server/ilanWatch");
  const snap = await ref.get();
  const first = !snap.exists;
  const seen = new Set(snap.exists ? snap.get("seen") || [] : []);
  // Mac listesine geçilen ilk çalışmada son 3 saatte okunan ilanlar için telefonlar bir kez uyanır.
  const fresh = first && mac ? maclist.recent(rows, maclist.readAt(__dirname), now) : ilan.fresh(rows, seen, first);
  if (fresh.length && ilan.quiet(now)) {
    log(`Kamu İlan (${source}): ${fresh.length} yeni ilan; gece, sabah bildirilecek.`);
    return;
  }
  const next = { seen: ilan.remembered(rows, seen) };
  if (fresh.length) {
    await rememberThenWake(ref, snap, next, fresh.length, log);
    log(`Kamu İlan (${source}): ${fresh.length} yeni ilan, telefonlar uyandırıldı:`, fresh.slice(0, 3).map((r) => r.kurum).join("; "));
  } else {
    await ref.set({ ...next, at: admin.firestore.FieldValue.serverTimestamp() });
    log(`Kamu İlan (${source}): ${rows.length} ilan, yeni yok${first ? " (ilk çalışma)" : ""}.`);
  }
}

module.exports = { run, runListings, runSettings };
