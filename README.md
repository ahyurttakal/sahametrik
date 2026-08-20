# SahaMetrik

Giyilebilir sensör verisiyle takım sporlarında fiziksel performans analizi için web tabanlı
prototip. Dar alan oyunlarından toplanan GPS kayıtlarını, saha testlerini ve kuvvet–hız
profillerini tek veri modelinde birleştirir; sporcuları dört fiziksel boyutta skorlar, benzer
profillere göre kümeler ve model çıktısını bağımsız testlerle karşılaştırarak geçerliğini raporlar.

Uygulama, "Giyilebilir Sensör ve Yapay Zekâ Destekli Takım Sporları Performans Analiz Yazılımı"
projesinin yazılım prototipi olarak geliştirilmiştir.

---

## Ne yapar

| Sayfa | İçerik |
|---|---|
| Genel Bakış | Takım KPI'ları, günlük dış yük trendi, profil dağılımı, doğrulama özeti |
| Oyuncular | Tüm kadro, boyut skorları ve profil etiketleri; takım filtresi |
| Oyuncu detayı | Radar profil, genel skor halkası, skor katkı ayrışımı, yük trendi, test geçmişi, kuvvet–hız tablosu |
| Antrenman Oturumları | Tarih/format bazında oturumlar; oturum künyesi ve oyun blokları |
| Saha Testleri | RAST, 505, Pro-Agility, 40 m sürat, Yo-Yo IR1 sonuçları ve haftalar arası değişim |
| Model & Doğrulama | Yöntem, PCA yüklemeleri, küme merkezleri, saha testleriyle korelasyonlar |
| Veri Yükleme | Yeni GPS / test / FVP / kadro dosyalarının içe aktarılması |
| Rapor | Sporcu başına yazdırılabilir (PDF'e basılabilir) tek sayfa rapor |

### Analitik yaklaşım

1. Her oyun kaydı süreye normalize edilir, sporcu düzeyinde toplulaştırılır.
2. Dört boyut (hız, patlayıcılık, dayanıklılık, yön değiştirme) için değişkenler %2–98 aralığında
   budanır, z-skora çevrilir ve birinci temel bileşen (PCA) çıkarılır.
3. Bileşen yönü "yüksek = iyi" olacak şekilde sabitlenir, T-skoruna (ort. 50, ss 15) ölçeklenir.
4. Model doğrusal olduğundan her değişkenin skora katkısı sporcu bazında ayrıştırılır — oyuncu
   sayfasındaki katkı çubukları budur (açıklanabilirlik).
5. Boyut skorları üzerinde k-ortalamalar (k=3) ile profil kümeleri oluşturulur; küme adları
   merkezlerden türetilir.
6. Skorlar, bağımsız saha testleriyle Pearson korelasyonuyla karşılaştırılarak dışsal geçerlik
   raporlanır.

---

## Yerelde çalıştırma

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

`http://127.0.0.1:5000` → demo giriş: **admin / sahametrik2026**

İlk açılışta `seed/` klasöründeki CSV'ler SQLite veritabanına yüklenir (`instance/sahametrik.db`).
Veritabanını sıfırlamak için bu dosyayı silmek yeterlidir.

---

## Render'a dağıtım (GitHub üzerinden)

1. Bu klasörü bir GitHub deposuna yükleyin (`.gitignore` hazırdır).
2. Render → **New → Blueprint** ile depoyu seçin. `render.yaml` okunur ve servis oluşturulur.
   Blueprint kullanmak istemezseniz **New → Web Service** ile:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120`
3. Ortam değişkenlerini tanımlayın:

| Değişken | Açıklama |
|---|---|
| `SECRET_KEY` | Oturum imzalama anahtarı (Blueprint otomatik üretir) |
| `ADMIN_USER` / `ADMIN_PASS` | Giriş bilgileri — **dağıtımdan önce mutlaka değiştirin** |
| `DATABASE_URL` | İsteğe bağlı PostgreSQL bağlantısı |

4. Sağlık kontrolü `/health` adresindedir.

**Kalıcılık notu:** `DATABASE_URL` tanımlı değilse veriler konteynerin geçici diskindeki SQLite
dosyasında tutulur; Render'da her yeniden dağıtımda sıfırlanır ve `seed/` içeriğinden yeniden
kurulur. Yüklediğiniz verinin kalıcı olması için Render PostgreSQL örneği oluşturup bağlantı
adresini `DATABASE_URL` olarak tanımlayın (`postgres://` öneki otomatik düzeltilir).

---

## Veri akışı

### Desteklenen dosyalar

| Tür | Biçim |
|---|---|
| GPS | StatSports Apex oyun ihracatı; `;` ayraçlı CSV, ondalık ayracı virgül, cp1254 |
| Saha testi | Her testin ayrı sayfada olduğu Excel kitabı; başlık satırında `ADI SOYADI` sütunu |
| Kuvvet–hız | `Player`, `Max Speed`, `v0`, `F0`, `S_fv`, `Pmax` sütunlu CSV |
| Kadro | Ad, boy (cm), kilo (kg) sütunlu Excel; mevcut sporcuların ölçülerini günceller |

Klasör ve dosya adlarından oturum tarihi, oyun formatı (5v5 / 10v10), set ve oyun numarası ile
test haftası otomatik çıkarılır. Birden çok oyunu birleştiren "TÜM" dosyaları içe aktarılır ancak
çift sayımı önlemek için model hesaplarına katılmaz.

### İsim eşleştirme

GPS ihracatlarında adlar kısaltılmış ve Türkçe karakterleri düşmüş biçimde gelir ("T OGUZ",
"YAĞIZ CETİNER"). `analytics/naming.py` içindeki eşleştirici, harf normalizasyonu, belirteç
kapsama, baş harf açılımı ve bulanık benzerlik ile bu adları kadroyla eşler; eşiği geçemeyen
adlar yeni sporcu olarak açılır ve içe aktarma raporunda listelenir.

### Toplu tohum üretimi

Ham ölçüm klasöründen doğrudan tohum seti üretmek için:

```bash
python scripts/build_seed.py "/yol/veri_klasoru" --out seed              # gerçek adlarla
python scripts/build_seed.py "/yol/veri_klasoru" --out seed --anonymize  # takma adlarla
```

`--anonymize` seçeneği takma ad atar, doğum tarihlerini siler ve gerçek eşlemeyi
`mapping_private.csv` dosyasına yazar. Bu dosya `.gitignore` içindedir; depoya eklemeyin.

---

## Kişisel veri notu

Depodaki `seed/` verisi **anonimleştirilmiş** pilot ölçümlerdir: sporcu adları takma adlarla
değiştirilmiş, doğum tarihleri kaldırılmıştır. Ölçüm değerleri gerçektir, dolayısıyla analitik
çıktılar temsilîdir. Pilot katılımcılar reşit olmayan sporculardır; gerçek kimlik bilgileri
herkese açık bir depoda tutulmamalıdır. Gerçek adlarla çalışmak isterseniz uygulamayı özel bir
depoda barındırın, tohumu `--anonymize` olmadan üretin ve erişimi kimlik doğrulamasıyla sınırlayın.

---

## Proje yapısı

```
app.py                 Flask rotaları ve görünüm mantığı
config.py              Ortam değişkenleri ve varsayılanlar
analytics/
  naming.py            Sporcu adı normalizasyonu ve eşleştirme
  ingest.py            GPS / test / FVP / kadro dosya ayrıştırıcıları
  metrics.py           Test metrikleri (RAST gücü, VO2max kestirimi vb.)
  model.py             Boyut tanımları, PCA skorlama, kümeleme, doğrulama
services/
  store.py             Şema, tohumlama, sürümlü önbellekli okuma
  importer.py          Yükleme akışı ve içe aktarma raporu
  reporting.py         Görünüm katmanına hazır analitik bağlam
scripts/build_seed.py  Ham klasörden tohum seti üretimi
templates/  static/    Arayüz
seed/                  Anonimleştirilmiş pilot tohum verisi
```

Grafikler için Chart.js kütüphanesi `static/js/` altında yerel olarak sunulur; harici CDN
bağımlılığı yoktur.

---

## Bilinen sınırlar

- Pilot örneklem 43 sporcudur; skorlar mutlak düzey değil, gruba göre konum ifade eder.
- Patlayıcılık ve yön değiştirme boyutları pilot veride saha testleriyle anlamlı ilişki
  göstermemiştir; ilgili boyutlar ek veri toplandıkça yeniden kalibre edilmelidir. Doğrulama
  tablosu bu sonucu olduğu gibi raporlar.
- Kimlik doğrulama tek kullanıcılıdır; çok kullanıcılı kurulum ve rol yönetimi kapsam dışıdır.
