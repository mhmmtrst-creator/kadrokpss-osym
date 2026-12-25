# -*- coding: utf-8 -*-
"""Kalıp çevirisi (2026-12-19, sahte ilan ve geçmiş yıl denemeleri): okumadaki altı şart yazımı telefonun tanıdığı kalıba çevrilir.

Telefon bu şartları okumanın serbest cümlelerinden kendi kalıplarıyla çıkarıyor; okuyucu aynı şartı başka sözlerle yazınca
telefon şartı görmüyor (yanlış "Kısmen" / "Tam Uygun") ya da KPSS'siz kadroya puan soruyor (yanlış "Uygun Değil"):
  1. İkamet: "Kastamonu ilinde ikamet etmek", "… ikamet etmesi şarttır"  →  "… ikamet ediyor olmak"
  2. Üst öğrenim yasağı: "en fazla ortaöğretim mezunu olmak", "ön lisans, lisans mezunlarının başvuruları geçersizdir"
     →  kadronun şartlarına "Üst öğrenim mezunu olmamak." eklenir (ilanın kendi cümlesi yerinde kalır)
  3. KPSS'siz kadro: "KPSS puanı şartından muaftır"  →  kadronun şartlarına "KPSS şartı aranmaz." eklenir
  4. Adı bilinmeyen sertifika: telefon, içinde "test / sınav / çalış / sağlık / rapor / kimlik" gibi bir söz geçen belge
     cümlesini evrak sanıp hiç uyarı vermiyor ("ISTQB yazılım test sertifikası", "Yüksekte çalışma eğitimi sertifikası");
     sertifikası olmayan adaya "Tam Uygun" çıkıyor. Kadronun kendi cümlesi sahip olunacak bir sertifika / yetki belgesi /
     ruhsat istiyorsa, telefon onu adıyla tanımıyor ve kendi kuralıyla da uyarmıyorsa satıra sözlüğün "belge istiyor"
     cümlesi eklenir. Evrak (sağlık raporu, diploma, SGK dökümü, adli sicil …) ve "tercihen" eklenmez.
  5. Lise alanı yazımı: "Meslek liseleri Elektrik-Elektronik Teknolojisi alanı (herhangi bir dalı)" → "Elektrik-Elektronik
     Teknolojisi". Bu kural sözlüğün ad çözümünde çalışır (sozluk.Dictionary.resolve, lise_plain): yalnızca sade ad telefonun
     alan listesindeyse.
  6. Boy-kilo tablosu (2026-12-19, kapının canlıda bulduğu ilk kaçak: MSB uzman erbaş): "Boy ve kilo, Ek-2 standartları
     içinde olmalıdır: 164 cm: 51-72 kg; 165 cm: 52-72 kg; …" cümlesinde telefon boy şartını görmüyor (150 cm'lik adaya
     "Tam Uygun"). Tablonun en kısa ve en uzun boyu telefonun tanıdığı cümleyle eklenir: "Boy ve kilo: boy en az 164 cm,
     en çok 210 cm olmalı ve kilo ilandaki tablodaki sınırlar içinde olmalıdır." (kısa adaya "Uygun Değil", boyu tutana
     "Kilo şartı var" uyarısı; mağazadaki motorla denendi). Tablo cümlesi yerinde kalır.
  7. Başka adla yazılmış belge (2026-12-21): "silahlı/silahsız özel güvenlik görevlisi kartı", "gemici yeterlilik belgesi",
     "kepçe operatörü belgesi", "ADR tanker eğitimi belgesi" … cümlenin sonuna telefonun listesindeki ad eklenir (CERT_ALIAS).
  8. Beden kitle endeksi (2026-12-21): "Beden kitle endeksi 18 (dahil) ile 27 (dahil) arasında olmak" cümlesinin arkasına
     kadronun en az boyundan 230 cm'ye her boy için kilo aralığı tablosu eklenir (yeni sürümler hesaplar; eskiler eskisi gibi
     "Kilo şartı var" der). En az boy yoksa ya da endeks cinsiyete göre ayrıysa dokunulmaz.
  9. Hak ehliyeti (2026-12-21, Kıyı Emniyeti 00009939322): telefon "ehliyet" sözünü gördüğü her cümleyi sürücü belgesi sayıyor;
     "Medeni hakları kullanma ehliyetine sahip olmak" sürücü belgesi olmayan adaya "Uygun Değil" diyordu. O söz "yetkisine"
     olur; aynı cümledeki gerçek ehliyet ("B sınıfı sürücü belgesi", "araç kullanma ehliyeti") olduğu gibi kalır.
 10. Düzeye göre puan türü (2026-12-25, bir kullanıcının e-postası): genel şartlarda "lisans mezunları için P3, ön lisans
     mezunları için P93, ortaöğretim mezunları için P94" cümlesi varken mağazadaki telefonlar (Android 1.5.0, iPhone 1.1.6/1.1.7)
     üst mezunu alt düzey kadroda kendi puan türüyle değerlendiriyor: yalnız P93'ü olan ön lisans mezununa lise (P94) kadrosu
     "Kısmen Uygun %90" çıkıyordu; Kariyer Kapısı o başvuruyu kabul etmiyor. Kullanıcının kuralı: ön lisans mezunu P94 ile,
     lisans mezunu P93/P94 ile atanamaz. Genel şartlara telefonun "puan türü kadroya göre" kalıbındaki cümle eklenir:
     "Başvurulan kadronun öğrenim düzeyine ait puan türü esas alınır." (RequirementExtractor.typeByPost); telefon düzeye göre
     türü kurmaz, her kadro kendi türüyle istenir (mağazadaki motorla denendi: yalnız üst mezunların bu kadroları "Uygun Değil"e
     döner, lise mezunlarında hiçbir şey değişmez). İlanın kendi cümlesi yerinde kalır. Kadronun puan türünü cümle zaten
     kadroya bağlıyorsa ("lisans pozisyonları için …") dokunulmaz. Kadrolardan biri birden çok düzeyliyse, puan türü düzeyiyle
     tutmuyorsa ya da kendi şartı "en az lise mezunu olmak" / "üst öğrenimi bitirenler de başvurabilir" diyorsa da cümle
     eklenmez: o kadrolarda telefon adayın düzeyine göre türü arar (kullanıcı: "en az lise mezunu gibi durumlar karışmasın").
 11. Doğum günüyle yazılmış en az yaş (2026-12-25, Şırnak Üniversitesi destek personeli): telefon "… sonrası doğumlu" sözünü
     tanıyor, "1 Ocak 2000 öncesi doğumlu olmak" sözünü tanımıyordu; 2000 ve sonrası doğumluya "Tam Uygun" çıkıyordu. Aynı
     şart telefonun tanıdığı sözle kadronun age_rule'una yazılır: "31.12.2026 tarihi itibarıyla en az 27 yaşında olmak
     (1 Ocak 2000 öncesi doğumlu olmak)": 31.12.1999 doğumlu geçer, 01.01.2000 doğumlu geçmez (Android 1.5.0 ve iPhone 1.1.7
     motoruyla denendi; iPhone 1.1.6 kadronun en az yaşını okumuyor, onda bir şey değişmez). 30 yaştan büyük en az yaşta telefon
     "okunamadı, kontrol edin" der. Başka bir üst yaş sınırı olan, yaş günü ayrıca verilen ya da son başvuru günü okunamamış
     ilana dokunulmaz ("18 yaşını doldurmuş olmak" engel değildir; ama yaş sözü doğum günüyle aynı cümledeyse telefon yaşı
     zaten okur: "18 yaşını tamamlamış olmak (27 Kasım 2008 ve daha önce doğanlar başvurabilir)" cümlesine dokunulmaz).
     İlanın cümlesi yerinde kalır, eski age_rule age_rule_ilan'da.
 12. Olağan askerlik şartı (2026-12-25, kullanıcı: "ben profilde yapmadım yapınca uygun tüm ilanlar gidiyor"): mağazadaki
     telefonlar genel şartlarda "askerlik" sözünü ya da 657 sayılı Kanunun 48. maddesini görünce "Yapmadım" diyen erkeği 10 puan
     düşürüp "Kısmen" yapıyor. Olağan şart (yapmış, ertelemiş, çağına gelmemiş ya da muaf; "askerlikle ilişiği bulunmamak")
     askerliğini yapmamış adayı dışarıda bırakmaz; kullanıcının kuralı: "Yapmadım" Uygun kalır. Genel şartların sonuna telefonun
     tanıdığı cümle (ASKER) eklenir: RequirementExtractor.militaryNotAsked onu görünce askerlik uyarısı vermez. Kadronun kendi
     olağan askerlik cümlesi (yalnızca ondan ibaretse) genel şartlara taşınır: telefon kadronun cümlesini ayrıca arıyor.
     YALNIZCA askerlikle ilgili her cümle olağan şartsa yapılır (usual_service, tanınanlar listesi): "askerliğini yapmış olmak",
     "terhis ya da muaf" isteyen ya da tanınmayan bir cümle varsa hiçbir şeye dokunulmaz, telefon bugünkü gibi karar verir.
     Kadronun kendi "askerliğini yapmış olmak" cümlesi yerinde kalır, telefon onu yine uygular (militaryRule). Korunan okumada
     yalnızca bu kural çalışır (apply_protected): elle yazılmış öteki cümlelere dokunmaz.
 13. Üst öğrenim (2026-12-25, kullanıcı: "biri önlisansa girdi mi artık P94 puanı işe yaramaz"): yalnız P94 (P122) isteyen lise
     kadrosu ile yalnız P93 (P123) isteyen ön lisans kadrosu üst öğrenim mezununa kapalıdır (closed_to_higher). Cümle eklenmez:
     telefon eklenen cümleyi "İlandaki ifade" diye gösterirdi. Kod diliyle söylenir (kod.py UST_OGRENIM): "ust_ogrenim_yok", metinsiz.
 11, 12 ve 13. kurallar cümlenin ne dediğini bir kalıptan anlar ve daha görülmemiş bir yazımda yanılabilir. Bu yüzden yalnızca kural
 dilinin ikinci, bağımsız okuması da aynı şeyi söylüyorsa çalışırlar (kural.witness); ikinci okuma yoksa hiçbir şey değişmez.
Yalnızca telefonun BUGÜN tanımadığı yazıma dokunulur (telefonun kalıpları aşağıda birebir yazılıdır: RequirementExtractor.kt
residenceRule, noHigherRule, kpssFree; ExtractionAudit.kt unknownDocumentPhrase); tanıdığı cümle olduğu gibi kalır.

Bu dosya yalnızca kuralları taşır, dosya okumaz yazmaz. Kuralları sozluk.translate çağırır (apply): çeviri her turda ilanın
kendi yazımından başlar, değişen kadronun ilandaki cümleleri other_conditions_ilan'da, genel şartların ilandaki hali
okumanın "sozluk" işaretinde (genel_ilan) kalır; aynı okumada ikinci tur hiçbir şey değiştirmez, KALIP = False yapılınca
okuma ilandaki haline döner. Elle yazılmış / onaylanmış okumaya (korunsun, denetim_tamam) dokunulmaz; kalıptan geçmiş bir
okuma sonradan elle korunursa çevirisi geri alınır: elle koruyan, cümleleri telefonun kalıbıyla kendisi yazmalıdır.
Okuyucunun talimatı değişmez. Denemeler ve ölçümler: inceleme/sahte-ilan-denemesi-2026-12-19 (özel depo).
"""
import datetime
import re

KALIP = True
UST = "Üst öğrenim mezunu olmamak."
KPSSSIZ = "KPSS şartı aranmaz."
DUZEY = "Başvurulan kadronun öğrenim düzeyine ait puan türü esas alınır."
ASKER = ("Kadronun kendi şartında ayrıca istenmedikçe askerlik yapmış olma şartı aranmaz: askerliğini ertelemiş (tecilli), askerlik çağına "
         "gelmemiş ya da muaf olanlar da başvurabilir; yoklama kaçağı ve bakayalar alınmaz.")
# İlan askerliği adıyla anıyorsa eklenir: telefon rehberdeki "Askerlik durum belgesi" satırını bu sözden çıkarır, satır kaybolmaz.
# Cümlede "e-Devlet" geçmez: telefon o sözü başvuru yolu sanıp "Başvuru e-Devlet üzerinden yapılıyor" der (2026-12-25 taraması).
ASKER_BELGE = " Askerlik durum belgesi istenir."
L = r"[^\W\d_]"  # Kotlin'in \p{L}'si


def lower(s: str) -> str:
    """TrText.lower: Türkçe küçük harf."""
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


# --- telefonun kalıpları (birebir) ---------------------------------------------------------------------------------------
P_RES = re.compile(r"[^.;]{0,140}ikamet\s*(ediyor|etmek|etmekte|eden|ettiğ|şart)[^.;]{0,100}|[^.;]{0,140}ikametgâh?[^.;]{0,40}(olmak|şart)[^.;]{0,60}")
P_RES_NEG = re.compile(r"ikamet[^.;]{0,40}(aranmaz|aranmayacak|aranmamaktadır|şartı yoktur|şartı bulunmamaktadır)")
P_RES_IS = re.compile(r"(olmak|olması|edenler|etmekte olan|şartı aranacak|şartı aranır|başvurabilir)")
P_RES_NOT = re.compile(r"adres kayıt sistemi|taşıyan adaylar|dikkate alınır|öncelik|tercih\s+(sebeb|neden)|görev\s+yerinde")
P_UST = re.compile(
    rf"üst\s+öğrenim{L}*\s+mezun{L}*\s+(?:aday{L}*\s+)?başvuru{L}*\s+(?:kabul\s+edilme|alınma)|yükseköğretim[^.;]{{0,140}}?mezun{L}*\s+olmama|"
    rf"(?:ön\s?lisans|lisans)\s+(?:ve\s+üzeri\s+)?mezunlar{L}*\s+(?:başvuru{L}*\s+kabul\s+edilme|başvuramaz)|yükseköğretim\s+mezunlar{L}*\s+başvuramaz|"
    rf"üst\s+öğrenim{L}*\s+mezun{L}*\s+(?:olmama|bulunmama|başvuramaz)|öğrenim\s+düzeyinin\s+üstünde[^.;]{{0,80}}?mezun{L}*\s+olmama|"
    rf"(?:ön\s?lisans|lisans)[^.;]{{0,40}}?mezuniyet{L}*\s+(?:bulunmama|olmama)|"
    rf"(?:sadece|yalnızca|yalnız)\s+(?:ortaöğretim|lise)(?:\s*\([^)]{{0,30}}\))?(?:\s+ve\s+dengi(?:\s+okul)?)?\s+mezun{L}*\s+(?:başvur|aday)")
P_KPSS = re.compile(
    r"kpss(?:\s+puan[ıi]?)?\s+(?:şartı\s+)?(?:aranmaz|aranmayacak|aranmamaktadır|aranmaksızın|istenmez|istenmeyecek|istenmemektedir)|"
    r"kpss[^.,;:]{0,30}şartı\s+(?:aranmaz|aranmayacak|aranmamaktadır|aranmaksızın|yoktur|istenmez|istenmeyecek)")

# --- telefonun kaçırdığı yazımlar ------------------------------------------------------------------------------------------
# İkamet şartı bildiren ama telefonun "şart" saymadığı bitişler.
RES_TAIL = re.compile(r"ikamet\s+etme(?:k|si|leri)(?:\s+(?:şart(?:tır)?|zorunlu(?:dur)?|zorunda(?:dır|lar)?|gerek(?:ir|mektedir|li(?:dir)?)?|mecburi(?:dir)?))?"
                      r"|ikamet\s+şartı\s+(?:aranmaktadır|vardır|bulunmaktadır)")
# "en fazla ortaöğretim mezunu", "ön lisans, lisans ve üzeri mezunların başvuruları geçersizdir", "yalnızca ilköğretim ve
# ortaöğretim mezunları başvurabilir". "En az …" hiçbir zaman yasak değildir.
UST_SAYS = re.compile(
    r"en\s+(?:fazla|çok)\s+(?:ilköğretim|ilkokul|ortaokul|ortaöğretim|lise|ön\s?lisans)[^.;]{0,60}mezun"
    r"|(?:ön\s?lisans|lisans|yükseköğretim|üst\s+öğrenim)[^.;]{0,45}mezun\w*(?:\s+olan\w*)?[^.;]{0,25}(?:başvuru\w*\s+(?:kabul\s+edilme|geçersiz|değerlendirilme|dikkate\s+alınma)|başvuramaz)"
    r"|(?:yalnızca|sadece|yalnız)\s+(?:(?:ilköğretim|ilkokul|ortaokul)\s+(?:ve|veya|ya\s+da)\s+)?(?:ortaöğretim|lise)[^.;]{0,40}mezun\w*\s+başvur")
# "Belirtilen iki bölümün haricinde başka bir lisans bölümü mezuniyeti ile başvuru kabul edilmez" bölüm şartıdır, üst öğrenim
# yasağı değil (2026-12-21, Devlet Arşivleri arşiv uzmanı: yüksek lisanslı adaya "Uygun Değil" derdi).
UST_NOT = re.compile(r"üst\s+öğrenim\w*[^.;]{0,50}(?:de|da)\s+başvurabil|olup\s|olmayan|bulunmayan"
                     r"|başka\s+bir\s+(?:ön\s?)?lisans\s+(?:bölüm|program)|bölüm\w*\s+mezuniyet|program\w*\s+mezuniyet")
KPSS_SAYS = re.compile(r"kpss[^.;:]{0,40}(?:muaf|aranma[zy]|aranmamakta|istenme[zy]|istenmemekte|gerekme[zy]|gerekmemekte|şartı\s+yok|şart\s+değil)|kpss['’]?\s*s[ıi]z")


# --- 4. kural: telefonun belge kalıpları (ExtractionAudit.kt, mağazadaki sürüm) ve kaçırdıkları -----------------------------------
P_DOC_ROW = re.compile(r"belge|sertifika|ruhsat|kurs\b|kimlik kart|yeterlik|brevet|kokart")
P_DOC_NOT = re.compile(r"sağlık|rapor|adli sicil|diploma|nüfus|fotoğraf|askerlik|öğrenim belgesi|mezuniyet|transkript|denklik|eşdeğerlik|yeterlikte|"
                       r"sınav|mülakat|test|deneyim|tecrübe|çalış|tercihen|alternatif|ikinci yol|yds|yökdil|ales|kpss")
P_DOC_PAPER = re.compile(r"özgeçmiş|dilekçe|formu|form çıktı|vekaletname|zarf|hizmet dökü|sgk|beyan|taahhüt|muvafakat|nitelik belgesi|muaf")
P_DOC_KNOWN = re.compile(r"sürücü|ehliyet|src|psikoteknik|diploma|mezuniyet|kpss|ales|yds|yökdil|dil\s+belge|sonuç\s+belge|öğrenim\s+belge|askerlik|sağlık|"
                         r"adli\s+sicil|ikamet|nüfus|kimlik|vukuat")
P_DOC_SOME = re.compile(rf"^(?:belge:\s*)?[^.:;]{{0,80}}?(?:branş|aday|başvuran|kontenjan|statü){L}*\s+için(?:\s|:|$)")
P_DOC_REFUSE = re.compile(r"(?:\s+ile|y?la|y?le)\s+(?:yapılan\s+başvuru\w*\s+(?:geçersiz|kabul\s+edilme|değerlendirilme|değerlendirmeye\s+alınma)|başvuru\s+yapılama)")
# Sahip olunacak bir yeterlik: sertifika, kurs / eğitim / yetki / yeterlilik belgesi, ustalık, ruhsat, kimlik kartı, tescil.
DOC_CERT = re.compile(r"sertifika|kurs\w*(?:\s+\w+){0,2}\s+belge|eğitim\w*(?:\s+\w+)?\s+belge|yetki\s+belge|yeterlilik\s+belge|yetkinlik\s+belge|"
                      r"operatör\w*\s+belge|ustalık|kalfalık|ruhsat|görevli\w*\s+kimlik\s+kart|bröve|pilot\w*\s+lisans|tescil|basın\s+kart|gemi\s*adam\w*\s+cüzdan")
# Evrak ya da başka şartın işi: bunlar için telefonun susması doğrudur.
DOC_PAPER = re.compile(r"t\.?\s?c\.?\s*kimlik|kimlik\s+kart\w*\s+(?:fotokopi|asl|suret)|sağlık\s+(?:kurul|rapor)|rapor[uı]?(?:\s|$|[.,;)])|adli\s+sicil|diploma|mezuniyet|transkript|denklik\s+belge|eşdeğerlik\s+belge|terhis|"
                       r"askerlik|nüfus|fotoğraf|özgeçmiş|dilekçe|formu|form\s+çıktı|vekaletname|zarf|hizmet\s+dökü|sgk|beyan|taahhüt|muvafakat|"
                       r"nitelik\s+belgesi|çalışma\s+belge|çalıştığını|görev\s+yaptığını|deneyim|tecrübe|yds|yökdil|ales|kpss|tercihen|tercih\s+(?:sebeb|neden)|"
                       r"zorunlu\s+değil|öğrenim\s+belge|sürücü|ehliyet|src|psikoteknik|bilgi\s+sahibi|bilgi\s+ve|hakim\s+olmak|hâkim\s+olmak")
DOC_HOLD = re.compile(r"(?:sertifika|belge|ruhsat|kart|tescil|cüzdan)\w*(?:['’]\w+)?\s+(?:sahibi|sahip|almış|bulunmak|bulunan|ibraz|sunmak)|tescilli\s+ol")
# 5. kural: "Meslek liseleri Elektrik-Elektronik Teknolojisi alanı (herhangi bir dalı)" → telefonun bildiği alan adı.
LISE_PRE = re.compile(r"^(?:mesleki\s+ve\s+teknik\s+(?:anadolu\s+)?(?:lise\w*|ortaöğretim\s+kurum\w*|eğitim\s+merkez\w*)|(?:endüstri\s+)?meslek\s+lise\w*|"
                      r"ortaöğretim\s+kurum\w*|lise\w*)\s+")
LISE_SUF = re.compile(r"\s*(?:\((?:herhangi\s+bir\s+dal\w*|tüm\s+dal\w*|bütün\s+dal\w*)\s*\)|alan\w*\s+(?:herhangi\s+bir|tüm|bütün)\s+dal\w*|alan\w*\s+ve\s+dal\w*|"
                      r"alan\w*(?:\s+mezun\w*)?)\s*$")


LISE_ANY = re.compile(r"(?:herhangi\s+bir|tüm|bütün)\s+dal")
# 6. kural: boy-kilo tablosu ("164 cm: 51-72 kg; 165 cm: 52-72 kg; …").
BOY_ROW = re.compile(r"(\d{3})\s*cm\s*:?\s*\d{2,3}\s*[-–]\s*\d{2,3}\s*kg")
BOY_SAYS = re.compile(r"boy\s+en\s+az\s+\d")


# 10. RequirementExtractor.kpssByGraduate: graduateType (düzey + mezun… + puan türü) ve typeByPost (tür kadroya bağlı).
P_GRAD = re.compile(rf"(ön\s?lisans|lisans|lise|orta\s?öğretim)(?:\s*\([^)]{{0,30}}\))?(?:\s+ve\s+dengi(?:\s+okul)?)?\s+mezun{L}*\s+"
                    r"(?:için\s+)?[^.;,]{0,40}?p\s*-?\s*(\d{1,3})(?!\d)")
P_BYPOST = re.compile(rf"(?:lisans|lise|orta\s?öğretim)\s+(?:düzey{L}*\s+)?(?:pozisyon|kadro|unvan){L}*\s+için|"
                      rf"(?:ilan\s+kodundaki|başvurulan\s+(?:pozisyon|kadro|unvan){L}*)\s+öğrenim")


P_ALSO_HIGHER = re.compile(r"üst\s+öğrenim" + L + r"*\s+(?:bitiren|mezun)" + L + r"*\s+(?:da|de|dahi)\s+başvurabil")
P_AT_LEAST = re.compile(r"en\s+az\s+(?:ilkokul|ilköğretim|ortaokul|lise|ortaöğretim|ön\s*lisans)")
TYPE_LEVEL = {"P94": "ORTAOGRETIM", "P122": "ORTAOGRETIM", "P93": "ONLISANS", "P123": "ONLISANS"}  # KpssTypes.level: öteki türler lisans


def plain_levels(posts) -> bool:
    """10. kuralın sınırı: KPSS'li her kadro tek düzeyli, puan türü o düzeyin ve kendi şartında "en az lise mezunu"
    (EligibilityAnalyzer.atLeast; "… için en az lise" sayılmaz) ya da "üst öğrenimi bitirenler de başvurabilir" (higherToo) yok."""
    for p in posts:
        types = [t for t in p.get("kpss_types") or [] if isinstance(t, str)]
        if not types:
            continue
        levels = {TYPE_LEVEL.get(t, "LISANS") for t in types}
        edu = {"LISANS" if e in ("YUKSEK_LISANS", "DOKTORA") else e for e in p.get("education") or [] if isinstance(e, str)}
        if len(levels) > 1 or len(edu) > 1 or (edu and edu != levels):
            return False
        if opens_to_higher(p):
            return False
    return True


def level_types(general) -> bool:
    """Telefon genel şartlardan düzeye göre puan türü kuruyor mu (en az iki düzey, türü kadroya bağlayan cümle yok)."""
    low = [re.sub(r"\s+", " ", lower(s)) for s in general if isinstance(s, str)]
    if any(P_BYPOST.search(s) for s in low):
        return False
    found = {"onlisans" if m.group(1).startswith("ön") else ("lisans" if m.group(1) == "lisans" else "orta")
             for s in low for m in P_GRAD.finditer(s)}
    return len(found) >= 2


def height_table(sentence: str):
    """Boy-kilo tablosu taşıyan cümlenin telefonun tanıdığı hali; tablo yoksa (ya da cümle boyu zaten "boy en az …" diye
    söylüyorsa) None."""
    l = lower(sentence)
    if "boy" not in l or BOY_SAYS.search(l):
        return None
    heights = [int(m.group(1)) for m in BOY_ROW.finditer(l)]
    if len(heights) < 3 or not 140 <= min(heights) < max(heights) <= 230:
        return None
    return f"Boy ve kilo: boy en az {min(heights)} cm, en çok {max(heights)} cm olmalı ve kilo ilandaki tablodaki sınırlar içinde olmalıdır."



def lise_plain(name: str):
    """"… alanı (herhangi bir dalı)" diye yazılmış lise alanının sade adı; öyle yazılmamışsa None. Telefon öteki yazımları
    ("… Alanı", "Meslek liseleri … alanı", "(DAL YOK)") zaten tanıyor (2026-12-19 denemesi): onlara dokunulmaz."""
    t = (name or "").strip()
    l = lower(t)
    if not LISE_ANY.search(l):
        return None
    m = LISE_PRE.match(l)
    cut = bool(m)
    if m:
        t, l = t[m.end():], l[m.end():]
    while True:
        m = LISE_SUF.search(l)
        if not m or m.start() == 0:
            break
        t, l, cut = t[:m.start()], l[:m.start()], True
    return t.strip() if cut and t.strip() else None


def phone_warns_document(sentence: str, keys) -> bool:
    """Telefon bu cümle için kendiliğinden bir belge uyarısı / şartı çıkarır mı: adıyla tanıdığı belge (keys: telefon
    sözlüğündeki belgelerin küçük harfli anahtar kelimeleri) ya da ExtractionAudit.unknownDocumentPhrase (mağazadaki sürüm)."""
    l = lower(sentence)
    if any(k in l for k in keys or []):
        return True
    if not P_DOC_ROW.search(l) or P_DOC_NOT.search(l) or P_DOC_PAPER.search(l):
        return False
    if not l.startswith("belge:") and P_DOC_REFUSE.search(re.sub(r"\([^()]*\)", " ", l)):
        return False
    return not P_DOC_KNOWN.search(l)


def silent_certificate(sentence: str, keys, warning: str) -> bool:
    """Kadronun cümlesi sahip olunacak bir sertifika istiyor ama telefon hiçbir uyarı vermiyor (warning: eklenecek cümle)."""
    l = lower(sentence).strip()
    if not l or l == lower(warning) or phone_warns_document(sentence, keys):
        return False
    if not DOC_CERT.search(l) or DOC_PAPER.search(l) or P_DOC_SOME.search(l) or P_DOC_REFUSE.search(re.sub(r"\([^()]*\)", " ", l)):
        return False
    return l.startswith("belge:") or bool(DOC_HOLD.search(l))


def phone_residence(sentence: str) -> bool:
    """RequirementExtractor.residence(...).required, bir cümle için."""
    t = lower(sentence)
    if "ikamet" not in t or P_RES_NEG.search(t):
        return False
    found = [m.group(0) for c in re.split(r"[.;]", t) if "ikamet" in c for m in P_RES.finditer(c)]
    return any(P_RES_IS.search(s) and not P_RES_NOT.search(s) for s in found)


def residence(sentence: str):
    """Telefonun görmediği ikamet şartının çevrilmiş cümlesi; çevrilecek bir şey yoksa None."""
    t = lower(sentence)
    if "ikamet" not in t or phone_residence(sentence) or P_RES_NEG.search(t) or P_RES_NOT.search(t) or not RES_TAIL.search(t):
        return None
    m = RES_TAIL.search(t)  # lower() uzunluğu korur: aynı yer asıl cümlede de geçerlidir
    out = (sentence[:m.start()] + "ikamet ediyor olmak" + sentence[m.end():]).strip()
    return out if phone_residence(out) else None


def bars_higher(sentence: str) -> bool:
    t = lower(sentence)
    return bool(UST_SAYS.search(t)) and not UST_NOT.search(t)


def fold(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", lower(s).translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))).strip()


def named_posts(sentence: str, posts: list) -> list:
    """Genel şart cümlesinin adını andığı kadrolar (başlığın ayraçsız hali cümlede geçiyorsa)."""
    f = f" {fold(sentence)} "
    out = []
    for i, p in enumerate(posts):
        title = fold(re.sub(r"\([^)]*\)", " ", str(p.get("title") or "")).split(",")[0])
        if len(title) >= 4 and f" {title} " in f:
            out.append(i)
    return out


# 7. kural: telefonun listesinde olan belge, ilanda başka adla (2026-12-21, Trabzon Üni koruma ve güvenlik: "silahlı/silahsız
# özel güvenlik görevlisi kartı" telefonun hiçbir anahtarını taşımıyordu, kartı olan herkes "belge istiyor" görüyordu).
# Cümlenin sonuna telefonun tanıdığı ad eklenir; cümlenin kendisi yerinde kalır. Her ad telefonun anahtarlarından birini
# taşır (test_kalip.Installed denetler). Olumsuz ("geçersiz", "kabul edilmez") ve "tercih" cümlelerine dokunulmaz.
CERT_ALIAS = [
    (re.compile(rf"özel\s+güvenlik\s+(?:görevlisi\s+)?(?:kart|belge|kimli|çalışma\s+izn){L}*|(?<!\w)ögg(?!\w)"), "Özel Güvenlik Görevlisi Kimlik Kartı"),
    (re.compile(rf"(?:gemiadamı|gemici|yağcı|kaptan{L}*|zabit{L}*)\s+yeterlilik"), "Gemiadamı Yeterlik ve STCW Belgeleri"),
    (re.compile(rf"(?:kepçe|ekskavatör|loder|silindir|greyder|grayder)\s+(?:{L}+\s+)?operatör"), "İş Makinesi / Forklift Operatörlüğü Belgesi"),
    (re.compile(r"\badr\b"), "ADR belgesi"),
    (re.compile(rf"telsiz{L}*\s+(?:cihaz{L}*\s+)?(?:kullanma|kullanım|operatör)"), "Telsiz Operatörü Belgesi (GOC / ROC / amatör telsizcilik)"),
    (re.compile(r"\b[abc]\s*sınıfı\s+iş\s+sağlığı\s+ve\s+güvenliği"), "İş Güvenliği Uzmanlığı Belgesi (A / B / C)"),
    (re.compile(r"ustalık\s+(?:yeterlilik|ve\s+usta\s+öğretici)"), "Ustalık Belgesi (MEB)"),
]
ALIAS_ROW = re.compile(r"belge|sertifika|kart|ruhsat|yeterli|kimli|çalışma\s+izn")
ALIAS_NOT = re.compile(r"geçersiz|kabul\s+edilme|aranmaz|istenmez|tercih|sağlık\s+(?:kurul|rapor)")


def cert_alias(sentence: str, keys):
    """Telefonun listesinde olan bir belgeyi başka adla isteyen cümlenin, telefonun tanıdığı ad eklenmiş hali; değilse None."""
    l = lower(sentence)
    if not ALIAS_ROW.search(l) or ALIAS_NOT.search(l) or any(k in l for k in keys or []):
        return None
    name = next((n for rx, n in CERT_ALIAS if rx.search(l)), None)
    if not name or lower(name) in l:
        return None
    s = sentence.rstrip()
    dot = s.endswith(".")
    return f"{s[:-1] if dot else s} ({name})" + ("." if dot else "")


# 8. kural: beden kitle endeksi (2026-12-21, Trabzon Üni): telefon endeksi hesaplamıyor ("Kilo şartı var" uyarısı). Endeks, boyun
# en az değerinden 230 cm'ye her boy için kilo aralığı olarak telefonun tanıdığı tablo cümlesiyle eklenir (BodyRules.inlineTables:
# "170: 53-78; 171: …", en az 10 satır; alt sınır yukarı, üst sınır aşağı yuvarlanır). Yalnızca kadının ya da genel şartların bir
# en az boyu varsa (yoksa tablo ilanda olmayan bir boy sınırı söylerdi); cinsiyete göre ayrı endeks varsa dokunulmaz.
VKI = re.compile(rf"(?:beden|vücut)\s+kitle\s+(?:endeks|indeks){L}*")
VKI_NUM = re.compile(r"(?<![\d.,])(\d{2}(?:[.,]\d)?)(?!\d)")
VKI_MIN = re.compile(r"en\s+az|asgari|\baz\s+olmama|altında\s+olmama|küçük\s+olmama")
VKI_MAX = re.compile(r"altında|geçme|aşma|fazla\s+olmama|üzerinde\s+olmama|en\s+fazla|en\s+çok|azami|büyük\s+olmama")
VKI_TABLE = "boya göre kilo sınırları"
MIN_CM = re.compile(r"(\d{3})\s*(?:cm|santim)")
MIN_M = re.compile(r"(?<![\d.,])1[.,](\d{2})\s*(?:m\b|metre)")


def bmi_range(sentence: str):
    """Cümledeki beden kitle endeksi aralığı (alt, üst; biri None olabilir; onda birler tam sayı: 18,5 → 185); yoksa None."""
    l = lower(sentence)
    m = VKI.search(l)
    if not m or re.search(r"erkek|kadın|bayan", l) or VKI_TABLE in l:
        return None
    tail = l[m.end():]
    nums = [round(float(x.replace(",", ".")) * 10) for x in VKI_NUM.findall(tail)]
    nums = [n for n in nums if 100 <= n <= 500]
    if len(nums) >= 2 and nums[0] < nums[1]:
        return nums[0], nums[1]
    if len(nums) == 1:
        if VKI_MIN.search(tail):
            return nums[0], None
        if VKI_MAX.search(tail):
            return None, nums[0]
    return None


def min_height(sentences) -> int:
    """Boy cümlelerindeki en küçük boy (cm); yoksa None."""
    out = []
    for s in sentences:
        l = lower(s) if isinstance(s, str) else ""
        if "boy" not in l or VKI_TABLE in l:
            continue
        out += [int(x) for x in MIN_CM.findall(l)] + [100 + int(x) for x in MIN_M.findall(l)]
    out = [h for h in out if 140 <= h <= 200]
    return min(out) if out else None


def bmi_table(sentence: str, start: int):
    """Endeks cümlesinin telefonun hesaplayacağı tablo cümlesi; endeks okunamadıysa ya da tablo 10 satırı bulmuyorsa None."""
    r = bmi_range(sentence)
    if not r or not start:
        return None
    lo, hi = r
    rows = []
    for h in range(start, 231):
        a = max(30, (lo * h * h + 99999) // 100000) if lo else 30
        b = min(170, (hi * h * h) // 100000) if hi else 170
        if a <= 150 and a < b:
            rows.append(f"{h}: {a}-{b}")
    if len(rows) < 10:
        return None
    def f(n):
        return str(n // 10) if n % 10 == 0 else f"{n // 10},{n % 10}"
    what = f"{f(lo)}-{f(hi)} aralığına" if lo and hi else (f"en az {f(lo)} olmasına" if lo else f"en fazla {f(hi)} olmasına")
    return f"Beden kitle endeksinin {what} göre {VKI_TABLE} (boy cm: kilo kg): " + "; ".join(rows)


# 9. kural: medeni hakları kullanma / fiil / hukuki ehliyet sürücü belgesi değildir (2026-12-21).
LEGAL = re.compile(rf"(?<!\w)(?:hak(?:kını|lar{L}*)\s+(?:(?!araç|taşıt|motor|iş){L}+\s+){{0,2}}?(?:kullanma|yararlanma|kullanabilme)\s+(?:ve\s+fiil\s+)?"
                   rf"|meden[iî]\s+|fiil[iî]?\s+|huku[kî]{L}*\s+|temyiz\s+|tasarruf\s+|hak\s+(?:ve\s+fiil\s+)?)(ehliyet{L}*)")


def no_legal_licence(sentence: str) -> str:
    """Cümledeki hak ehliyeti "yetki" olur ("ehliyetine" → "yetkisine"); başka hiçbir yer değişmez."""
    l = lower(sentence)
    if "ehliyet" not in l or len(l) != len(sentence):
        return sentence
    out, at = [], 0
    for m in LEGAL.finditer(l):
        a, b = m.span(1)
        tail = l[a + len("ehliyet"):b]
        new = "yetkiye" if tail == "e" else "yetki" + ("si" + tail[1:] if tail[:1] == "i" else tail)
        was = sentence[a:b]
        if was.isupper():
            new = new.replace("i", "İ").upper()
        elif was[:1].isupper():
            new = new[:1].upper() + new[1:]
        out += [sentence[at:a], new]
        at = b
    return "".join(out + [sentence[at:]])


# 11. kural: doğum günüyle yazılmış en az yaş ("1 Ocak 2000 öncesi doğumlu olmak", "01.01.2000 tarihinden önce doğmuş olmak",
# "1999 yılı ve öncesi doğumlu"). Telefonun kendi kalıbı "en az NN yaşında" ve "GG.AA.YYYY tarihi itibarıyla" (ageRules, ageAtDate).
MONTHS = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık")
BORN_BEFORE = re.compile(
    rf"(?:(?<![\d./])(\d{{1,2}})\s*[./]\s*(\d{{1,2}})\s*[./]\s*(\d{{4}})|(?<![\d./])(\d{{1,2}})\s+({'|'.join(MONTHS)})\s+(\d{{4}})|(?<![\d./])(\d{{4}}))"
    rf"(?:['’]?\s*[dt][ae]n|\s+yılı{L}*|\s+tarih{L}*)?\s+((?:ve|veya|ya\s+da)\s+)?(?:daha\s+)?(?:bu\s+tarihten\s+)?(?:daha\s+)?önce{L}*\s+doğ(?:umlu|muş|an)")
BORN_NOT = re.compile(r"sonra|aras[ıi]|tercih|öncelik|olmama|hariç|muaf|aranma|başvurama|geçersiz")
AGE_MIN = re.compile(rf"(?:en\s+az\s+)?(?:\d{{2}}|on\s*(?:beş|altı|yedi|sekiz|dokuz)|yirmi)\)?\s*(?:\([^)]{{0,25}}\)\s*)?yaş{L}*\s*(?:doldurmuş|tamamlamış|bitirmiş)")
AGE_SAYS = re.compile(r"yaş(?:ını|ından|ında)|yaş\s+(?:üst|alt|sınır|şart|ara|ve\s)|\d\)?\s*yaş(?!l)|doğumlu|doğmuş|doğan(?:lar)?(?!\w)")


def says_age(sentence) -> bool:
    """Cümle, "18 yaşını doldurmuş olmak" gibi bir en az yaş dışında bir yaş ya da doğum şartı söylüyor mu."""
    return isinstance(sentence, str) and bool(AGE_SAYS.search(AGE_MIN.sub(" ", lower(sentence))))


def last_birthday(sentence):
    """"<gün> öncesi doğumlu olmak" cümlesinin kabul ettiği en geç doğum günü; öyle bir cümle değilse None."""
    if not isinstance(sentence, str):
        return None
    l = re.sub(r"\s+", " ", lower(sentence))
    found = list(BORN_BEFORE.finditer(l))
    if len(found) != 1 or BORN_NOT.search(l) or AGE_MIN.search(l):
        return None
    g = found[0].groups()
    try:
        if g[6]:
            return datetime.date(int(g[6]) - (0 if g[7] else 1), 12, 31)
        last = datetime.date(int(g[2]), int(g[1]), int(g[0])) if g[0] else datetime.date(int(g[5]), MONTHS.index(g[4]) + 1, int(g[3]))
    except ValueError:
        return None
    return last - datetime.timedelta(days=0 if g[7] else 1)


def born_before(sentence, end):
    """last_birthday'in telefonun tanıdığı en az yaş hali. end: son başvuru günü (YYYY-AA-GG): yaş, o günü geçmeyen son yıl
    dönümünde sayılır, yani tam o doğum gününü ayırır."""
    last = last_birthday(sentence)
    if last is None or not isinstance(end, str):
        return None
    try:
        until = datetime.date.fromisoformat(end[:10])
        at = last.replace(year=until.year)
        if at > until:
            at = last.replace(year=until.year - 1)
    except ValueError:
        return None
    n = at.year - last.year
    return f"{at:%d.%m.%Y} tarihi itibarıyla en az {n} yaşında olmak ({sentence.strip().rstrip('.')})" if 16 <= n <= 60 else None


# 12. kural: telefonun askerlik kalıpları (EligibilityAnalyzer.militaryService, RequirementExtractor.militaryNotAsked / law48).
P_ASKER = re.compile(r"askerl")
P_ASKER_DONE = re.compile(r"yapmış|tamamlamış|terhis|yapıyor\s+olmak")
P_ASKER_ASKED = re.compile(r"olmak|olmalı|sayılmak|tutulmak|bulunmamak")
P_ASKER_GROUP = re.compile(r"olanlar|başvuranlar")
P_ASKER_LATER = re.compile(r"tecil|ertele|yedek\s+sınıf|çağına\s+gelmemiş")
P_ASKER_FREE = re.compile(r"askerlik\s+(?:hizmetini\s+)?(?:yapma|yapmış\s+olma)\s+şartı\s+aran(?:ma|maz)")
P_LAW48 = re.compile(r"657\s*sayılı[^.]{0,80}?48")
# Olağan şartın kısa yazımı: "askerlikle ilişiği / ilgisi / ilişkisi bulunmamak".
ASKER_TIE = re.compile(rf"askerli[kğ]{L}*\s+(?:ile\s+|yönünden\s+|bakımından\s+|açısından\s+)?(?:herhangi\s+bir\s+)?(?:ilişi[kğ]|ilişki|ilgi){L}*\s+(?:bulunma|olma|kalma)")
# Askerlik şartı olmayan sözler: suç adı, TSK'nın saygınlığı, 3713'e göre yaralanan askerler, ilanın kendi "askerlik şartı aranmaz"ı.
ASKER_ASIDE = re.compile(rf"askerlikten\s+soğut|askerliğin\s+(?:şeref|saygınlı)|3713\s+sayılı|askerlik\s+şartı[^.;]{{0,80}}aranma[zy]")


# "En az 2 yıl tecilli olmak", "31.12.2027 tarihine kadar tecilli olmak": tecili olmayan aday giremez, olağan şart değildir.
ASKER_TERM = re.compile(
    r"(?:\d+|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|on\s*bir|on\s*iki|on\s*sekiz|yirmi|yirmi\s*dört)\)?\s*(?:yıl|sene|ay)(?:l[ıi]k)?(?!\w)|"
    r"\d{4}\S*\s+(?:tarihine\s+|yılına\s+|sonuna\s+)?kadar\s+(?:en\s+az\s+)?(?:tecil|ertele)|(?:tecil|ertele)[^.;]{0,40}\d{4}[^.;]{0,20}\s(?:kadar|sonra)|"
    r"süre(?:yle|li)\s+(?:tecil|ertele)")


def service(sentence: str):
    """EligibilityAnalyzer.militaryService: cümlenin kabul ettiği askerlik hali: "hepsi", "yapmış ya da muaf", "yapmış"; askerlik
    kuralı değilse None."""
    l = lower(sentence)
    if not P_ASKER.search(l) or not P_ASKER_DONE.search(l) or not P_ASKER_ASKED.search(l) or P_ASKER_GROUP.search(l):
        return None
    return "hepsi" if P_ASKER_LATER.search(l) else ("yapmış ya da muaf" if "muaf" in l else "yapmış")


def usual_service(sentence: str) -> bool:
    """Cümledeki askerlik şartı olağan şart mı: üç hali de alıyor ya da "askerlikle ilişiği bulunmamak" diyor (ayrıca "yapmış" ya da
    "terhis" istemeden)."""
    l = re.sub(r"\s+", " ", lower(sentence))
    if ASKER_TERM.search(l):
        return False
    if service(sentence) == "hepsi":
        return True
    return bool(ASKER_TIE.search(l)) and (not P_ASKER_DONE.search(l) or bool(P_ASKER_LATER.search(l)))


# Kadronun genel şartlara taşınacak cümlesi baştan sona askerliktir: başka bir şart taşıyan cümleye dokunulmaz.
ASKER_ONLY = re.compile(
    rf"^(?:-\s*)?(?:(?:erkek|işe\s+başlatılacak)\s+aday{L}*(?:\s+için)?[,:]?\s+)?(?:son\s+başvuru\s+tarihi\s+itibar[ıi]\s*yla[,:]?\s+)?"
    rf"askerli[kğ]{L}*\s*:?\s*(?:ile\s+)?(?:(?:ilişi[kğ]|ilişki|ilgi){L}*\s+(?:bulunma|olma|kalma){L}*|(?:hizmetini\s+)?yapmış)"
    rf"(?:[\s,;:()/]|yapmış|tamamlamış|terhis|tecil{L}*|ertele{L}*|ettirmiş|muaf{L}*|bedelli|askerlik|askerliğini|hizmetini|yedek|sınıfa|geçirilmiş|çağına|gelmemiş|gelmiş|ise|"
    rf"belge{L}*|bir{L}*|ibraz|edebilmek|etmek|olmak|olması|olmalı{L}*|olduğunu|gösterir|veya|ya|da|ve|yahut)*[.]?$")


# İlan askerlik şartı aranmadığını kendisi söylüyor ama telefonun kalıbıyla değil: "Askerlik ve KPSS şartı aranmaz" (İŞKUR d7432bc8).
# Yalnızca herkes için söylenmişse ("… mavi kartlılar için aranmaz" değil).
ASKER_NONE = re.compile(r"askerlik\s+(?:(ve|veya|ile)\s+(kpss)\s+)?(?:şartı|koşulu)\s+(?:aranmaz|aranmayacaktır|aranmamaktadır|yoktur)")


def service_free(sentence: str):
    """"Askerlik (ve KPSS) şartı aranmaz" cümlesinin telefonun tanıdığı hali ("askerlik yapma şartı aranmaz"); değilse None."""
    l = lower(sentence)
    m = ASKER_NONE.search(l)
    if not m or len(l) != len(sentence) or P_ASKER_FREE.search(l) or "için" in l or "hariç" in l:
        return None
    word = sentence[m.start():m.start() + len("askerlik")]
    return sentence[:m.start()] + f"{word} yapma şartı aranmaz" + (f" {m.group(1)} KPSS şartı aranmaz" if m.group(2) else "") + sentence[m.end():]


def asks_service(result: dict) -> bool:
    """Okuma askerlik şartını adıyla yazıyor mu (yalnız "657 / 48" diyen ilan yazmaz; suç adı ve "şart aranmaz" sayılmaz)."""
    texts = list(result.get("general_conditions") or [])
    for p in result.get("positions") or []:
        texts += (p.get("other_conditions") or []) if isinstance(p, dict) else []
    low = [lower(s) for s in texts if isinstance(s, str)]
    return any(P_ASKER.search(l) and not any(x.search(l) for x in (ASKER_ASIDE, ASKER_NONE, P_ASKER_FREE)) for l in low)


def service_rule(result: dict) -> list:
    """12. kural, okuma sonucunun üzerinde (result yerinde değişir)."""
    general = result.get("general_conditions") if isinstance(result.get("general_conditions"), list) else []
    rows = [(i, p) for i, p in enumerate(result.get("positions") or []) if isinstance(p, dict)]
    done = []
    for where, items in [(None, general)] + [(i, p.get("other_conditions")) for i, p in rows]:
        for k, s in enumerate(items if isinstance(items, list) else []):
            out = service_free(s) if isinstance(s, str) else None
            if out:
                items[k] = out
                done.append({"kural": "askerlik", "satir": where, "once": s, "sonra": out})
    said = [s for s in general if isinstance(s, str) and P_ASKER.search(lower(s))]
    if any(P_ASKER_FREE.search(lower(s)) for s in said) or any(not usual_service(s) and not ASKER_ASIDE.search(lower(s)) for s in said):
        return done
    for i, p in rows:
        own = [s for s in p.get("other_conditions") or [] if isinstance(s, str) and P_ASKER.search(lower(s))]
        seen = [s for s in own if "askerlik" in lower(s)]  # telefon satırda bu sözü arıyor; "askerliğini yapmış, tecilli …" görülmez
        if not seen or not all(usual_service(s) for s in own) or not all(ASKER_ONLY.search(re.sub(r"\s+", " ", lower(s)).strip()) for s in seen):
            continue
        p["other_conditions"] = [s for s in p["other_conditions"] if s not in seen]
        for s in seen:
            if s not in general:
                general.append(s)
        result["general_conditions"] = general
        done.append({"kural": "askerlik", "satir": i, "once": seen[0]})
    text = lower("\n".join(s.rstrip(".") + "." for s in general if isinstance(s, str)))
    if rows and ("askerlik" in text or P_LAW48.search(text)) and not P_ASKER_FREE.search(text):
        out = ASKER + (ASKER_BELGE if "askerlik" in text else "")
        general.append(out)
        result["general_conditions"] = general
        done.append({"kural": "askerlik", "satir": None, "sonra": out})
    return done


# 13. kural: EligibilityAnalyzer.belowLevel (yeni motor), kod diliyle.
LEVEL_NO = {"ILKOGRETIM": 0, "ORTAOGRETIM": 1, "ONLISANS": 2}


def opens_to_higher(p: dict) -> bool:
    """Kadronun kendi şartı "en az lise mezunu" (EligibilityAnalyzer.atLeast; "… için en az lise" sayılmaz) ya da "üst öğrenimi
    bitirenler de başvurabilir" (higherToo) diyor mu."""
    for c in p.get("other_conditions") or []:
        low = re.sub(r"\s+", " ", lower(c)) if isinstance(c, str) else ""
        if P_ALSO_HIGHER.search(low):
            return True
        for part in re.split(r"[.;]", low):
            m = P_AT_LEAST.search(part)
            if m and "için" not in part[:m.start()]:
                return True
    return False


def closed_to_higher(p: dict) -> bool:
    """Kadro yalnızca lise ve/veya ön lisans düzeyinin puan türlerini (P94, P122, P93, P123) istiyor, düzeyi de en çok ön lisans ve
    kendi şartı üst mezuna açmıyor: üst öğrenim mezunu başvuramaz. Puan türü düzeyin üstündeyse (yanlış okunmuş olabilir) hayır."""
    types = [t for t in p.get("kpss_types") or [] if isinstance(t, str)] if isinstance(p.get("kpss_types"), list) else []
    edu = [e for e in p.get("education") or [] if isinstance(e, str)] if isinstance(p.get("education"), list) else []
    if not types or not edu or any(t not in TYPE_LEVEL for t in types) or any(e not in LEVEL_NO for e in edu) or p.get("department_kpss"):
        return False
    return max(LEVEL_NO[TYPE_LEVEL[t]] for t in types) <= max(LEVEL_NO[e] for e in edu) and not opens_to_higher(p)


def own_list(p: dict) -> list:
    if not isinstance(p.get("other_conditions"), list):
        p["other_conditions"] = []
    return p["other_conditions"]


def apply(result: dict, keys, warning: str, witness=None) -> list:
    """1-4. ve 6-12. kurallar, okuma sonucunun (ilan yazımından başlayan, sözlükten geçmiş) üzerinde; result yerinde değişir.
    Değişen kadronun önceki cümleleri other_conditions_ilan'a yazılır (varsa dokunulmaz: o zaten ilandaki halidir).
    witness: ikinci okumanın tanığı (kural.witness); 11. ve 12. kural onsuz çalışmaz.
    Yapılanların listesi: {"kural", "satir" (kadronun sırası; genel şartlarda None), …}."""
    if not KALIP or not isinstance(result, dict) or not isinstance(result.get("positions"), list):
        return []
    rows = [(i, p) for i, p in enumerate(result["positions"]) if isinstance(p, dict)]
    posts = [p for _, p in rows]
    before = {i: list(p["other_conditions"]) if isinstance(p.get("other_conditions"), list) else [] for i, p in rows}
    general = result.get("general_conditions") if isinstance(result.get("general_conditions"), list) else []
    done = []
    # 1. İkamet: genel şartlarda ve kadronun kendi şartlarında.
    for where, items in [(None, general)] + [(i, p.get("other_conditions")) for i, p in rows]:
        for k, s in enumerate(items if isinstance(items, list) else []):
            out = residence(s) if isinstance(s, str) else None
            if out:
                items[k] = out
                done.append({"kural": "ikamet", "satir": where, "once": s, "sonra": out})
    # 9. Hak ehliyeti: genel şartlarda ve kadronun kendi şartlarında (belge kurallarından önce).
    for where, items in [(None, general)] + [(i, p.get("other_conditions")) for i, p in rows]:
        for k, s in enumerate(items if isinstance(items, list) else []):
            out = no_legal_licence(s) if isinstance(s, str) else s
            if out != s:
                items[k] = out
                done.append({"kural": "hak-ehliyeti", "satir": where, "once": s, "sonra": out})
    # 2. Üst öğrenim yasağı: kadronun kendi cümlesi ya da kadronun adını anan genel şart.
    barred = {}
    for i, p in rows:
        for s in p.get("other_conditions") or []:
            if isinstance(s, str) and bars_higher(s):
                barred.setdefault(i, s)
    everyone = None
    for s in general:
        if isinstance(s, str) and bars_higher(s):
            named = named_posts(s, posts)
            for n in named:
                barred.setdefault(rows[n][0], s)
            if not named:
                everyone = everyone or s
    for i, why in barred.items():
        own = own_list(result["positions"][i])
        if not any(isinstance(s, str) and P_UST.search(lower(s)) for s in own):
            own.insert(0, UST)
            done.append({"kural": "ust-ogrenim", "satir": i, "neden": why})
    if everyone and not any(isinstance(s, str) and P_UST.search(lower(s)) for s in general):
        general.append(UST)
        result["general_conditions"] = general
        done.append({"kural": "ust-ogrenim", "satir": None, "neden": everyone})
    # 3. KPSS'siz kadro: puan türü boş, kendi cümlesi KPSS aranmadığını söylüyor, telefon o sözü tanımıyor.
    for i, p in rows:
        own = [s for s in p.get("other_conditions") or [] if isinstance(s, str)]
        if p.get("kpss_types") or p.get("min_score") is not None or any(P_KPSS.search(lower(s)) for s in own):
            continue
        why = next((s for s in own if KPSS_SAYS.search(lower(s))), None)
        if why:
            own_list(p).insert(0, KPSSSIZ)
            done.append({"kural": "kpss-siz", "satir": i, "neden": why})
    # 7. Başka adla yazılmış belge: telefonun tanıdığı ad cümlenin sonuna (4. kuraldan önce: tanınan belgeye uyarı eklenmez).
    for where, items in [(None, general)] + [(i, p.get("other_conditions")) for i, p in rows]:
        for k, s in enumerate(items if isinstance(items, list) else []):
            out = cert_alias(s, keys) if isinstance(s, str) else None
            if out:
                items[k] = out
                done.append({"kural": "belge-adi", "satir": where, "once": s, "sonra": out})
    # 4. Adı bilinmeyen sertifika: telefon susuyorsa satıra sözlüğün "belge istiyor" cümlesi eklenir.
    for i, p in rows:
        own = p.get("other_conditions") or []
        hit = [s for s in own if isinstance(s, str) and silent_certificate(s, keys, warning)]
        if hit and warning not in own:
            own_list(p).append(warning)
            done.append({"kural": "belge", "satir": i, "neden": hit[0]})
    # 6. Boy-kilo tablosu: kadronun kendi cümlesinde; hiçbir kadroda yoksa genel şartlarda.
    tabled = False
    for i, p in rows:
        own = p.get("other_conditions") or []
        out = next((height_table(s) for s in own if isinstance(s, str) and height_table(s)), None)
        if out:
            tabled = True
            if out not in own:
                own_list(p).insert(0, out)
                done.append({"kural": "boy", "satir": i, "sonra": out})
    if not tabled:
        out = next((height_table(s) for s in general if isinstance(s, str) and height_table(s)), None)
        if out and out not in general:
            general.append(out)
            result["general_conditions"] = general
            done.append({"kural": "boy", "satir": None, "sonra": out})
    # 8. Beden kitle endeksi: endeks cümlesinin hemen arkasına tablo; boy, kadronun cümlelerinden (yoksa genel şartlardan).
    gen_start = min_height(general)
    vki_row = False
    for i, p in rows:
        own = p.get("other_conditions") or []
        start = min_height(own) or gen_start
        for k, s in enumerate(list(own)):
            out = bmi_table(s, start) if isinstance(s, str) else None
            if out:
                vki_row = True
                if not any(isinstance(x, str) and VKI_TABLE in lower(x) for x in own):
                    own_list(p).insert(k + 1, out)
                    done.append({"kural": "vki", "satir": i, "sonra": out[:80]})
                break
    if not vki_row and rows:
        start = gen_start or min(filter(None, (min_height(p.get("other_conditions") or []) for _, p in rows)), default=None)
        for k, s in enumerate(list(general)):
            out = bmi_table(s, start) if isinstance(s, str) else None
            if out:
                if not any(isinstance(x, str) and VKI_TABLE in lower(x) for x in general):
                    general.insert(k + 1, out)
                    result["general_conditions"] = general
                    done.append({"kural": "vki", "satir": None, "sonra": out[:80]})
                break
    # 10. Düzeye göre puan türü: telefonun kadroya göre tür kalıbındaki cümle genel şartlara.
    if level_types(general) and DUZEY not in general and plain_levels(posts):
        general.append(DUZEY)
        result["general_conditions"] = general
        done.append({"kural": "puan-duzeyi", "satir": None, "sonra": DUZEY})
    # 11. Doğum günüyle yazılmış en az yaş: kadronun kendi cümlesi, yoksa kadro adı anmayan genel şart; kadronun age_rule'una.
    end = result.get("apply_end")
    everyones = [s for s in general if born_before(s, end) and "için" not in lower(s) and not named_posts(s, posts)]
    if witness and not result.get("age_ref_date") and not any(says_age(s) for s in general if s not in everyones):
        for i, p in rows:
            rule, own = p.get("age_rule"), [s for s in p.get("other_conditions") or [] if isinstance(s, str)]
            why = [rule] if rule else [s for s in own if born_before(s, end)] or everyones
            out = born_before(why[0], end) if len(set(why)) == 1 else None
            if out and witness.born(i) == {last_birthday(why[0]).isoformat()} and not p.get("age_years") and not p.get("age_ref_date") and not any(says_age(s) for s in own if s not in why):
                p["age_rule"], p["age_rule_ilan"] = out, rule
                done.append({"kural": "dogum-oncesi", "satir": i, "once": why[0], "sonra": out})
    # 12. Olağan askerlik şartı: telefonun "askerlik şartı aranmaz" kalıbındaki cümle genel şartlara.
    if witness and witness.usual_service(asks_service(result)):
        done += service_rule(result)
    keep_wording(rows, before, done)
    return done


def keep_wording(rows: list, before: dict, done: list) -> None:
    """Değişen satırın ilandaki cümleleri other_conditions_ilan'da saklanır."""
    for i, p in rows:
        if any(x["satir"] == i for x in done) and p.get("other_conditions") != before[i]:
            p.setdefault("other_conditions_ilan", before[i])


def apply_protected(result: dict, witness=None) -> list:
    """Korunan (korunsun, denetim_tamam) okumada yalnızca 12. kural çalışır: yalnız askerlik kararını değiştirir, elle yazılmış öteki
    cümlelere dokunmaz."""
    if not KALIP or not isinstance(result, dict) or not isinstance(result.get("positions"), list) or \
            not witness or not witness.usual_service(asks_service(result)):
        return []
    rows = [(i, p) for i, p in enumerate(result["positions"]) if isinstance(p, dict)]
    before = {i: list(p.get("other_conditions") or []) for i, p in rows}
    done = service_rule(result)
    keep_wording(rows, before, done)
    return done
