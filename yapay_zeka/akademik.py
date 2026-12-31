# -*- coding: utf-8 -*-
"""Akademik kadro okuması (2026-12-19, kullanıcı: "akademi de aynı şekilde okunacak, Mac gönderecek normal ilanlar gibi").

Bugün üniversitelerin öğretim üyesi / öğretim görevlisi / araştırma görevlisi ilanlarını Mac okumuyor (okuyucu.SKIP_ACADEMIC);
telefon kadro tablosunu PDF metninden kendisi kesiyor (AcademicRows.kt) ve çoğu düzende kesemiyor. Bu dosya o ilanları Mac'te
kendi talimatı ve şemasıyla okur. Sözleşme: inceleme/akademik-mac-okuma-2026-12-19/SOZLESME.md (Android deposunda).

Mağazadaki eski uygulamalar HİÇBİR ŞEY fark etmez:
  - Okuma ai/ilan/<kimlik>.json'a yeni bir üst düzey alanla ("akademik") yazılır; "result" bugünkü gibi academic: true ve boş
    positions taşır. Eski telefonlar bilmedikleri alanı yok sayar ve academic: true okumayı hiç kullanmaz (AiReading.merge /
    alone ilk satırda döner).
  - Yalnızca bu okumayla var olan dosya ("akademik_yalniz": true) ai/liste.json'a girmez (okuyucu.published_at): eski
    telefonlar dosyayı hiç indirmez. ai/portal.json'daki "ai" durumu bugünkü gibi "okunmayacak" kalır; akademik okumanın
    durumu ayrı bir alanda ("akademik") yazar, liste de ayrı bir dosyadadır (ai/akademik.json). Yeni telefonlar (2. aşama)
    bu ikisini okur.
  - Normal okuması olan (başlığı akademik görünmeyen, Claude'un academic: true dediği) ilanda dosyanın "result"ı ve read_at'i
    hiç değişmez; yalnızca "akademik" alanı eklenir.

AKADEMIK = False iken okuyucunun yazdığı her dosya bugünküyle bayt bayt aynıdır (test_akademik.Kanca.test_off_nothing_academic_happens;
canlı ai/'ın kopyasında eski ve yeni okuyucuyla prova: inceleme/akademik-mac-okuma-2026-12-19/SOZLESME.md, 4. madde). True olunca başlığı akademik olan ilanlar ve okuması academic: true olanlar bu kiple, ayrı bir toplu işte, aynı model ve
aynı düşünme payıyla, okuyucunun çalıştırma başına sınırı (MAX_PER_RUN) ve aylık harcama sınırı içinde okunur.

Bu dosya okuyucu.py'yi içe aktarmaz (okuyucu bunu aktarır); okuyucunun işlevleri yalnızca işlevlerin içinde kullanılır."""
import base64
import copy
import hashlib
import json
import re

import kredi
import sira

AKADEMIK = True   # 2026-12-19 22:55 açıldı (kullanıcı: "100 dolar kolay kolay bitmez"); kapatmak: False
SURUM = 1         # "akademik" alanının biçimi; telefonlar bilmedikleri büyük sürümü kullanmaz
# Talimat sürümü: büyüyünce akademik okumalar bir kez daha okunur (çalıştırmada en çok MAX_PER_RUN; yeni okuma gelene kadar
# eskisi yayında kalır). 2 (2026-12-20): satıra "study" (8a. kural): Kafkas 9cb537ef 5. satır "doktora yapıyor olmak"
# diyordu, telefon tezli yüksek lisans öğrencisine %100 Tam Uygun dedi.
TALIMAT = 2
MAX_PER_RUN = 15  # bir çalıştırmada en çok bu kadar akademik ilan (okuyucu.MAX_PER_RUN'ın kalanından)
MAX_ATTEMPTS = 4
MAX_CUTS = 2
INDEX = "akademik.json"  # ai/akademik.json: {"schema": 1, "ilanlar": {kimlik: akademik.read_at}}

RANKS = ["PROFESOR", "DOCENT", "DR_OGR_UYESI", "OGRETIM_UYESI", "OGRETIM_GOREVLISI", "ARASTIRMA_GOREVLISI", "OGRETIM_ELEMANI"]
DEGREES = ["LISANS", "TEZLI_YUKSEK_LISANS", "DOKTORA", "DOCENTLIK", ""]
ALES_TYPES = ["SAYISAL", "SOZEL", "ESIT_AGIRLIK"]
STUDIES = ["YL", "DOKTORA"]  # satırın kabul ettiği şu anki öğrenim: tezli yüksek lisans; doktora / bütünleşik doktora / sanatta yeterlik

SYSTEM = """You read Turkish university announcements for academic staff (öğretim üyesi, öğretim görevlisi, araştırma görevlisi, öğretim elemanı alım ilanları) from kamuilan.sbb.gov.tr and extract every post row, exactly as the document states it, for an app that checks whether a candidate fits each post. Candidates rely on this, so completeness and accuracy matter more than anything.

Rules:
1. Read every page and every table completely. A table may continue over several pages; a header repeated on a new page is not a row. Scanned pages must be read too.
2. One entry in rows per row of the post table (or per post the text lists when there is no table). Never merge two rows and never drop one. A merged cell (a faculty or bölüm spanning several rows) applies to every row it spans.
3. rank: the post's title: PROFESOR (Profesör, Prof. Dr.), DOCENT (Doçent, Doç. Dr.), DR_OGR_UYESI (Doktor Öğretim Üyesi, Dr. Öğr. Üyesi), OGRETIM_GOREVLISI (Öğretim Görevlisi, Öğr. Gör., also "uygulamalı birim öğretim elemanı" taught posts), ARASTIRMA_GOREVLISI (Araştırma Görevlisi, Arş. Gör.). OGRETIM_UYESI only when the row says öğretim üyesi without saying which of the three; OGRETIM_ELEMANI only when the row says öğretim elemanı without saying which. rank_text: the title as written in the row.
4. faculty: the row's fakülte, yüksekokul, meslek yüksekokulu, enstitü, konservatuvar or rektörlük unit as written; department: its bölüm or program; division: its anabilim dalı, bilim dalı, ana sanat dalı or sanat dalı. An empty string when the row has none. no: the row's number or code as written ("1", "ÖÜ26.03.003"); else an empty string.
5. count: the number of posts of the row (kadro adedi) as an integer; 1 when the row is one post and states no number. grade: the kadro derecesi as written ("1", "3"), else an empty string.
6. conditions: the row's own condition text (açıklama, nitelikler, özel şartlar) copied word for word, including its line breaks as spaces. Never shorten, summarize or translate it. An empty string when the row has none. Never put the announcement's general conditions here.
7. fields: the fields the candidate's own degrees must be in, as the row names them: the bölüm, program, anabilim dalı or alan of the lisans, yüksek lisans, doktora, tıpta uzmanlık, sanatta yeterlik or doçentlik the row asks for or that the candidate must be studying in ("Endüstri Mühendisliği", "Makine Mühendisliği", "Diş Hekimliği Fakültesi"). One per item, as written, without "alanında", "lisans mezunu olmak" or "doktora yapmış olmak". Never research topics, thesis titles, techniques or subjects to have worked on or published about ("… konularında çalışmalar yapmış olmak", "… üzerine çalışmaları olmak"): those stay only in conditions. Empty when the row names no such field.
8. degree: the lowest degree the row itself or the general part asks for this row: LISANS, TEZLI_YUKSEK_LISANS (tezli yüksek lisans mezunu), DOKTORA (doktora, tıpta uzmanlık, sanatta yeterlik), DOCENTLIK (doçent unvanı); an empty string when the document does not say. A student status ("tezli yüksek lisans öğrencisi olmak") is not a degree: it stays in conditions.
8a. study: the levels the row itself requires the candidate to be studying at now ("… yapıyor olmak", "… öğrencisi olmak", "… eğitimine devam ediyor olmak"): YL for a tezli yüksek lisans student, DOKTORA for a doktora, bütünleşik doktora or sanatta yeterlik student; both when the row accepts either or says lisansüstü öğrencisi without the level. Only a requirement counts, not a tercih sebebi. Examples: "Fizik alanında doktora yapıyor olmak" → ["DOKTORA"]; "Tarih alanında yüksek lisans yapıyor olmak" → ["YL"]; "İktisat Anabilim Dalında tezli yüksek lisans veya doktora öğrencisi olmak" → ["YL", "DOKTORA"]; "Fizik alanında yüksek lisans mezunu olmak" or "doktorasını Fizik alanında yapmış olmak" (completed degrees, they go in degree) → []. Empty when the row says nothing about current study.
9. ales_types: the ALES score types asked for the row (SAYISAL, SOZEL, ESIT_AGIRLIK), from the row or from the general part; empty when none is named. ales_min: the lowest ALES score asked for the row (the row's own when it states one, else the general part's, usually 70); 0 when no ALES score is asked (öğretim üyesi posts) or none is stated.
10. language_min: the lowest foreign language score (YDS, YÖKDİL or equivalent) asked for the row, the row's own when it states one, else the general part's; 0 when none is stated or it is not asked.
11. foreign_language_post: true only when the post teaches in or about a foreign language: the document says the language of instruction is a foreign language ("%100 İngilizce", "yabancı dille eğitim"), the unit is a Yabancı Diller Yüksekokulu or a hazırlık program, or the field is a foreign language or its literature, translation or teaching (İngiliz Dili ve Edebiyatı, Mütercim ve Tercümanlık, İngilizce Öğretmenliği). Else false.
12. vocational: true when the row's unit is a meslek yüksekokulu (MYO); else false.
13. age_limit and age_rule: the upper age limit stated for the row or in the general part and its exact wording ("35 yaşını doldurmamış olmak"); 0 and an empty string when none is stated. Never add the regulation's limit when the document does not write it.
14. declared_total: the total number of posts the announcement states, or the sum the title gives; 0 when none.
15. apply_start, apply_end: the application dates as YYYY-MM-DD; apply_end_hour: the closing hour of the last day as HH:MM. pre_eval_date (ön değerlendirme sonuç açıklama), exam_date (giriş sınavı), result_date (sonuç açıklama): YYYY-MM-DD when the document writes the day. An empty string for every one the document does not write; when it says only "15 gün içinde" without a date, leave the date empty and say so in notes. Never guess a year.
16. apply_method: how to apply, as a short Turkish phrase ("Şahsen veya posta yoluyla", "https://basvuru.atu.edu.tr adresinden elektronik ortamda"); apply_where: the office, address or web address the document names for applications. Empty strings when not stated.
17. general_conditions: every condition the announcement sets for all its posts or for all posts of one rank in its general part (657/48, ALES and language minimums, the student status of research assistants, 2547 md. 50/d or 33/a, doçentlik or doctorate rules, foreign diploma equivalence), each as one short Turkish sentence that states the requirement itself, naming the rank when it holds for one rank only. Not application paperwork, not the exam procedure.
18. application_rules: rules that can cost the application if missed, each as one short Turkish sentence: only one post may be applied to, documents to be delivered in person, applications by post or in person not accepted, a deadline for a USB or printed file. Empty when none.
19. Never invent a value the document does not give. When the document holds no post rows (a cancellation, a result list, a correction without a table), return no rows and say so in notes. Put any doubt, in short Turkish, in notes."""


def _strict(properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


# Hiçbir alan null alamaz (API'nin birleşik tür sınırı, bkz. okuyucu.EXPERIENCE): yokluk "", 0 ya da boş liste ile yazılır.
ROW = _strict({
    "no": {"type": "string"},
    "rank": {"type": "string", "enum": RANKS},
    "rank_text": {"type": "string"},
    "faculty": {"type": "string"},
    "department": {"type": "string"},
    "division": {"type": "string"},
    "count": {"type": "integer"},
    "grade": {"type": "string"},
    "conditions": {"type": "string"},
    "fields": {"type": "array", "items": {"type": "string"}},
    "degree": {"type": "string", "enum": DEGREES},
    "study": {"type": "array", "items": {"type": "string", "enum": STUDIES}},
    "ales_types": {"type": "array", "items": {"type": "string", "enum": ALES_TYPES}},
    "ales_min": {"type": "integer"},
    "language_min": {"type": "integer"},
    "foreign_language_post": {"type": "boolean"},
    "vocational": {"type": "boolean"},
    "age_limit": {"type": "integer"},
    "age_rule": {"type": "string"},
})

SCHEMA = _strict({
    "declared_total": {"type": "integer"},
    "apply_start": {"type": "string"},
    "apply_end": {"type": "string"},
    "apply_end_hour": {"type": "string"},
    "pre_eval_date": {"type": "string"},
    "exam_date": {"type": "string"},
    "result_date": {"type": "string"},
    "apply_method": {"type": "string"},
    "apply_where": {"type": "string"},
    "general_conditions": {"type": "array", "items": {"type": "string"}},
    "application_rules": {"type": "array", "items": {"type": "string"}},
    "rows": {"type": "array", "items": ROW},
    "notes": {"type": "string"},
})

ROW_TEXT = ("no", "rank_text", "faculty", "department", "division", "grade", "conditions", "age_rule")
DATES = ("apply_start", "apply_end", "pre_eval_date", "exam_date", "result_date")
CANARY_TEXT = ("Kurum: DENEME ÜNİVERSİTESİ\nİlan başlığı: 1 ARAŞTIRMA GÖREVLİSİ ALACAK\n"
               "İlan metni: Mühendislik Fakültesi Bilgisayar Mühendisliği Bölümü, Bilgisayar Bilimleri Anabilim Dalı, Araştırma"
               " Görevlisi, 1 kadro, 5. derece. Bilgisayar Mühendisliği lisans mezunu olmak, ALES sayısal puan türünden en az 70"
               " almış olmak. Başvurular 15-29 Aralık 2026.\nBu ilanı oku ve bütün kadro satırlarını şemaya göre çıkar.")


# ---------------------------------------------------------------- istek

def request_params(pdf: bytes, institution: str, title: str, cut: int = 0) -> dict:
    """Okuyucunun request_params'ı gibi: aynı model, aynı yanıt sınırı, düşünme payı ayarı yok (azaltılmaz); yalnızca talimat
    ve şema bu kibin. cut: yanıt kaç kez sınırda kesildi (kesilende genel şartlar satırlarda tekrarlanmaz)."""
    import okuyucu
    ask = "Bu akademik kadro ilanını oku ve kadro tablosunun bütün satırlarını şemaya göre çıkar."
    if cut:
        ask += (" Bu ilanın önceki okuması yanıt sınırında kesildi. Yanıtı kısa tut: notes en çok iki kısa cümle olsun. Hiçbir"
                " satırı atlama, satırların conditions metnini kısaltma.")
    content = [{"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.standard_b64encode(pdf).decode("ascii")}},
               {"type": "text", "text": f"Kurum: {institution}\nİlan başlığı: {title}\n{ask}"}]
    return {
        "model": okuyucu.MODEL,
        "max_tokens": 128000,
        "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": content}],
    }


def config_key() -> str:
    import okuyucu
    return hashlib.sha1(json.dumps([okuyucu.MODEL, SYSTEM, SCHEMA], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def canary(client, state: dict):
    """Akademik talimat ve şemayla küçük bir doğrudan istek (okuyucu.canary gibi). Okunursa None, okunamazsa nedeni."""
    import okuyucu
    p = request_params(b"", "DENEME ÜNİVERSİTESİ", "1 ARAŞTIRMA GÖREVLİSİ ALACAK")
    p["max_tokens"] = 4000
    p["messages"] = [{"role": "user", "content": [{"type": "text", "text": CANARY_TEXT}]}]
    try:
        msg = client.messages.create(**p)
    except Exception as e:  # noqa: BLE001
        return okuyucu.clean(f"{type(e).__name__}: {e}")
    m = okuyucu.month()
    state["spent"][m] = round(state["spent"].get(m, 0.0) + okuyucu.cost_of(msg.usage) / okuyucu.BATCH_DISCOUNT, 4)
    try:
        r = json.loads(next(x.text for x in msg.content if x.type == "text"))
    except (StopIteration, ValueError) as e:
        return okuyucu.clean(f"akademik deneme yanıtı bozuk ({msg.stop_reason}): {e}")
    clean, _, fatal = check(r)
    return fatal or (None if clean["rows"] else "akademik deneme ilanında satır bulunamadı")


# ---------------------------------------------------------------- denetim

def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def _str(v) -> str:
    return re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""


def _strs(v) -> list:
    return [s for s in dict.fromkeys(_str(x) for x in v or [] if isinstance(x, str)) if s] if isinstance(v, list) else []


# Türkçe öğreten birim (Türkçe Hazırlık, TÖMER) yabancı dil kadrosu değildir: yönetmeliğin (md. 6/4) 85 puanı ona uygulanmaz (Gebze c335497d).
TURKISH = re.compile(r"t[üÜ]rk[çÇ]e\s+(?:haz[ıI]rl[ıI]k|[öÖ][ğĞ]ret[iİ]m)|t[öÖ]mer", re.I)
TITLE_COUNT = re.compile(r"(?<!\d)(\d{1,3})\s+(?:ADET\s+)?(?:UYGULAMALI\s+B[İI]R[İI]M\s+)?(?:ÖĞRET[İI]M|ARAŞTIRMA|AKADEM[İI]K)", re.I)


def grades_as_counts(rows: list, declared: int) -> int:
    """Adet sütunu olmayan tabloda derece sütunu kadro sayısı sanılabiliyor (Muğla Sıtkı Koçman f8d25a22, 30 Aralık 2026: 78 kadro 141
    okundu). Satır sayısı açıklanan toplama eşit, sayıların toplamı ondan büyük, birden büyük sayılar satırların beşte birinden çok ve
    hepsinin derecesi boşsa o rakamlar derecedir: her satır bir kadro olur. Tablo gerçekten adet yazıyorsa (Recep Tayyip Erdoğan
    f144415d: derecesi dolu iki satır 2'şer kişilik) dokunulmaz. Düzeltilen satır sayısı."""
    many = [r for r in rows if r["count"] > 1]
    if declared != len(rows) or len(many) * 5 < len(rows) or not many or any(r["grade"] or r["count"] > 8 for r in many):
        return 0
    todo = [r for r in rows if not r["grade"]]
    for r in todo:
        r["grade"], r["count"] = str(r["count"]), 1
    return len(todo)


def check(result, title: str = "") -> tuple:
    """Modelin yanıtı: (temiz okuma, uyarılar, ölümcül hata ya da None). Ölümcül: nesne değil, rows liste değil, bir satırın
    unvanı kapalı listede değil, satır da not da yok. Uyarılar (Türkçe) okumayla yayımlanır, okumayı durdurmaz: açıklanan ya da
    başlıktaki toplam satırların toplamını tutmuyor, gün geçersiz, puan aralık dışında (0'a çekilir), satır sayısı 1'den küçük."""
    import okuyucu
    if not isinstance(result, dict) or not isinstance(result.get("rows"), list):
        return None, [], "şemaya uymayan yanıt"
    problems, rows = [], []
    for i, r in enumerate(result["rows"], 1):
        if not isinstance(r, dict) or r.get("rank") not in RANKS:
            return None, [], f"{i}. satırın unvanı okunamadı"
        row = {k: _str(r.get(k)) for k in ROW_TEXT}
        row["rank"] = r["rank"]
        row["count"] = _int(r.get("count"))
        if row["count"] < 1:
            problems.append(f"{i}. satırın kadro sayısı yok; 1 sayıldı")
            row["count"] = 1
        row["fields"] = _strs(r.get("fields"))
        row["degree"] = r.get("degree") if r.get("degree") in DEGREES else ""
        given = r.get("study") if isinstance(r.get("study"), list) else []
        row["study"] = [s for s in STUDIES if s in given]  # bilinmeyen atılır, tekrarlar teke iner, sıra YL, DOKTORA; yoksa []
        row["ales_types"] = [t for t in dict.fromkeys(r.get("ales_types") or []) if t in ALES_TYPES]
        for k, lo in (("ales_min", 50), ("language_min", 30)):
            v = _int(r.get(k))
            if v and not lo <= v <= 100:
                problems.append(f"{i}. satırda {k} {v} geçersiz; 0 yazıldı")
                v = 0
            row[k] = v
        row["foreign_language_post"] = r.get("foreign_language_post") is True and not TURKISH.search(f"{row['faculty']} {row['department']} {row['division']}")
        row["vocational"] = r.get("vocational") is True
        age = _int(r.get("age_limit"))
        row["age_limit"] = age if 18 <= age <= 70 else 0
        rows.append({k: row[k] for k in ROW["properties"]})
    out = {"declared_total": max(_int(result.get("declared_total")), 0)}
    for k in DATES:
        v = _str(result.get(k))
        out[k] = okuyucu.day(v) or ""
        if v and not out[k]:
            problems.append(f"{k} gün değil ({v[:20]}); boş yazıldı")
    out["apply_end_hour"] = okuyucu.hour(result.get("apply_end_hour")) or ""
    out["apply_method"], out["apply_where"] = _str(result.get("apply_method")), _str(result.get("apply_where"))
    out["general_conditions"], out["application_rules"] = _strs(result.get("general_conditions")), _strs(result.get("application_rules"))
    out["rows"], out["notes"] = rows, _str(result.get("notes"))
    if not rows and not out["notes"]:
        return None, [], "satır da not da yok"
    m = TITLE_COUNT.search(title or "")
    fixed = grades_as_counts(rows, out["declared_total"] or (int(m[1]) if m else 0))
    if fixed:
        problems.append(f"derece sütunu kadro sayısı sanılmış; {fixed} satırda sayı 1, derece ilandaki rakam yapıldı")
    total = sum(r["count"] for r in rows)
    if rows and out["declared_total"] and out["declared_total"] != total:
        problems.append(f"açıklanan toplam {out['declared_total']}, satırların toplamı {total}")
    if rows and m and int(m[1]) != total and int(m[1]) != out["declared_total"]:
        problems.append(f"başlıktaki sayı {m[1]}, satırların toplamı {total}")
    if out["apply_start"] and out["apply_end"] and out["apply_start"] > out["apply_end"]:
        problems.append("başvuru başlangıcı bitişinden sonra")
    seen = set()
    for i, r in enumerate(rows, 1):
        key = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if key in seen:
            problems.append(f"{i}. satır bir önceki satırla birebir aynı")
        seen.add(key)
    return {k: out[k] for k in SCHEMA["properties"]}, problems, None


# ---------------------------------------------------------------- kayıt

def record(lid: str, meta: dict, clean: dict, problems: list, model: str, old, now: str) -> dict:
    """Yazılacak dosya. Normal okuması olan ilanda ([old], korunmayan) o kayıt AYNEN kalır, yalnızca "akademik" eklenir; yoksa
    bugünkü akademik okuma biçiminde (academic: true, boş positions) yeni bir kayıt, "akademik_yalniz": true ile (ai/liste.json'a
    girmez: okuyucu.published_at)."""
    import okuyucu
    ak = dict(clean, surum=SURUM, talimat=TALIMAT, read_at=now, model=model, uyarilar=list(problems))
    if isinstance(old, dict) and isinstance(old.get("result"), dict) and not old.get("akademik_yalniz"):
        out = copy.deepcopy(old)
        out.pop("duzeltme", None)       # eski satırların asılları (duzeltme.undone): yeni okumanın satırlarına yazılmaz
        out.pop("ikiz", None)           # ayrılan satırlar (ikiz.undone) da öyle
        out["akademik"] = ak
        return out
    return {
        "schema": okuyucu.SCHEMA_VERSION, "id": lid, "institution": meta.get("institution", ""), "title": meta.get("title", ""),
        "range": meta.get("range", ""), "read_at": now, "model": model,
        "result": {
            "declared_total": clean["declared_total"] or None, "academic": True, "kpss_year": None,
            "apply_start": clean["apply_start"] or None, "apply_end": clean["apply_end"] or None,
            "apply_end_hour": clean["apply_end_hour"] or None, "positions": [], "general_conditions": [],
            "notes": "Akademik kadro ilanı: satırlar \"akademik\" alanında.",
        },
        "reading": okuyucu.READING_VERSION, "akademik": ak, "akademik_yalniz": True,
    }


# ---------------------------------------------------------------- hangi ilan

def is_academic(l: dict, rec) -> bool:
    """Başlığı akademik (okuyucu.ACADEMIC) ya da okuması academic: true olan ilan."""
    import okuyucu
    r = rec.get("result") if isinstance(rec, dict) else None
    return bool(okuyucu.ACADEMIC.search(l.get("title") or "")) or (isinstance(r, dict) and r.get("academic") is True)


def due(l: dict, rec, state: dict) -> bool:
    """Bu çalıştırmada akademik kiple okunacak mı: anahtar açık; akademik ilan; okuması korunmuyor; akademik okuması yok ya da
    eski talimatla; denemesi ve kesilmesi tükenmemiş; bekleyen bir akademik toplu işte değil. Başlığı akademik görünmeyen ilan
    önce normal okunur (academic: true diyen okumasıyla sonraki çalıştırmada buraya gelir)."""
    if not AKADEMIK or not is_academic(l, rec):
        return False
    if isinstance(rec, dict) and (rec.get("korunsun") or rec.get("asil_ilan") or rec.get("osym_round")):
        return False
    ak = rec.get("akademik") if isinstance(rec, dict) else None
    if isinstance(ak, dict) and ak.get("talimat", 0) >= TALIMAT:
        return False
    meta = state.get("listings", {}).get(l["id"], {})
    if meta.get("ak_deneme", 0) >= MAX_ATTEMPTS or meta.get("ak_kesildi", 0) >= MAX_CUTS:
        return False
    return not any(l["id"] in p.get("ids", []) for p in state.get("pending", []) if p.get("kip") == "akademik")


def key(lid: str) -> str:
    """Yedek modelin okuyamadığı ilanın anahtarı (sira.unable): akademik okuma normal okumadan ayrı sayılır."""
    return f"ak:{lid}"


def submit(client, state: dict, listings: list, dry: bool, room: int, skip=()) -> int:
    """Akademik kiple okunacak ilanlar ayrı bir toplu işte ("kip": "akademik"). room: okuyucunun bu çalıştırmada kalan yeri.
    skip: normal okumaya giden kimlikler. Aylık sınır dolduysa bir şey gönderilmez. Gönderilen (kuru: aday) ilan sayısı."""
    import okuyucu
    if not AKADEMIK or room <= 0:
        return 0
    todo = [l for l in listings if l["id"] not in skip and due(l, okuyucu.stored(l["id"]), state)]
    may = kredi.first_readings(state)      # yenilenene kadar para önce memur ve İŞKUR ilanlarının
    if len(todo) > may:
        print(f"{len(todo) - may:.0f} üniversite ilanının ilk okuması bekliyor (kredi)")
    todo = todo[:int(min(room, MAX_PER_RUN, may))]
    if not todo:
        return 0
    spent = state["spent"].get(okuyucu.month(), 0.0)
    if spent >= okuyucu.MONTHLY_LIMIT_USD:
        print(f"Bu ayın sınırı doldu ({spent:.2f} $): akademik ilan gönderilmedi")
        return 0
    if dry:
        for l in todo:
            print(f"  akademik aday: {l['id']} | {l['institution']} | {l['title']} | {l['range']}")
        print(f"Kuru çalıştırma: {len(todo)} akademik ilan aday")
        return len(todo)
    if state.get("akademik_config") != config_key():
        err = canary(client, state)
        if err:
            print(f"Akademik okuma ayarıyla deneme isteği okunamadı, akademik toplu iş gönderilmedi: {err}")
            return 0
        state["akademik_config"] = config_key()
        print("Akademik okuma ayarı denendi: çalışıyor")
    o = okuyucu.opener()
    o.open(okuyucu.BASE, timeout=60).read()
    requests = []
    for l in todo:
        meta = state["listings"].setdefault(l["id"], {})
        back = sira.recent(meta)  # gönderilmişken tıkanan sıradan alındı: indirilemezse hakkı yanmaz
        try:
            pdf = o.open(okuyucu.BASE + l["href"], timeout=120).read()
        except Exception as e:  # noqa: BLE001 - bir ilanın hatası ötekileri durdurmaz
            if not back:
                meta["ak_deneme"] = meta.get("ak_deneme", 0) + 1
            print(f"İndirilemedi (akademik): {l['institution']} - {type(e).__name__}")
            continue
        if b"%PDF" not in pdf[:1024] or len(pdf) > okuyucu.MAX_PDF_BYTES:
            if not back:
                meta["ak_deneme"] = meta.get("ak_deneme", 0) + 1
            print(f"PDF değil ya da çok büyük (akademik): {l['institution']} - {l['title']}")
            continue
        meta.update({"institution": l["institution"], "title": l["title"], "range": l["range"], "seen": okuyucu.today()})
        requests.append({"custom_id": l["id"], "params": request_params(pdf, l["institution"], l["title"], meta.get("ak_kesildi", 0))})
        okuyucu.time.sleep(1.5)
    if not requests:
        return 0

    def sent(p: dict) -> None:
        state["pending"].append({**p, "kip": "akademik"})
        okuyucu.save_state(state)
        print(f"Akademik toplu iş gönderildi: {len(p['ids'])} ilan" + (f" (yedek sıra: {p['model']})" if p["model"] != okuyucu.MODEL else ""))

    sira.send(client, state, okuyucu.QUEUES, requests, okuyucu.for_queue, sent, key)
    return len(requests)


def take_results(client, state: dict, p: dict) -> tuple:
    """Akademik toplu işin sonuçları (okuyucu.take_results gibi, yarıda kalınca kaldığı yerden). Hakları kendi sayaçlarındadır
    (ak_deneme, ak_kesildi): okuyucunun deneme isteği akademik şemayı sınamaz, bu yüzden başarısızlar okuyucuya bildirilmez.
    (yazılan, cevaplanan, [])."""
    import okuyucu
    done = set(p.get("toplanan", []))
    got, answered = 0, p.get("cevaplanan", 0)
    try:
        for r in client.messages.batches.results(p["batch"]):
            lid = r.custom_id
            if lid in done:
                continue
            done.add(lid)
            p.setdefault("toplanan", []).append(lid)
            meta = state["listings"].setdefault(lid, {})
            spare = lambda kind="": sira.unable(state, p, lid, okuyucu.QUEUES, key(lid), kind)  # noqa: B023,E731 - yalnız bu turda çağrılır
            if r.result.type in sira.UNSENT:
                sira.returned(state, p, lid, okuyucu.QUEUES, r.result.type)
                print(f"Modele gitmeden döndü ({r.result.type}), yeniden gönderilecek (akademik): {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            cost = 0.0
            if r.result.type == "succeeded":
                answered += 1
                m = okuyucu.month()
                cost = okuyucu.cost_of(r.result.message.usage)
                state["spent"][m] = round(state["spent"].get(m, 0.0) + cost, 4)
            ok = r.result.type == "succeeded" and r.result.message.stop_reason not in okuyucu.UNUSABLE
            if not ok:
                kind, why = okuyucu.result_error(r)
                if (r.result.type == "succeeded" or kind not in okuyucu.TRANSIENT) and not spare(kind):
                    meta["ak_deneme"] = meta.get("ak_deneme", 0) + 1
                    if r.result.type == "succeeded" and r.result.message.stop_reason == "max_tokens":
                        meta["ak_kesildi"] = meta.get("ak_kesildi", 0) + 1
                print(f"Akademik okunamadı ({kind}{': ' + why if why else ''}): {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            try:
                raw = json.loads(okuyucu.text_of(r.result.message))
            except ValueError as e:
                if not spare():
                    meta["ak_deneme"] = meta.get("ak_deneme", 0) + 1
                print(f"Akademik okunamadı (yanıt bozuk: {e}): {meta.get('institution', lid)}")
                continue
            clean, problems, fatal = check(raw, meta.get("title", ""))
            if fatal:
                if not spare():
                    meta["ak_deneme"] = meta.get("ak_deneme", 0) + 1
                print(f"Akademik okunamadı ({fatal}): {meta.get('institution', lid)} - {meta.get('title', '')}")
                continue
            sira.forget(state, lid, key(lid))
            old = okuyucu.stored(lid)
            if sira.superseded(p, lid, ((old or {}).get("akademik") or {}).get("read_at")):
                continue
            if isinstance(old, dict) and (old.get("korunsun") or old.get("asil_ilan") or old.get("osym_round")):
                print(f"Korunan okuma, akademik okuma eklenmedi: {meta.get('institution', lid)}")
                continue
            before = old.get("akademik") if isinstance(old, dict) else None
            if isinstance(before, dict) and len(clean["rows"]) * 2 < len(before.get("rows") or []):
                # Yeni okuma eskisinden belirgin biçimde eksik (okuyucu.worse gibi): eskisi kalır, bu talimatla denenmiş sayılır.
                print(f"Yeni akademik okuma eskisinden eksik, eskisi kaldı: {meta.get('institution', lid)}")
                old["akademik"]["talimat"] = TALIMAT
                okuyucu.write_atomic(okuyucu.RESULTS / f"{lid}.json", json.dumps(old, ensure_ascii=False, indent=1))
                continue
            rec = record(lid, meta, clean, problems, r.result.message.model, old, okuyucu.now_iso())
            okuyucu.write_atomic(okuyucu.RESULTS / f"{lid}.json", json.dumps(rec, ensure_ascii=False, indent=1))
            meta.pop("ak_deneme", None)
            got += 1
            print(f"Akademik okundu: {meta.get('institution', lid)} - {meta.get('title', '')}: {len(clean['rows'])} satır,"
                  f" {sum(x['count'] for x in clean['rows'])} kadro, {cost:.4f} $")
            if problems:
                print(f"Akademik okuma uyarıları ({meta.get('institution', lid)}): {'; '.join(problems)[:300]}")
    finally:
        p["cevaplanan"], p["basarisiz"] = answered, []
    return got, answered, []


# ---------------------------------------------------------------- yeni telefonlar için durum ve liste

def status(l: dict, state: dict) -> str:
    """Akademik okumanın durumu (ai/portal.json'da "akademik"): "okundu", "okunuyor" ya da "okunmayacak"."""
    import okuyucu
    rec = okuyucu.stored(l["id"])
    ak = rec.get("akademik") if isinstance(rec, dict) else None
    if isinstance(ak, dict) and ak.get("read_at"):
        return "okundu"
    if any(l["id"] in p.get("ids", []) for p in state.get("pending", []) if p.get("kip") == "akademik"):
        return "okunuyor"
    return "okunuyor" if due(l, rec, state) and state.get("spent", {}).get(okuyucu.month(), 0.0) < okuyucu.MONTHLY_LIMIT_USD and kredi.first_readings(state) else "okunmayacak"


def portal_fields(l: dict, state: dict) -> dict:
    """ai/portal.json satırına eklenecek alan: anahtar kapalıyken ya da ilan akademik değilken hiçbir şey."""
    import okuyucu
    if not AKADEMIK or not is_academic(l, okuyucu.stored(l["id"])):
        return {}
    return {"akademik": status(l, state)}


def write_index() -> None:
    """ai/akademik.json: akademik okuması olan ilanlar ve okuma zamanları. Yalnızca anahtar açıkken yazılır."""
    import okuyucu
    if not AKADEMIK:
        return
    index = {}
    for f in sorted(okuyucu.RESULTS.glob("*.json")) if okuyucu.RESULTS.exists() else []:
        rec = okuyucu.stored(f.stem)
        ak = rec.get("akademik") if isinstance(rec, dict) else None
        if isinstance(ak, dict) and isinstance(ak.get("read_at"), str) and ak["read_at"]:
            index[f.stem] = ak["read_at"]
    text = json.dumps({"schema": 1, "ilanlar": index}, ensure_ascii=False, sort_keys=True)
    path = okuyucu.OUT / INDEX
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        okuyucu.write_atomic(path, text)
