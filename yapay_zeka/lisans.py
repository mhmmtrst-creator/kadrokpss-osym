"""Lisansla lisansüstünü aynı alanda isteyen akademik kadroda, o alandan olmayan diplomalar (26 Aralık 2026).

"Lisans, yüksek lisans ve doktorasını Makine Mühendisliği alanında yapmış olmak": telefon, kuraldaki her alanı genel profilin bölümüyle
akademik alanların birleşik listesinde arar, bu yüzden tek diploma iki şartı birden tutuyordu. Lisansı Fizik, doktorası Makine olan da,
lisansı Makine, doktorası Fizik olan da "Tam Uygun" görüyordu (altı denetçinin denediği 4.685 kişi). Lisans şartına, ilanın istemediği
yaygın programlar "haric" diye yazılır (kural.Compiler.one_diploma): listesinde onlardan biri de duran aday "bölümünüzü kontrol edin" görür.

Adlar telefonun lisans listesindeki yazımıyladır. Açıköğretimde ikinci diploma olarak çok alınanlar (ACIK) yalnız sosyal alanlarda
sayılır: mühendisin ikinci İşletme diploması onu "Kısmen"e düşürmesin. Ön lisansı lisansından yaygın olan adlar (İlahiyat, Çocuk
Gelişimi, Halkla İlişkiler ve Tanıtım, İş Sağlığı ve Güvenliği, Sosyal Hizmet) aynı nedenle hiç yazılmaz."""
import re

import kalip

FEN = """Fizik|Kimya|Matematik|Biyoloji|İstatistik|Biyokimya|Moleküler Biyoloji ve Genetik|Astronomi ve Uzay Bilimleri|Matematik ve Bilgisayar|Biyoteknoloji|Jeoloji"""
MUHENDIS = """Bilgisayar Mühendisliği|Yazılım Mühendisliği|Yapay Zeka Mühendisliği|Bilişim Sistemleri Mühendisliği|Elektrik Mühendisliği|Elektrik-elektronik Mühendisliği|
Elektronik Mühendisliği|Elektronik ve Haberleşme Mühendisliği|Kontrol ve Otomasyon Mühendisliği|Mekatronik Mühendisliği|Biyomedikal Mühendisliği|Makine Mühendisliği|
Otomotiv Mühendisliği|İmalat Mühendisliği|Enerji Sistemleri Mühendisliği|Nükleer Enerji Mühendisliği|Uçak Mühendisliği|Uzay Mühendisliği|Havacılık ve Uzay Mühendisliği|
Gemi İnşaatı ve Gemi Makineleri Mühendisliği|Deniz Ulaştırma İşletme Mühendisliği|Endüstri Mühendisliği|İşletme Mühendisliği|İnşaat Mühendisliği|Çevre Mühendisliği|
Harita Mühendisliği|Jeoloji Mühendisliği|Jeofizik Mühendisliği|Maden Mühendisliği|Petrol ve Doğalgaz Mühendisliği|Metalurji ve Malzeme Mühendisliği|
Malzeme Bilimi ve Mühendisliği|Seramik Mühendisliği|Kimya Mühendisliği|Gıda Mühendisliği|Biyomühendislik|Genetik ve Biyomühendislik|Tekstil Mühendisliği|Fizik Mühendisliği|
Matematik Mühendisliği|Meteoroloji Mühendisliği|Orman Mühendisliği|Orman Endüstrisi Mühendisliği|Su Ürünleri Mühendisliği|Ziraat Mühendisliği"""
TARIM = """Bahçe Bitkileri|Bitki Koruma|Tarla Bitkileri|Zootekni|Toprak Bilimi ve Bitki Besleme|Tarım Ekonomisi|Peyzaj Mimarlığı"""
TASARIM = """Mimarlık|İç Mimarlık|İç Mimarlık ve Çevre Tasarımı|Şehir ve Bölge Planlama|Endüstri Ürünleri Tasarımı|Görsel İletişim Tasarımı|Heykel|Sanat Tarihi|Tekstil ve Moda Tasarımı"""
SAGLIK = """Tıp|Diş Hekimliği|Eczacılık|Veteriner|Hemşirelik|Ebelik|Fizyoterapi ve Rehabilitasyon|Beslenme ve Diyetetik|Sağlık Yönetimi|Odyoloji|Dil ve Konuşma Terapisi|Ergoterapi|
Acil Yardım ve Afet Yönetimi|Sağlık Memurluğu"""
TEKNIK_OGRETMEN = """Fizik Öğretmenliği|Kimya Öğretmenliği|Biyoloji Öğretmenliği|Matematik Öğretmenliği|İlköğretim Matematik Öğretmenliği|Fen Bilgisi Öğretmenliği|
Bilgisayar ve Öğretim Teknolojileri Öğretmenliği|Bilgisayar Sistemleri Öğretmenliği|Bilgisayar Öğretmenliği|Elektrik Öğretmenliği|Elektronik Öğretmenliği|
Elektronik ve Haberleşme Öğretmenliği|Makine Öğretmenliği|Makine Resim ve Konstrüksiyonu Öğretmenliği|Talaşlı Üretim Öğretmenliği|Otomotiv Öğretmenliği|Metal Öğretmenliği|
Mekatronik Öğretmenliği|Enerji Öğretmenliği|Tesisat Öğretmenliği|Yapı Öğretmenliği|Mobilya ve Dekorasyon Öğretmenliği|Tekstil Öğretmenliği"""
SOSYAL = """Çalışma Ekonomisi ve Endüstri İlişkileri|Ekonometri|Bankacılık ve Finans|Muhasebe ve Finans Yönetimi|Uluslararası Ticaret|Uluslararası Ticaret ve Lojistik|
Uluslararası Ticaret ve Finansman|İnsan Kaynakları Yönetimi|Hukuk|Psikoloji|Coğrafya|Arkeoloji|Sanat Tarihi|Antropoloji|Gazetecilik|Radyo, Televizyon ve Sinema|
Bilgi ve Belge Yönetimi|İslami İlimler|Turizm İşletmeciliği ve Otelcilik|Konaklama İşletmeciliği|Gastronomi ve Mutfak Sanatları|Halkbilimi|Spor Yöneticiliği"""
DIL = """İngiliz Dili ve Edebiyatı|Amerikan Kültürü ve Edebiyatı|Alman Dili ve Edebiyatı|Fransız Dili ve Edebiyatı|Rus Dili ve Edebiyatı|Arap Dili ve Edebiyatı|
Çağdaş Türk Lehçeleri ve Edebiyatları|Karşılaştırmalı Edebiyat|Dilbilim|Mütercim-tercümanlık|İngilizce Mütercim ve Tercümanlık|Almanca Mütercim ve Tercümanlık"""
OGRETMEN = """Sınıf Öğretmenliği|Okul Öncesi Öğretmenliği|Türkçe Öğretmenliği|Türk Dili ve Edebiyatı Öğretmenliği|Sosyal Bilgiler Öğretmenliği|Tarih Öğretmenliği|
Coğrafya Öğretmenliği|Felsefe Grubu Öğretmenliği|İngilizce Öğretmenliği|Almanca Öğretmenliği|Fransızca Öğretmenliği|Rehberlik ve Psikolojik Danışmanlık|
Özel Eğitim Öğretmenliği|Zihin Engelliler Öğretmenliği|Din Kültürü ve Ahlak Bilgisi Öğretmenliği|Beden Eğitimi ve Spor Öğretmenliği|Müzik Öğretmenliği|Resim-iş Öğretmenliği|
Fen Bilgisi Öğretmenliği|İlköğretim Matematik Öğretmenliği|Bilgisayar ve Öğretim Teknolojileri Öğretmenliği|İşletme Öğretmenliği|Muhasebe ve Finansman Öğretmenliği"""
ACIK = """İşletme|İktisat|Maliye|Kamu Yönetimi|Siyaset Bilimi ve Kamu Yönetimi|Uluslararası İlişkiler|Siyaset Bilimi ve Uluslararası İlişkiler|Yönetim Bilişim Sistemleri|
Turizm İşletmeciliği|Havacılık Yönetimi|Lojistik Yönetimi|Sosyoloji|Felsefe|Tarih|Türk Dili ve Edebiyatı"""

# Adı bunlardan birini taşıyan alan fen, mühendislik, sağlık, tarım ya da tasarım alanıdır; ötekiler sosyal alandır.
SAYISAL = re.compile(r"mühendis|\bfizik|kimya|matemati|istatisti|biyo|genetik|\bastronomi|\bjeo|mimar|planlama|tasarım|seramik|heykel|\bresim|bilgisayar|yazılım|yapay\s+ze|"
                     r"elektr|makin|uçak|motor|enerji|malzeme|robot|mekatron|otomotiv|imalat|\bmetal|talaşlı|\btıp|hekim|eczacı|veteriner|hemşire|ebelik|terapi|rehabilitasyon|beslenme|odyoloji|ziraat|bitki|zootekni|toprak|orman|su\s+ürün|gıda")


def names(*blocks: str) -> list:
    return list(dict.fromkeys(n.strip() for b in blocks for n in b.replace("\n", "").split("|")))


def others(asked: list) -> list:
    """İstenen alanlara (asked) karışabilecek yaygın lisans programları. İstenenin kendisini ayıklamak çağıranın işidir."""
    number = [bool(SAYISAL.search(kalip.lower(n))) for n in asked]
    out = names(FEN, MUHENDIS, TARIM, TASARIM, SAGLIK, TEKNIK_OGRETMEN) if any(number) else []
    return names("|".join(out), SOSYAL, DIL, OGRETMEN, ACIK, "Matematik|İstatistik|Endüstri Mühendisliği|İşletme Mühendisliği|Gıda Mühendisliği|Mimarlık|" + SAGLIK) if not all(number) else out
