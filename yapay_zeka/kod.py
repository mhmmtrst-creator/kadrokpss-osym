# -*- coding: utf-8 -*-
"""Kod dili (2026-12-19, kullanıcının isteği: "anlaşılmayan bir ilan olursa Mac okuyup anlayınca yeni uygulamanın anlayacağı
bir dille gönderebilsin, düzeltebilsin, güncelleme gerektirmesin").

Bugün telefon, Mac'in yazdığı serbest cümleleri kendi kalıplarıyla yeniden okuyor; tanımadığı yazımdaki şart sessizce
uygulanmıyor. Kod dilinde Mac şartı CÜMLE olarak değil KOD olarak da yazar; telefon kodu yalnızca profille karşılaştırır.
Yeni bir yazım çıktığında düzeltme burada (Mac'te) yapılır, 15 dakikada yayına girer, uygulama güncellemesi gerekmez.

Okumadaki her kadroya iki alan eklenir (mağazadaki eski sürümler bilmediği alanı atlar, cümleler onlar için yerinde kalır):
  "kodlu": Mac'in bu kadroda ÜSTLENDİĞİ şart türleri. Telefon o türü bu kadro için cümleden okumaz, yalnızca koda bakar.
  "kod":   şartlar. Her biri {"tur", "metin" (ilandaki cümle), türün kendi alanları}:
    ikamet            {"iller": ["Artvin"], "ilce": "Hopa ilçesi" (yalnızca gösterilir)}
    ust_ogrenim_yok   kadronun düzeyinin üstünde mezun olan başvuramaz. KOD kapalıyken de yazılır (UST_OGRENIM): yalnız P94 isteyen lise
                      ve yalnız P93 isteyen ön lisans kadrosu; "metin" boştur, telefon ilanda olmayan bir sözü alıntılamaz.
    kpss_yok          KPSS puanı aranmıyor
    belge             {"kimlik": [telefonun belge kimlikleri: biri yeter], "ad"}; kimlik boşsa telefon "ilandan kontrol edin" der
    boy               {"en_az", "en_cok" (cm), "cinsiyet": "ERKEK"/"KADIN"/None, "kilo": hesaplanamayan kilo şartı da var}
                      (elle yazılır; Mac kendiliğinden üretmez: kod dilini anlayan sürüm boy-kilo tablosunu kendisi kiloyu da
                      hesaplayarak okuyor, kod onu "Kilo şartı var" uyarısına düşürürdü. 2026-12-19'da ölçüldü.)
    ogrenci_olamaz    (elle yazılır; Mac kendiliğinden üretmez)
    kontrol           Mac'in koda dökemediği şart: o kadroda kimse "Tam Uygun" olmaz, "İlandan kontrol edin: <metin>"
  Telefonun bilmediği bir "tur" de "kontrol" sayılır: ileride yeni tür eklemek güncelleme istemez.

Kural: Mac bir türü ancak o kadrodaki O TÜRDEN BÜTÜN cümleleri koda dökebildiyse üstlenir; bir cümleyi çözemezse o türe
dokunmaz, telefon bugünkü gibi kendi okur (kapı da onu ayrıca dener). Elle düzeltme: kadroya "kod_el" (eklenecek şartlar) ve
"kodlu_el" (üstlenilecek türler; şartsız üstlenilen tür telefonun yanlış gördüğü şartı kaldırır) yazılır, her turda korunur.

Bu dosya yalnızca kuraldır: okumayı okur, kodları döndürür. Yayına bağlanması sozluk.translate içindedir (KOD anahtarı)."""
import re

import kalip
import kapi
import sozluk

KOD = False  # telefon tarafı (uygulama güncellemesi) doğrulanıp kullanıcıya söylenmeden kodlar yayımlanmaz
# Üst öğrenim kodu (2026-12-25, kalip.py 13. kural): KOD'dan bağımsız yazılır. Kod dilini tanıyan bütün sürümler (Android
# 1.4.9, iPhone 1.1.6 ve sonrası) bu tek türü koddan alır, satırın geri kalanını cümlelerden eskisi gibi okur. Kapatmak: False.
UST_OGRENIM = True
SURUM = 1
MAX_TEXT = 300

ILLER = ("Adana Adıyaman Afyonkarahisar Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman Bayburt Bilecik "
         "Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ Erzincan Erzurum Eskişehir "
         "Gaziantep Giresun Gümüşhane Hakkâri Hatay Iğdır Isparta İstanbul İzmir Kahramanmaraş Karabük Karaman Kars Kastamonu Kayseri "
         "Kilis Kırıkkale Kırklareli Kırşehir Kocaeli Konya Kütahya Malatya Manisa Mardin Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye "
         "Rize Sakarya Samsun Siirt Sinop Sivas Şanlıurfa Şırnak Tekirdağ Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak").split()
OTHER_NAMES = {"Afyon": "Afyonkarahisar", "Hakkari": "Hakkâri", "Urfa": "Şanlıurfa", "Maraş": "Kahramanmaraş", "Antep": "Gaziantep", "İçel": "Mersin"}
UP = str.maketrans("abcçdefgğhıijklmnoöprsştuüvyzâîû", "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZÂÎÛ")

TERCIH = re.compile(r"tercih\s+(?:sebeb|neden)|tercihen|avantaj")
# Kendi başına şart olmayan genel söz: "Pozisyon için istenen sürücü belgesi, sertifika gibi belgelere son gün itibarıyla sahip
# olmak", "Genel ve özel şartların (eğitim, sertifika, ehliyet vb.) sağlanıyor olması gerekir" (2026-12-19: bunlardan ehliyet
# şartı çıkmış, şartı tutan aday 25 kadroda "Kısmen"e düşmüştü).
GENERIC = re.compile(r"(?:istenen|istenilen|aranan|aranılan|belirtilen|gereken|gerekli|söz\s+konusu)\s+(?:[^\s.;]+\s+){0,4}?(?:belge|sertifika|nitelik|şart)|"
                     r"gibi\s+belge|genel\s+ve\s+özel\s+şart")
ILCE = re.compile(r"((?:[A-ZÇĞİÖŞÜ][\wçğıöşüâîû]+\s+){1,2})[İi]lçe(?:si|sinde|sinin|sine)?\b")
# "… kimlik kartına sahip olmak (silahlı … kartına sahip olanlar da başvurabilir)": adı geçen belgelerden biri yeter
# (Sağlık Bakanlığı sürekli işçi, 2026-12-21: iki ayrı kod olunca silahsız kartı olana "silahlı olduğunu kontrol edin" deniyordu).
ALSO = re.compile(r"(?:olanlar|sahipler|edenler)\s*(?:da|de)\s+(?:başvur|müracaat|kabul)")
# Öğrenim cümlesi; belge sözü yalnızca parantez içinde ("… başarı belgesine sahip olanlar dahil"): belge şartı değildir.
MEZUN = re.compile(r"mezun")
# Başvuru şartı olmayan belge sözü (2026-12-21): işe göndermede öncelik belgesi (İzmir DSİ), adı verilmeyen "gerekli belgeler",
# yerleşim yeri belgesi, aşı kartı; işe başladıktan sonra alınacak belge. Yalnızca adı bilinen bir belge istenmiyorsa.
PAPER = re.compile(r"öncelik|yerleşim\s+yeri|aşı\s+kart|(?:istenen|istenilen|gerekli|aranan)\s+(?:diğer\s+)?belge|(?:şartlara|niteliklere)\s+ve\s+belge")
LATER = re.compile(r"işe\s+başla\w*\s+sonra")
HELD = re.compile(r"sahip|bulun|haiz")


def text(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT - 1].rstrip() + "…"


def provinces(sentence: str) -> list:
    """Cümlede adı geçen iller (özel ad olarak: baş harfi büyük ya da tümü büyük; "ordu", "ağrı", "aydın" sözcükleri il değildir)."""
    out = []
    for name, il in [(i, i) for i in ILLER] + list(OTHER_NAMES.items()):
        for form in (name, name.translate(UP)):
            if re.search(rf"(?<![\wçğıöşüÇĞİÖŞÜâîû]){re.escape(form)}(?![a-zçğıöşüâîûA-ZÇĞİÖŞÜ])", sentence) and il not in out:
                out.append(il)
    return sorted(out, key=ILLER.index)


def certificate_ids(sentence: str, certs: list) -> list:
    """Cümlenin andığı, telefonun adıyla tanıdığı belgeler (certs: telefon sözlüğünün "belgeler" listesi)."""
    l = kalip.lower(sentence)
    return [b["id"] for b in certs if isinstance(b, dict) and b.get("id") and any(isinstance(k, str) and k.strip() and kalip.lower(k) in l for k in b.get("anahtar") or [])]


def scope(result: dict) -> list:
    """Her kadronun cümleleri: kendi şartları ile genel şartların o kadroyu bağlayanları (kadro adı anan genel şart yalnızca
    andığı kadrolarındır)."""
    posts = [p for p in result.get("positions") or [] if isinstance(p, dict)]
    general = [s for s in result.get("general_conditions") or [] if isinstance(s, str) and s.strip()]
    named = {s: kalip.named_posts(s, posts) for s in general}
    out = []
    for i, p in enumerate(posts):
        own = [s for s in p.get("other_conditions") or [] if isinstance(s, str) and s.strip()]
        out.append((p, own, [s for s in general if not named[s] or i in named[s]]))
    return out


def row_codes(p: dict, own: list, general: list, certs: list, warning: str) -> tuple:
    """(kodlu, kod) bir kadro için."""
    taken, codes = [], []
    every = own + general
    low = [kalip.lower(s) for s in every]

    # ikamet: o türden her cümlede il adı okunabiliyorsa.
    res = [s for s in every if "ikamet" in kalip.lower(s) and not kalip.P_RES_NEG.search(kalip.lower(s)) and not kalip.P_RES_NOT.search(kalip.lower(s))
           and (kalip.RES_TAIL.search(kalip.lower(s)) or kalip.phone_residence(s))]
    if res and all(provinces(s) for s in res):
        taken.append("ikamet")
        for s in res:
            district = ILCE.search(s)
            codes.append({"tur": "ikamet", "iller": provinces(s), "ilce": text(district.group(0)) if district else None, "metin": text(s)})

    # üst öğrenim yasağı
    ban = [s for s in every if kalip.bars_higher(s)] or [s for s in every if kalip.P_UST.search(kalip.lower(s))]
    if ban:
        taken.append("ust_ogrenim_yok")
        codes.append({"tur": "ust_ogrenim_yok", "metin": text(ban[0])})

    # KPSS'siz kadro
    if not p.get("kpss_types") and p.get("min_score") is None:
        free = [s for s in every if kalip.KPSS_SAYS.search(kalip.lower(s)) or kalip.P_KPSS.search(kalip.lower(s))]
        if free:
            taken.append("kpss_yok")
            codes.append({"tur": "kpss_yok", "metin": text(free[0])})

    # belge: kadronun belge cümlelerinin hepsi ya evraktır ya da koda dökülmüştür. Telefonun bugün uyarı verdiği bir cümle
    # koda dökülemediyse tür üstlenilmez: kod, telefonun verdiği bir uyarıyı kendiliğinden kaldırmaz (2026-12-19: "… CCDP vb.
    # sertifikalarından birine sahip olmak" genel söz sayılıp düşmüş, kadronun sertifika uyarısı kaybolmuştu).
    keys = [kalip.lower(k) for b in certs if isinstance(b, dict) for k in b.get("anahtar") or [] if isinstance(k, str) and k.strip()]
    found, clear, schooling = [], True, False
    for s, l in zip(every, low):
        if l.strip() == kalip.lower(warning):
            continue
        ids = certificate_ids(s, certs)
        if (PAPER.search(l) and not ids and not kalip.DOC_CERT.search(l)) or (LATER.search(l) and not HELD.search(l)):
            schooling = True
            continue
        if not ids and not kalip.P_DOC_ROW.search(l) and not kalip.DOC_CERT.search(l):
            continue
        bare = re.sub(r"\([^()]*\)", " ", l)
        if not ids and MEZUN.search(bare) and not kalip.DOC_CERT.search(bare) and not kalip.P_DOC_ROW.search(bare):
            schooling = True  # öğrenim cümlesi: telefon belge sanmasın diye tür üstlenilir, kod yazılmaz
            continue
        entries = []
        if GENERIC.search(l):
            pass  # kendi başına şart değil
        elif ids == ["ehliyet"] and (p.get("license_classes") or not kapi.is_driving(s)):
            # Ehliyetin kendi alanı vardır (license_classes): alan doluysa ya da cümle gerçek bir ehliyet şartı değilse kod olmaz.
            if p.get("license_classes"):
                continue
        elif TERCIH.search(l) or kalip.P_DOC_SOME.search(l) or (not l.startswith("belge:") and kalip.P_DOC_REFUSE.search(bare)):
            if ids or kalip.DOC_CERT.search(l):
                clear = False  # koşullu ya da tercih: Mac üstlenmez
            continue
        elif ids:
            either = len(ids) > 1 and (re.search(r"(^|\s)(veya|ya da)(\s|$)", l) or ALSO.search(l))
            for group in ([ids] if either or len(ids) == 1 else [[x] for x in ids]):
                names = [b.get("ad") for b in certs if isinstance(b, dict) and b.get("id") in group]
                entries.append({"tur": "belge", "kimlik": group, "ad": text(" veya ".join(n for n in names if n)), "metin": text(s)})
        elif kalip.DOC_CERT.search(l) and not kalip.DOC_PAPER.search(l) and (l.startswith("belge:") or kalip.DOC_HOLD.search(l)):
            # Sahip olunacak, adını telefonun bilmediği sertifika (kapının "belge" tanımı).
            entries.append({"tur": "belge", "kimlik": [], "ad": text(re.sub(r"^\s*belge:\s*", "", s, flags=re.I)), "metin": text(s)})
        elif not (kalip.DOC_PAPER.search(l) or kalip.P_DOC_NOT.search(l) or kalip.P_DOC_PAPER.search(l) or kalip.P_DOC_KNOWN.search(l)):
            clear = False  # ne evrak ne de tanınan bir sertifika
            continue
        if entries:
            found += entries
        elif kalip.phone_warns_document(s, keys):
            clear = False
    if (found or schooling) and clear:
        taken.append("belge")
        codes += found

    # Aynı şart hem kadronun kendi cümlesinde hem genel şartlarda yazılıysa bir kez sayılır.
    once, seen = [], []
    for e in codes:
        k = {x: v for x, v in e.items() if x != "metin"}
        if k not in seen:
            seen.append(k)
            once.append(e)
    codes = once
    # Elle yazılanlar: her zaman eklenir.
    for e in p.get("kod_el") or []:
        if isinstance(e, dict) and isinstance(e.get("tur"), str) and e not in codes:
            codes.append(e)
    for k in p.get("kodlu_el") or []:
        if isinstance(k, str) and k not in taken:
            taken.append(k)
    return taken, codes


def codes(result: dict, certs: list, warning: str = None) -> list:
    """Okuma sonucunun her kadrosu için (kodlu, kod); okumaya dokunmaz."""
    warning = sozluk.BELGE_GERI if warning is None else warning
    return [row_codes(p, own, general, certs or [], warning) for p, own, general in scope(result)]


def coder(certs: list, warning: str = None):
    """Kapının (kapi.judge, kapi.looser) tek kadroluk denemeleri için kod yazıcı: f(tek kadroluk sonuç, okumanın bütün sonucu,
    kadronun sırası). Başka kadronun adını anan genel şart bu kadronun kodu olmaz (ad, okumanın bütün kadrolarına bakılarak
    çözülür). KOD anahtarına bakmaz: deneme içindir, hiçbir şey yayımlamaz."""
    warning = sozluk.BELGE_GERI if warning is None else warning

    def write(one: dict, full: dict, i: int) -> None:
        posts = [p for p in full.get("positions") or [] if isinstance(p, dict)]
        rows = [p for p in one.get("positions") or [] if isinstance(p, dict)]
        if not rows:
            return
        p = rows[0]
        own = [s for s in p.get("other_conditions") or [] if isinstance(s, str) and s.strip()]
        general = [s for s in one.get("general_conditions") or [] if isinstance(s, str) and s.strip()]
        general = [s for s in general if not kalip.named_posts(s, posts) or i in kalip.named_posts(s, posts)]
        taken, entries = row_codes(p, own, general, certs or [], warning)
        p.pop("kodlu", None)
        p.pop("kod", None)
        if taken or entries:
            p["kodlu"], p["kod"] = taken, entries
    return write


def with_level(p: dict, taken: list, entries: list, i: int = 0, witness=None) -> tuple:
    """(kodlu, kod) + üst öğrenim kodu: puan türü kadroyu üst mezuna kapatıyorsa (kalip.closed_to_higher), ikinci okuma da aynı şeyi
    söylüyorsa (kural.witness; i: kadronun sırası) ve o tür zaten üstlenilmemişse. Metni boştur: kural ilanın cümlesi değil, puan
    türünün düzeyidir."""
    if not UST_OGRENIM or "ust_ogrenim_yok" in taken or not witness or not kalip.closed_to_higher(p) or not witness.closed(i, p):
        return taken, entries
    return list(taken) + ["ust_ogrenim_yok"], list(entries) + [{"tur": "ust_ogrenim_yok", "metin": ""}]


def apply(result: dict, certs: list, warning: str = None, witness=None) -> int:
    """Kodları kadrolara yazar (kodu olmayan kadrodan eski kod silinir); kod taşıyan kadro sayısı. KOD kapalıyken yalnızca üst
    öğrenim kodu (with_level) yazılır, gerisi silinir."""
    posts = [(i, p) for i, p in enumerate(result.get("positions") or []) if isinstance(p, dict)]
    out = codes(result, certs, warning) if KOD else [([], [])] * len(posts)
    n = 0
    for (i, p), (taken, entries) in zip(posts, out):
        p.pop("kodlu", None)
        p.pop("kod", None)
        taken, entries = with_level(p, taken, entries, i, witness)
        if taken or entries:
            p["kodlu"], p["kod"] = taken, entries
            n += 1
    return n


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path
    # Elle: python yapay_zeka/kod.py [klasör]: klasördeki (verilmezse ai/ilan) okumaların kodlarını yazdırır, hiçbir şey yazmaz.
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "ai" / "ilan"
    vocab = json.loads(sozluk.VOCAB_FILE.read_text(encoding="utf-8")).get("belgeler") or []
    rows = coded = 0
    count = {}
    for f in sorted(folder.glob("*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        r = rec.get("result") if isinstance(rec, dict) else None
        if not isinstance(r, dict) or r.get("academic"):
            continue
        for (taken, entries), p in zip(codes(r, vocab), [p for p in r.get("positions") or [] if isinstance(p, dict)]):
            rows += 1
            coded += bool(taken or entries)
            for e in entries:
                count[e["tur"]] = count.get(e["tur"], 0) + 1
            if "--goster" in sys.argv and entries:
                print(f.stem, "|", str(p.get("title"))[:40], "|", taken, "|", json.dumps(entries, ensure_ascii=False)[:400])
    print(f"Kod: {rows} kadro, {coded} kadroda kod var; türler: {count}")
