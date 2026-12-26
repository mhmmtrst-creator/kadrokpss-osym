"""Siyasal Bilgiler, İktisat, İşletme, İktisadi ve İdari Bilimler fakülteleri: hangi bölüm bu fakültelerde okunur.

Kariyer meslek ilanları ("Siyasal Bilgiler, İktisat, İşletme, İktisadi ve İdari Bilimler fakültelerinden mezun olmak": Hazine, İçişleri,
Vakıflar …) bölüm değil fakülte sayar. Telefon yerini bilmediği bölümü reddetmez, "bölümünüz bazı üniversitelerde bu fakültelerden
birinde" der: 2026-12-26'da Piyano, Okul Öncesi, Uçak Motor Bakım mezunu da bu ilanları "Kısmen Uygun" görüyordu (telefonun bildiği
1.328 lisans adının 670'i). Adlar telefonun bölüm listesindeki yazımıyladır; burada olmayan bölüm bu fakültelerde okunmaz.

Yeni ad eklerken: bir üniversitede bile bu fakültelerden birinde okunuyorsa DEGISEN'e yazılır, emin olunmayan da oraya. Yanlışlıkla
dışarıda kalan bölümün mezunu "Uygun Değil" görür; bu, fazladan "Kısmen"den kötüdür."""

# Bu fakültelerin programları.
KESIN = [
    "Ekonometri", "Ekonomi", "Ekonomi-maliye-işletme", "Kamu Yönetimi", "Kamu Yönetimi (açıköğretim)", "Maliye", "Maliye (açıköğretim)",
    "Siyasal Bilgiler", "Siyaset Bilimi ve Kamu Yönetimi", "Siyaset Bilimi ve Uluslararası İlişkiler", "Uluslararası İlişkiler",
    "Uluslararası, İktisat, İşletme Programları", "Çalışma Ekonomisi ve Endüstri İlişkileri",
    "Çalışma Ekonomisi ve Endüstri İlişkileri (açıköğretim)", "İktisat", "İktisat (açıköğretim)", "İstatistik-ekonometri", "İşletme (açıköğretim)",
    "İşletme / İşletmecilik", "İşletme-ekonomi / İşletme-iktisat", "İşletme-maliye"]

# Bunlar da öyle; telefon adlarını bu fakültelerle eşlemiyor.
AYRI = [
    "Çalışma Ekonomisi", "İktisadi ve İdari Bilimler Programları"]

# Üniversitesine göre bu fakültelerden birinde ya da başka bir fakültede, yüksekokulda okunanlar (Yönetim Bilişim Sistemleri Mersin'de
# yüksekokulda, Finans ve Bankacılık Necmettin Erbakan'da Uygulamalı Bilimler'de, Aile ve Tüketici Bilimleri Hacettepe'de İİBF'de) ve ne
# olduğu adından belli olmayanlar: aday diplomasındaki fakülteye bakar.
DEGISEN = [
    "Aile ve Tüketici Bilimleri", "Aktüarya / Aktüerya", "Aktüerya Bilimleri", "Aktüerya ve Risk Yönetimi", "Avrupa Birliği İlişkileri", "Bankacılık",
    "Bankacılık Finans", "Bankacılık ve Finans", "Bankacılık ve Finans / Bankacılık ve Finansman", "Bankacılık ve Sigortacılık",
    "Batı Avrupa İş İdaresi ve İktisat", "Bilgi Teknolojileri", "Bilgi Yönetimi ve İstihbarat", "Bilgi İşlem Enformasyon",
    "Bilgisayar Teknolojisi ve Bilişim Sistemleri", "Bilgisayar Teknolojisi ve Büro Yönetimi", "Bilgisayar Uygulamalı Ekonomi",
    "Bilgisayar ve Enformasyon Sistemleri", "Bilgisayar ve Enformatik / Bilgisayar-enformatik", "Bilişim Sistemleri ve Teknolojileri",
    "Bilişim Teknolojileri", "Bölge Bilim", "Bölge Bilim (almanya-alman Dili)", "Bölge Bilim (amerika-ingiliz Dili)", "Bölge Bilim (azerbaycan)",
    "Bölge Bilim (fransa-fransız Dili)", "Bölge Bilim (ingiltere-ingiliz Dili)", "Bölge Bilim (iskandinavya)", "Bölge Bilim (İSRAİL ve Yakın Doğu)",
    "Büro Yönetimi ve Sekreterlik", "Deniz ve Liman İşletme",
    "Deniz İşletmeciliği ve Yöneticiliği / Deniz İşletmeciliği ve Yönetimi / Denizcilik İşletmeleri Yönetimi", "Deniz İşletmeciliği ve Yönetimi",
    "Denizcilik İşletmeleri Yönetimi", "Dil Ağırlıklı Programlar", "Diğer", "Ekonometri ve Planlama", "Ekonomi ve Finans",
    "Ekonomi ve İdari Bilimler / Ekonomi ve İdari Bilimler Programları", "Ekonomi-yönetim Bilimleri", "Ekonomi-yönetim Bilimleri Programları",
    "Elektronik Ticaret ve Teknoloji", "Elektronik Ticaret ve Teknoloji Yönetimi", "Elektronik Ticaret ve Yönetimi", "Emlak ve Emlak Yönetimi",
    "Endüstri", "Endüstri Yönetimi", "Endüstri Yönetimi ve Mühendislik", "Enerji Yönetimi", "Enerji İşletmeleri Yönetimi",
    "Enformasyon Teknolojileri", "Enformatik / Enformatik (ALMANCA)", "Eşit Ağırlıklı Programlar", "Finans Matematiği", "Finans Yönetimi",
    "Finans ve Bankacılık", "Finans ve Muhasebe", "Finans-sigorta", "Finansal Ekonometri", "Gayrimenkul Geliştirme ve Yönetimi",
    "Gayrimenkul ve Varlık Değerlendirme / Gayrimenkul ve Varlık Değerleme", "Girişimcilik", "Gümrük İşletme", "Gümrük İşletmeciliği",
    "Güvenlik Bilimleri", "Güvenlik Stratejileri", "Güvenlik Yönetimi", "Hava Ulaştırma", "Havacılık Yönetimi", "Havacılık İşletmeciliği",
    "Kara Harp Okulu", "Kara Ulaştırma", "Konaklama ve Turizm İşletmeciliği", "Konaklama İşletmeciliği", "Kültür Yönetimi",
    "Küresel ve Uluslararası İlişkiler / Küresel Siyaset ve Uluslararası İlişkiler", "Lojistik", "Lojistik Yönetimi", "Lojistik ve Taşımacılık",
    "Mali İktisat", "Maliye ve Ekonomi", "Maliye-muhasebe", "Muhasebe", "Muhasebe - Finansman (açıköğretim)", "Muhasebe Bilgi Sistemleri",
    "Muhasebe ve Denetim", "Muhasebe ve Finans Yönetimi", "Muhasebe ve Finansal Yönetim / Muhasebe ve Finans Yönetimi", "Muhasebe ve Finansman",
    "Muhasebe ve Maliye", "Mutfak Sanatları ve Yönetimi", "Otel Yöneticiliği", "Otel İşletmeciliği", "Pazarlama", "Pazarlama (açıköğretim)",
    "Pazarlama ve Reklamcılık", "Perakende Satış ve Mağazacılık", "Politika ve Ekonomi", "Sahne ve Gösteri Sanatları Yönetimi",
    "Sanat (TASARIM) Yönetimi", "Sanat Yönetimi", "Sanat ve Kültür Yönetimi", "Sanat ve Sosyal Bilimler Programları", "Sanat ve Tasarım Yönetimi",
    "Sanayi Ekonomisi", "Savunma Yönetimi", "Sayısal Programlar", "Sağlık Kuruluşları Yöneticiliği", "Sağlık Kurumları Yöneticiliği",
    "Sağlık Kurumları Yönetimi", "Sağlık Kurumları İşletmeciliği", "Sağlık Yönetimi", "Sağlık İdaresi", "Sermaye Piyasaları ve Portföy Yönetimi",
    "Sermaye Piyasası", "Sermaye Piyasası Denetim Derecelendirme / Sermaye Piyasası Denetim ve Derecelendirme", "Seyahat İşletmeciliği",
    "Sigortacılık", "Sigortacılık ve Aktüerya", "Sigortacılık ve Aktüerya Bilimleri", "Sigortacılık ve Risk Yönetimi",
    "Sigortacılık ve Sosyal Güvenlik", "Sistem Yönetimi", "Sivil Hava Ulaştırma İşletmeciliği", "Sivil Hava İşletmeciliği",
    "Sivil Havacılık İşletmeciliği", "Siyasal Bilimler", "Siyaset Bilimi", "Siyaset ve İdare", "Siyasi İlimler", "Sosyal", "Sosyal Hizmetler",
    "Sosyal Hizmetler / Sosyal Hizmet", "Sosyal Politika", "Sosyal Programlar", "Sosyal Siyaset ve Maliye", "Sosyal ve Siyasal Bilimler",
    "Sosyal Çalışmalar", "Sözel Programlar", "Teknoloji ve Bilgi Yönetimi", "Ticaret Ekonomisi", "Ticaret, Turizm ve Hizmetler Ekonomisi",
    "Ticari Bilimler", "Toplumsal ve Siyasal Bilimler", "Turist Rehberliği", "Turizm", "Turizm Animasyonu",
    "Turizm ve Gastronomi Yönetimi Programları", "Turizm ve Hizmetler", "Turizm ve Otel Yöneticiliği", "Turizm ve Otel İşletmeciliği",
    "Turizm ve Otelcilik", "Turizm ve Rehberlik", "Turizm İşletmeciliği", "Turizm İşletmeciliği ve Otelcilik / Turizm İşletmecilik ve Otelcilik",
    "Turizmde Bilgisayar Teknolojisi", "Turizmde Büro Yönetimi", "Ulaştırma ve Lojistik", "Ulaştırma ve Lojistik Yönetimi", "Ulaştırma-işletme",
    "Ulaşım ve Ulaşım Yönetimi", "Uluslararası Ekonomi", "Uluslararası Ekonomik İlişkiler", "Uluslararası Finans",
    "Uluslararası Finans ve Bankacılık", "Uluslararası Girişimcilik", "Uluslararası Güvenlik Bilimleri", "Uluslararası Lojistik Yönetimi",
    "Uluslararası Lojistik ve Taşımacılık", "Uluslararası Lojistik ve Taşımacılık / Uluslararası Lojistik", "Uluslararası Perakende Yönetimi",
    "Uluslararası Ticaret", "Uluslararası Ticaret ve Finans", "Uluslararası Ticaret ve Finansman", "Uluslararası Ticaret ve Lojistik",
    "Uluslararası Ticaret ve Lojistik Yönetimi", "Uluslararası Ticaret ve Pazarlama", "Uluslararası Ticaret ve İşletmecilik",
    "Uluslararası Ticaret, Lojistik ve İşletmecilik", "Uluslararası Ulaştırma Sistemleri", "Uluslararası Çalışmalar",
    "Uluslararası İlişkiler ve Avrupa Birliği", "Uluslararası İlişkiler ve Avrupa Çalışmaları", "Uluslararası İlişkiler ve Deniz Güvenliği",
    "Uluslararası İşletme", "Uluslararası İşletme Yönetimi", "Uluslararası İşletmecilik", "Uluslararası İşletmecilik ve Ticaret", "Veri Bilimi",
    "Veri Bilimi ve Analitiği", "Yapay Zeka ve Veri Analizi", "Yapı/inşaat Ekonomisi", "Yerel Yönetimler",
    "Yiyecek İçecek İşletmeciliği / Yiyecek ve İçecek İşletmeciliği", "Yöneticilik", "Yönetim", "Yönetim Bilimi ve Bilişim Sistemleri",
    "Yönetim Bilimleri / Yönetim Bilimleri Programları", "Yönetim Bilimleri ve Liderlik", "Yönetim Bilişim Sistemleri", "Yönetim ve Organizasyon",
    "Çevre Bilimleri ve Yönetimi", "Üretim", "İdari Bilimler", "İktisadi Programlar", "İktisadi ve Ticari İlimler", "İletişim Tasarımı ve Yönetimi",
    "İletişim ve Toplumsal Dönüşüm", "İnsan Kaynakları", "İnsan Kaynakları Yönetimi", "İnsan ve Toplum Bilimleri", "İslam Ekonomisi ve Finans",
    "İslam İktisadı ve Finans", "İş İdaresi", "İş İdaresi ve İktisat", "İşletme Bilgi Yönetimi", "İşletme Ekonomisi", "İşletme Ekonomisi ve Finans",
    "İşletme Enformatiği", "İşletme Muhasebe", "İşletme Mühendisliği", "İşletme Yönetimi", "İşletme ve Yapay Zeka", "İşletme ve Yönetim Bilimleri",
    "İşletme-muhasebe ve Denetim"]
