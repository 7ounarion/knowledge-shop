# Knowledge Shop

Kulüp projesi: kitap satan, **ödeme almayan** bir e-ticaret sitesi. Sepete ekleme, adet değiştirme,
sipariş verme ve siparişleri görme çalışır. Backend Python (FastAPI) ile yazıldı, veriler SQLite
veritabanında kalıcı tutulur.

```
KulupEticaret/
├─ .gitignore            ← GitHub'a GİTMEYECEK dosyaların listesi (.env, veritabanı…)
├─ frontend/             ← site (HTML + CSS + JavaScript)
│  ├─ index.html, style.css, app.js
│  └─ api.js             ← frontend'in backend'e istek attığı yer
├─ backend/
│  ├─ main.py            ← bütün backend kodu (FastAPI + SQLite)
│  ├─ requirements.txt   ← gereken Python paketleri
│  ├─ requirements-lock.txt ← bütün alt paketlerin tam sürümleri (birebir aynı kurulum için)
│  └─ .env.example       ← gizli ayarların şablonu (gerçek değerler .env'de, GitHub'a gitmez)
```

## Kurulum ve çalıştırma

**1. Paketleri kur** (bir kez, `backend/` içinde):

```powershell
pip install -r requirements.txt
```

Birebir aynı alt paket sürümlerini istersen: `pip install -r requirements-lock.txt`.

**2. `.env` dosyasını oluştur** (`backend/` içinde). `.env.example`'ı `.env` adıyla kopyala, sonra
anahtarı üret ve `.env`'deki `ADMIN_API_KEY=` satırına yapıştır. Anahtar boş, kısa (32 karakterden az)
ya da şablondaki örnek değerse yönetici işlemleri kapalı kalır; mağaza yine çalışır.

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

**3. Backend'i başlat** (`backend/` içinde):

```powershell
fastapi dev main.py
```

Backend `http://localhost:8000` adresinde açılır. İlk açılışta `knowledge_shop.db` oluşturulur ve
başlangıç kitapları eklenir. `http://localhost:8000/docs` endpoint'leri tarayıcıdan denemeyi sağlar.

**4. Frontend'i başlat** (ayrı terminalde, `frontend/` içinde):

```powershell
python -m http.server 5500 --bind 127.0.0.1
```

`--bind 127.0.0.1`: site yalnız bu bilgisayardan açılır, aynı ağdaki başkaları erişemez.

Tarayıcıda `http://localhost:5500`. Backend kapalıysa site uyarı gösterir ve sipariş verdirmez.

## API

Bütün gövdeler JSON. Hatalar `{"detail": "açıklama"}` biçiminde döner.

| # | Metot | Adres | Gövde | Cevap |
|---|---|---|---|---|
| 1 | GET | `/products` | — | Kitap listesi |
| 2 | GET | `/products?q=orwell` | — | Ad/yazar/açıklamada `q` geçen kitaplar |
| 3 | GET | `/products/{product_id}` | — | Tek kitap, yoksa **404** |
| 4 | GET | `/cart` | — | Sepet (kitap bilgileri ve toplamla) |
| 5 | POST | `/cart/items` | `{"product_id": 1, "quantity": 2}` | Güncel sepet |
| 6 | PATCH | `/cart/items/{product_id}` | `{"quantity": 3}` | Güncel sepet |
| 7 | DELETE | `/cart/items/{product_id}` | — | Güncel sepet |
| 8 | POST | `/orders` | `{"customer_name": "...", "address": "...", "note": null}` | Oluşan sipariş (ad/adres cevapta yok) |
| 9 | GET | `/orders` | — | Bu tarayıcının son 20 siparişi (ad/adres/not yok) |
| 10 | POST | `/products` 🔒 | yeni kitap | Eklenen kitap; **yalnız yönetici**, `X-API-Key` başlığı ister |

Hangi sepet olduğunu backend **çerezden** bilir. İlk sepete eklemede backend rastgele bir anahtar üretip
`HttpOnly` çerez olarak verir; frontend bu anahtarı göremez, adreslerde de geçmez. Sepet 30 gün yaşar.
Giriş/kayıt sistemi yok.

**Kurallar:**
- Olmayan ürün → 404. Sepette olmayan ürünü güncelleme/silme → 404.
- `quantity < 1` → 400. Stoktan fazlası sepete eklenemez → 400 `"Stokta yalnız 3 adet var."`
- Boş sepetle sipariş → 400. İsim/adres boş → 422.
- Sipariş oluşunca stok düşer, sepet boşalır. Aynı sepetle aynı anda gelen siparişlerden yalnız biri kaydedilir.
- `POST /products` anahtarsız ya da yanlış anahtarla → 401. Fiyat en çok iki ondalık → yoksa 422.
- Sınır dışı girdi (çok büyük sayı, çok uzun yazı) → 422. 16 KB'tan büyük istek → 413.
- Aynı IP'den dakikada 60'tan fazla yazma isteği → 429.

## Veritabanı

`backend/knowledge_shop.db` (SQLite). Sunucu ilk açılışta tabloları kendisi oluşturur.

| Tablo | Bir satırı ne demek | Önemli sütunlar |
|---|---|---|
| `products` | bir kitap | `id` (PRIMARY KEY), `price`, `stock` |
| `carts` | bir misafir sepeti | `id` = çerezdeki anahtarın SHA-256 özeti (anahtarın kendisi saklanmaz), `created_at` |
| `cart_items` | "şu sepette şu kitaptan şu kadar var" | `(cart_id, product_id)` birlikte PRIMARY KEY, `product_id` → `products.id` |
| `orders` | bir sipariş (kim, nereye, toplam, ne zaman) | `id`, `cart_id`, `total`, `created_at` |
| `order_items` | siparişteki bir kitap, sipariş anındaki fiyatla | `order_id` → `orders.id`, `price`, `quantity` |

Veritabanı dosyası her zaman `main.py`'nin yanında oluşur (terminal hangi klasörde açılırsa açılsın).
Sıfırlamak için sunucuyu kapatıp `knowledge_shop.db` dosyasını sil; açılışta 10 başlangıç kitabıyla yeniden kurulur.

## Güvenlik

**Sırlar**
- `ADMIN_API_KEY` yalnız `backend/.env` içinde; kod `os.getenv` ile okur. `.env` `.gitignore`'da olduğu
  için GitHub'a gitmez; repodaki `.env.example`'da değer yok.
- Anahtar boş, 32 karakterden kısa ya da şablon değeriyse yönetici işlemleri kapalı kalır. Doğru anahtar
  `secrets.compare_digest` ile karşılaştırılır (zamanlama saldırısına karşı).
- Frontend'de sır yok; frontend'i herkes F12 ile okuyabilir.

**Sepet ve sipariş sahipliği**
- Sepet kimliğini backend üretir (`secrets.token_urlsafe`), tarayıcıya `HttpOnly`, `SameSite=Strict`
  (canlıda `Secure`) çerez olarak verir. JavaScript çerezi okuyamaz; kimlik adreslerde geçmez.
- Veritabanında anahtarın yalnız SHA-256 özeti durur.
- Her sepet/sipariş işlemi yalnız çerezin sahibi olan sepet üzerinde çalışır. Sipariş listesi ve sipariş
  cevabı ad, adres ve not içermez. Kişisel veri taşıyan cevaplar `Cache-Control: no-store` ile döner.

**Veritabanı**
- SQL injection'a karşı bütün değerler `?` parametresiyle verilir; kullanıcı girdisi hiçbir zaman SQL metnine eklenmez.
- Fiyat ve toplam backend'de hesaplanır; istemciden gelen fiyata güvenilmez.
- Sipariş ve sepet değişiklikleri `BEGIN IMMEDIATE` ile kilitli tek işlemde yapılır: kontrol ve yazma
  arasına başka istek giremez. Aynı sepetle aynı anda gelen siparişlerden yalnız biri kaydedilir, stok bir
  kez düşer ve eksiye inemez. Aynı anda yapılan sepete eklemelerden hiçbiri kaybolmaz.

**İstek sınırları**
- Sayılara alt/üst sınır, yazılara uzunluk sınırı. 16 KB üstü istek reddedilir (413).
- Aynı IP'den dakikada en çok 60 yazma isteği (429). Sipariş listesi 20, ürün listesi 100 kayıtla sınırlı.

**Tarayıcı**
- CORS yalnız tanımlı frontend adreslerine izin verir (`FRONTEND_ORIGINS`).
- Frontend, backend'den gelen yazıları HTML olarak değil kaçırılmış metin olarak basar.
  Satır içi JavaScript yok; `Content-Security-Policy` script, görsel ve bağlantı kaynaklarını sınırlar.
- Backend'e ulaşılamazsa sipariş verilemez.

**Bilinen sınırlar** (internete açmadan önce):
- Kullanıcı hesabı yok. Çerezi silinen tarayıcı eski siparişlerini göremez.
- Kota bellekte tutulur ve sunucu yeniden başlayınca sıfırlanır; tek sunucu içindir. Ters vekil (nginx vb.)
  arkasında bütün istekler aynı IP'den görünür, kotayı orada uygulamak gerekir. 16 KB sınırı
  `Content-Length` başlığına bakar; gövde boyutunu ters vekilde de sınırla.
- Sipariş doğrulaması yok: geçerli bir sepetle verilen sipariş stoğu hemen düşer.
- Fiyatlar `REAL` (ondalıklı sayı) olarak tutulur. Gerçek ödeme alınacaksa kuruş cinsinden tam sayıya
  geçmek ve tablolara `CHECK` kuralları eklemek gerekir; bu, mevcut veritabanları için sürümlü bir şema
  geçişi (migration) ister.
- Yerelde HTTP kullanılıyor. Canlıda frontend ve API aynı alan adında, HTTPS arkasında olmalı (frontend
  canlıda `/api` adresine istek atar). `.env` ve veritabanı web kökünün dışında kalmalı. Yayına alınırsa
  `/docs` kapatılmalı.

**Bir anahtar yanlışlıkla GitHub'a giderse:** dosyayı silmek yetmez (git geçmişinde kalır), anahtarı
hemen değiştir. Commit atmadan önce `git status` ile listeye bak: `.env` görünüyorsa dur.
