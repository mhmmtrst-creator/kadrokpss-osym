"""Claude'un toplu iş sırası tıkanınca okuma beklemesin (30 Aralık 2026, kullanıcı: "böyle tıkanmasın, çözüm bulalım").

30 Aralık'ta okuma modelinin (Sonnet 5.5) sırası 00.01-12.56 arasında tıkandı: 21 paketin 16'sı bir saatten çok, en uzunu 13 saat bekledi.
Bir saat bekleyen telefonlar ilanı kendileri okudu ve ilçe belediyesinin ilini bilmedikleri için başka il seçene %100 dedi (Mucur). Aynı
saatlerde Opus'a giden 17 paketin hepsi 8 dakikadan kısa sürdü: modellerin sıraları ayrı görünüyor.

Kural: LATE dakikada bitmeyen paket iptal edilir, yanıtı gelmemiş ilanları AYNI FİYATTAKİ öteki modelin sırasına gönderilir. Ek ücret
yoktur: modele gitmeden iptal edilen istek ücretsizdir, iptalden önce yanıtlananlar toplanır. Tıkanan sıra REST saat dinlenir; o arada
açılan ilanlar hiç beklemeden öteki sıraya gider, sonra yeni açılan ilan onu yeniden yoklar. Bekleyen paket ise ancak son bir günde
tıkanmamış (ya da tıkandıktan sonra yanıt vermiş, flows) bir sıra varsa çekilir; yoksa bulunduğu yerde bekler: her yer yavaşken oradan
oraya taşınan ilan hep sıranın sonuna döner, hiç okunmazdı. Doğrudan okutmak ilan başına yaklaşık 0,05 $ ek tutar; kullanıcı: "şimdilik kalsın".

Taşınmak hiçbir ilana zarar vermez: yedek modelin okuyamadığı ilanın hakkı yanmaz, sonraki sıra dener (unable); sıradan dönen ilanın belgesi
o an indirilemezse bir gün boyunca yeniden denenir (recent); hesabın hatası (kredi) yedek sıraları kapatmaz (send).

Okuyucu (okuyucu.py, akademik.py) ve kural işi (kural_is.py) aynı işlevleri kullanır. Durum dosyalarında:
  "sira"       {model: en son ne zaman tıkandığı}
  "okuyamadi"  {ilan: onu okuyamamış yedek modeller}
  pending[i]   "model" (hangi sırada; yoksa ilk sıra), "iptal" (iptalin istendiği an), "donen" (yeniden gönderilebilecek ilanlar),
               "geri" (gönderilirken ilan kaydında değişen işaretlerin eski hali), "birakilan" (iptali bitmeyen paketten alınan ilanlar),
               "yol" (ilanlarını okuyamamış modeller varsa: gidebileceği öteki sıralar; boşsa iptal edilmez)
  listings[i]  "dondu" (tıkanan sıradan en son ne zaman döndüğü), "belge" (kaç ek belgeyle gönderildiği); okununca silinir
ON = False: paketler eskisi gibi bitene kadar beklenir."""
from __future__ import annotations

import datetime as dt
import time

ON = True
LATE = 10           # dakika. Aralık'ın normal günlerinde 152 paketin 151'i daha kısa sürdü (ortanca 1,7). Sınıra yakın bir yanıt (128 bin
                    # jeton) 11-14 dakika sürebilir: modele gitmiş istek iptalle kesilmez, yanıtı yine toplanır; GIVE_UP bunun için 20
REST = 6            # saat
CANCEL_WAIT = 90    # saniye: iptal, denemede 15 saniyede bitti
STEP = 10           # saniye: iptal beklenirken iki bakış arası
DAY = 24 * 60       # dakika: tıkanma işareti bekleyen paketler için bu kadar geçerli; sıradan dönen ilanın indirilemeyen belgesi bu kadar denenir
GIVE_UP = 20        # dakika: iptali bu sürede bitmeyen paketin ilanları yine de öteki sıraya gider
UNSENT = ("canceled", "expired")    # modele hiç gitmemiş, ücreti olmayan istekler
CLOSED = ("not_found_error", "permission_error")    # yedek model kalkmış ya da hesabımıza kapalı


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def minutes(iso) -> float:
    """O andan beri geçen dakika; okunamayan (ya da hiç olmayan) an için sonsuz."""
    try:
        at = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return max(0.0, (dt.datetime.now(dt.timezone.utc) - at).total_seconds() / 60)
    except (ValueError, TypeError):     # TypeError: saat dilimi yazılmamış an
        return float("inf")


def jams(state: dict) -> dict:
    s = state.get("sira")
    return s if isinstance(s, dict) else {}


def jammed(state: dict, model: str, at: str) -> None:
    if str(jams(state).get(model) or "") < at:
        state["sira"] = {**jams(state), model: at}


def resting(state: dict, model: str) -> bool:
    return ON and minutes(jams(state).get(model)) < REST * 60


def queue_of(p: dict, queues) -> str:
    return p.get("model") or queues[0]


def choose(state: dict, queues, skip=()) -> str:
    """Yeni paketin gideceği sıra: son REST saatte tıkanmamış ilk model; hepsi tıkandıysa en eskiden tıkanmış olan. skip: ilanı okuyamamış
    yedek modeller (unable)."""
    fit = [m for m in queues if m not in skip] or list(queues)
    open_ = [m for m in fit if not resting(state, m)]
    return open_[0] if open_ else max(fit, key=lambda m: minutes(jams(state).get(m)))


def unfit(state: dict, key: str) -> list:
    return (state.get("okuyamadi") or {}).get(key) or []


def send(client, state: dict, queues, requests: list, fit, record, key=str) -> None:
    """İstekleri açık sıraya gönderir; her paket gönderilir gönderilmez record({"batch", "ids", "sent", "model"}) ile yazdırılır.
    fit(params, model): isteğin o modele göre hali. key(ilan): unable'ın anahtarı; seçilen modelin okuyamadığı ilan ayrı pakette
    sonraki sıraya gider. Yedek sıra paketi kabul etmezse o sıra dinlenir ve sonraki denenir; asıl sıranın hatası eskisi gibi yükselir."""
    import okuyucu
    before, left = jams(state), list(requests)
    while left:
        to = {r["custom_id"]: choose(state, queues, unfit(state, key(r["custom_id"]))) for r in left}
        model = to[left[0]["custom_id"]]
        ids = [r["custom_id"] for r in left if to[r["custom_id"]] == model]
        try:
            batch = client.messages.batches.create(
                requests=[{**r, "params": fit(r["params"], model)} for r in left if to[r["custom_id"]] == model]).id
        except Exception as e:  # noqa: BLE001 - yalnızca aşağıdaki durum yutulur
            refused = getattr(e, "status_code", None) in (400, 403, 404)
            if refused and model != queues[0]:
                print(f"Yedek sıra paketi kabul etmedi ({model}): {okuyucu.clean(f'{type(e).__name__}: {e}')[:160]}")
                jammed(state, model, now())
                continue
            if refused and jams(state) != before:
                state["sira"] = before      # asıl sıra da almıyor: sorun sıralarda değil, hesapta (kredi bitti) ya da istekte
            raise
        ways = [m for m in queues if m != model and any(m not in unfit(state, key(i)) for i in ids)]
        record({"batch": batch, "ids": ids, "sent": now(), "model": model, **({"yol": ways} if len(ways) < len(queues) - 1 else {})})
        left = [r for r in left if to[r["custom_id"]] != model]


def undo(state: dict, p: dict, lid: str) -> None:
    """Gönderilirken ilan kaydında değişen işaretler ("geri") eski haline döner: yoksa okunmamış ilan bir daha gönderilmezdi."""
    marks, meta = (p.get("geri") or {}).pop(lid, None), (state.get("listings") or {}).get(lid)
    for k, v in (marks or {}).items() if meta is not None else ():
        if v is None:
            meta.pop(k, None)
        else:
            meta[k] = v


def returned(state: dict, p: dict, lid: str, queues, kind: str = "canceled") -> None:
    """Modele hiç gitmemiş istek (UNSENT): sırası tıkanmıştır; ilanın hakkı yanmaz, yeniden gönderilebilir."""
    if kind == "canceled":
        p.setdefault("iptal", now())    # iptali istedik ama yanıtı yolda kaybolmuş olabilir
    undo(state, p, lid)
    p.setdefault("donen", []).append(lid)
    jammed(state, queue_of(p, queues), p.get("iptal") or now())
    meta = (state.get("listings") or {}).get(lid)
    if meta is not None:
        meta["dondu"] = now()


def flows(state: dict, p: dict, queues) -> None:
    """Paket kendiliğinden bitti ve yanıt getirdi: tıkandıktan sonra gönderildiyse sırası yeniden akıyordur, işareti kalkar."""
    model = queue_of(p, queues)
    if not p.get("iptal") and str(p.get("sent") or "") > str(jams(state).get(model) or "~"):
        state["sira"] = {m: at for m, at in jams(state).items() if m != model}


def recent(meta: dict) -> bool:
    """Tıkanan sıradan son bir günde dönmüş ilan: gönderilmişken geri alındı; belgesi o an indirilemezse hakkı yanmaz, yeniden denenir."""
    return minutes(meta.get("dondu")) < DAY


def unable(state: dict, p: dict, lid: str, queues, key: str = "", kind: str = "") -> bool:
    """Yedek model ilanı okuyamadı (yanıtı kesildi, şemaya uymadı, reddetti): ilanın hakkı yanmaz, o modele bir daha gönderilmez, sonraki
    sıra dener. Asıl modelin okuyamadığı ilan eskisi gibi sayılır (False). kind: isteğin hatası; CLOSED ise sorun ilanda değil sırada."""
    model = queue_of(p, queues)
    if model == queues[0]:
        return False
    if kind in CLOSED:
        jammed(state, model, now())
    elif model not in unfit(state, key or lid):
        state.setdefault("okuyamadi", {}).setdefault(key or lid, []).append(model)
    undo(state, p, lid)
    p.setdefault("donen", []).append(lid)
    return True


def forget(state: dict, lid: str, key: str = "") -> None:
    """Okunan (ya da portaldan kalkan) ilanın buradaki izleri silinir."""
    (state.get("okuyamadi") or {}).pop(key or lid, None)
    for k in ("dondu", "belge"):
        ((state.get("listings") or {}).get(lid) or {}).pop(k, None)


def superseded(p: dict, lid: str, read_at) -> bool:
    """İptali geç biten paketten gelen yanıt: ilan o arada öteki sırada okunduysa yeni okuma kalır."""
    return lid in (p.get("birakilan") or []) and str(read_at or "") > str(p.get("iptal") or "")


def cancel(client, p: dict) -> None:
    """Paketin iptalini ister. İstenemezse (ağ) sonraki bakışta yeniden denenir; o arada bitmiş paketin yanıtları olağan yoldan toplanır."""
    import okuyucu
    try:
        client.messages.batches.cancel(p["batch"])
    except Exception as e:  # noqa: BLE001 - iptal edilemeyen paket okumayı durdurmaz
        if getattr(e, "status_code", None) != 400:      # 400: paket bitmiş, iptal edilecek bir şey yok
            print(f"Takılan paket iptal edilemedi: {okuyucu.clean(f'{type(e).__name__}: {e}')[:160]}")
        return
    p["iptal"] = now()
    print(f"Paket {minutes(p.get('sent')):.0f} dakikadır bitmedi, iptal istendi: {len(p['ids'])} ilan ({p.get('model') or 'ilk sıra'})")


def unblock(client, state: dict, queues, late: int, collect, save, may=lambda p: True) -> None:
    """late dakikadır bitmeyen paketleri, gidecek açık bir sıra varsa iptal eder ve iptalin bitmesini en çok CANCEL_WAIT saniye bekler.
    collect: biten paketlerin yanıtlarını toplayıp onları "pending"den çıkaran işlev (modele gitmemişleri returned ile bildirir); save:
    durumu kaydeden işlev. İptali bitmeyen paketin ilanları yerinde kalır (iki kez ödenmesin); GIVE_UP dakika sonra yine de alınır.
    may(paket): ilanları şimdi yeniden gönderilebilir mi (ayın sınırı dolduysa hayır: iptal edilirse yeni aya kadar okunmazdı)."""
    def stuck(p: dict) -> bool:
        if not p.get("ids") or p.get("iptal"):
            return bool(p.get("ids"))
        ways = [m for m in p.get("yol", queues) if m != queue_of(p, queues)]
        return minutes(p.get("sent")) >= late and may(p) and any(minutes(jams(state).get(m)) >= DAY for m in ways)

    late_ones = [p for p in state["pending"] if stuck(p)] if ON else []
    if not late_ones:
        return
    for p in late_ones:
        if not p.get("iptal"):
            cancel(client, p)
    save()      # iptal hemen yazılır: çalıştırma yarıda kesilirse sonraki, bu paketi okuma hatası saymasın
    waiting = lambda: [p for p in late_ones if p.get("iptal") and any(p is q for q in state["pending"])]     # noqa: E731
    for turn in range(CANCEL_WAIT // STEP + 1):
        if turn:
            time.sleep(STEP)
        collect()
        if not waiting():
            break
    for p in waiting():
        if minutes(p["iptal"]) >= GIVE_UP:
            print(f"Takılan paketin iptali bitmedi: {len(p['ids'])} ilan beklenmeden öteki sıraya gidecek")
            p["birakilan"], p["ids"] = p["ids"], []
            for lid in p["birakilan"]:
                returned(state, p, lid, queues)
    save()


def report(state: dict, queues) -> str:
    """ai/saglik.json'a yazılan not (günlük bakış için; e-posta göndermez): dinlenen sıralar ve bir saatten uzun bekleyen ilanlar; yoksa boş."""
    out = [f"{m} sırası tıkandı ({jams(state)[m]})" for m in queues if resting(state, m)]
    old = [p for p in state["pending"] if p.get("ids") and minutes(p.get("sent")) >= 60]
    if old:
        out.append(f"{sum(len(p['ids']) for p in old)} ilan bir saatten uzun süredir sırada (en eskisi {min(str(p.get('sent')) for p in old)})")
    return "; ".join(out)
