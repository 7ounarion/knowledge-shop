import hashlib
import os
import secrets
import sqlite3
import time

from collections import defaultdict, deque
from datetime import datetime, timedelta

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Header, Path, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# Gizli anahtar .env dosyasından okunur, kodda yazmaz.
load_dotenv()
ADMIN_API_KEY = (os.getenv("ADMIN_API_KEY") or "").strip()

# GÜVENLİK: anahtar boşsa, şablondaki örnek değerse ya da kısaysa yönetici işlemleri
# tamamen kapalı kalır. Böylece .env'i doldurmayı unutan biri herkese açık bir
# anahtarla mağazayı açık bırakmış olmaz.
ORNEK_ANAHTARLAR = {"buraya-uzun-rastgele-bir-deger"}
YONETICI_ACIK = len(ADMIN_API_KEY) >= 32 and ADMIN_API_KEY not in ORNEK_ANAHTARLAR

app = FastAPI()

# ---------------------------------------------------------------
# GÜVENLİK KATMANI (her istek önce buradan geçer)
# ---------------------------------------------------------------
EN_BUYUK_GOVDE = 16 * 1024      # 16 KB: bizim en büyük isteğimiz bile bunun çok altında
YAZMA_SINIRI = 60               # aynı IP dakikada en çok 60 yazma isteği atabilir
yazma_gecmisi = defaultdict(deque)

@app.middleware("http")
async def guvenlik_katmani(request: Request, call_next):
    # 1) Çok büyük gövdeyi okumadan reddet.
    uzunluk = request.headers.get("content-length")
    if uzunluk is not None and (not uzunluk.isdigit() or int(uzunluk) > EN_BUYUK_GOVDE):
        return JSONResponse(status_code=413, content={"detail": "İstek çok büyük."})

    # 2) Yazma isteklerine kota (rate limit): son 60 saniyedeki istekler sayılır.
    if request.method in ("POST", "PATCH", "DELETE"):
        ip = request.client.host if request.client else "?"
        simdi = time.monotonic()
        gecmis = yazma_gecmisi[ip]
        while gecmis and simdi - gecmis[0] > 60:
            gecmis.popleft()
        if len(gecmis) >= YAZMA_SINIRI:
            return JSONResponse(
                status_code=429,
                content={"detail": "Çok fazla istek. Bir dakika sonra tekrar dene."},
                headers={"Retry-After": "60"},
            )
        gecmis.append(simdi)
        if len(yazma_gecmisi) > 10_000:   # bellek şişmesin
            yazma_gecmisi.clear()

    cevap = await call_next(request)
    cevap.headers["X-Content-Type-Options"] = "nosniff"
    # Sepet ve sipariş kişiye özel: tarayıcı ya da aradaki sunucular saklamasın.
    if request.url.path.startswith(("/cart", "/orders")):
        cevap.headers["Cache-Control"] = "no-store"
    return cevap

# Sadece bizim frontend tarayıcıdan istek atabilsin.
# allow_credentials=True: tarayıcı sepet çerezini isteğe ekleyebilsin.
# (CORS en son eklendiği için en dışta çalışır; 413/429 cevapları da CORS başlığı alır.)
FRONTEND_ORIGINS = os.getenv("FRONTEND_ORIGINS") or "http://localhost:5500,http://127.0.0.1:5500"
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in FRONTEND_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
)

# SQLite tam sayıları 64 bit tutar; çok büyük sayı gelirse çökmesin diye sınır koyuyoruz.
EN_BUYUK_ID = 1_000_000_000

# Veritabanı ilk kez oluşturulurken products tablosuna bunlar eklenir.
baslangic_kitaplari = [
    {
        "id": 1,
        "name": "Sapiens",
        "author": "Yuval Noah Harari",
        "description": "İnsan türünün avcı-toplayıcılıktan bugüne kısa tarihi.",
        "price": 245.0,
        "image_url": "https://covers.openlibrary.org/b/id/8634250-L.jpg",
        "stock": 7,
    },
    {
        "id": 2,
        "name": "1984",
        "author": "George Orwell",
        "description": "Büyük Birader seni izliyor. Gözetim toplumu üzerine klasik distopya.",
        "price": 120.0,
        "image_url": "https://covers.openlibrary.org/b/id/7222246-L.jpg",
        "stock": 12,
    },
    {
        "id": 3,
        "name": "Suç ve Ceza",
        "author": "Fyodor Dostoyevski",
        "description": "Raskolnikov'un işlediği suç ve vicdanıyla hesaplaşması.",
        "price": 180.0,
        "image_url": "https://covers.openlibrary.org/b/id/15183762-L.jpg",
        "stock": 4,
    },
    {
        "id": 4,
        "name": "Küçük Prens",
        "author": "Antoine de Saint-Exupéry",
        "description": "Çocuklar için yazılmış, en çok büyüklere dokunan kitap.",
        "price": 85.0,
        "image_url": "https://covers.openlibrary.org/b/id/10708272-L.jpg",
        "stock": 20,
    },
    {
        "id": 5,
        "name": "Hızlı ve Yavaş Düşünme",
        "author": "Daniel Kahneman",
        "description": "Zihnin iki sistemi ve karar verirken yaptığımız hatalar.",
        "price": 260.0,
        "image_url": "https://covers.openlibrary.org/b/id/13290711-L.jpg",
        "stock": 3,
    },
    {
        "id": 6,
        "name": "Otomatik Portakal",
        "author": "Anthony Burgess",
        "description": "Suç'a meyleden birini nasıl iyileştirirsin?",
        "price": 270.0,
        "image_url": "https://covers.openlibrary.org/b/id/14430663-L.jpg",
        "stock": 10,
    },
    {
        "id": 7,
        "name": "Clean Code",
        "author": "Robert C. Martin",
        "description": "Okunabilir, bakımı kolay kod yazmanın el kitabı.",
        "price": 450.0,
        "image_url": "https://covers.openlibrary.org/b/id/8065615-L.jpg",
        "stock": 7,
    },
    {
        "id": 8,
        "name": "Zamanın Kısa Tarihi",
        "author": "Stephen Hawking",
        "description": "Büyük Patlama'dan kara deliklere evrenin hikâyesi.",
        "price": 160.0,
        "image_url": "https://covers.openlibrary.org/b/id/14589690-L.jpg",
        "stock": 6,
    },
    {
        "id": 9,
        "name": "Saatleri Ayarlama Enstitüsü",
        "author": "Ahmet Hamdi Tanpınar",
        "description": "Bürokrasi ve modernleşme üzerine ironik bir roman.",
        "price": 190.0,
        "image_url": "https://covers.openlibrary.org/b/id/12354821-L.jpg",
        "stock": 5,
    },
    {
        "id": 10,
        "name": "The Origin of Species",
        "author": "Charles Darwin",
        "description": "Canlıların kökenine atılan tarihteki ilk detaylı bakış",
        "price": 800.0,
        "image_url": "https://covers.openlibrary.org/b/id/12621749-L.jpg",
        "stock": 6,
    },
]

# ---------------------------------------------------------------
# VERİTABANI
# ---------------------------------------------------------------
# Dosya her zaman main.py'nin yanında durur; terminal hangi klasörde açılırsa açılsın
# yanlışlıkla ikinci, boş bir mağaza oluşmaz.
KLASOR = os.path.dirname(os.path.abspath(__file__))
VERITABANI = os.path.join(KLASOR, "knowledge_shop.db")

def baglan():
    baglanti = sqlite3.connect(VERITABANI)
    baglanti.row_factory = sqlite3.Row
    # SQLite FOREIGN KEY kurallarını varsayılan olarak denetlemez, açıyoruz.
    baglanti.execute("PRAGMA foreign_keys = ON")
    return baglanti

SEPET_OMRU_GUN = 30

def tablolari_kur():
    baglanti = baglan()

    # Kitaplar
    baglanti.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            author TEXT NOT NULL,
            description TEXT NOT NULL,
            price REAL NOT NULL,
            image_url TEXT NOT NULL,
            stock INTEGER NOT NULL
        )
    """)

    # Sepetler: sunucunun verdiği misafir oturumları.
    # id = tarayıcı çerezindeki gizli anahtarın SHA-256 özeti. Anahtarın kendisi
    # veritabanında durmaz; dosya sızsa bile kimse o özetten çerezi geri üretemez.
    baglanti.execute("""
        CREATE TABLE IF NOT EXISTS carts (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL
        )
    """)

    # Sepetteki ürünler: her satır "şu sepette şu kitaptan şu kadar var"
    # PRIMARY KEY (cart_id, product_id): aynı sepette aynı kitap iki satır olamaz.
    baglanti.execute("""
        CREATE TABLE IF NOT EXISTS cart_items (
            cart_id TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            PRIMARY KEY (cart_id, product_id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    # Siparişler: siparişin kendisi (kim, nereye, toplam, ne zaman)
    baglanti.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            cart_id TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            address TEXT NOT NULL,
            note TEXT,
            total REAL NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    # Siparişin satırları: o siparişte hangi kitaptan kaç tane, o anki fiyatla
    baglanti.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            quantity INTEGER NOT NULL,
            line_total REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    # İndeks: kitabın sonundaki dizin gibi. "Bu sepetin siparişleri" sorusu bütün
    # tabloyu baştan sona taramadan cevaplanır; sipariş sayısı artınca fark büyür.
    baglanti.execute("CREATE INDEX IF NOT EXISTS idx_orders_cart ON orders(cart_id, id)")
    baglanti.execute("CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id)")

    # Süresi dolan sepetleri ve hiçbir oturuma ait olmayan sepet satırlarını temizle.
    sinir = (datetime.now() - timedelta(days=SEPET_OMRU_GUN)).isoformat(timespec="seconds")
    baglanti.execute("DELETE FROM carts WHERE created_at < ?", (sinir,))
    baglanti.execute("DELETE FROM cart_items WHERE cart_id NOT IN (SELECT id FROM carts)")

    # Tablo boşsa (ilk açılış) başlangıç kitaplarını ekle
    sayi = baglanti.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    if sayi == 0:
        for k in baslangic_kitaplari:
            baglanti.execute(
                "INSERT INTO products (name, author, description, price, image_url, stock) VALUES (?, ?, ?, ?, ?, ?)",
                (k["name"], k["author"], k["description"], k["price"], k["image_url"], k["stock"]),
            )

    baglanti.commit()
    baglanti.close()

tablolari_kur()

# ---------------------------------------------------------------
# SEPET OTURUMU (çerez)
# ---------------------------------------------------------------
# Sepet kimliğini SUNUCU üretir ve tarayıcıya HttpOnly çerez olarak verir.
# Böylece kimliği tahmin etmek ya da adresten (URL) kopyalamak mümkün olmaz:
#   - HttpOnly: sayfadaki JavaScript çerezi okuyamaz (XSS olsa bile çalınamaz).
#   - SameSite=Strict: başka bir site, ziyaretçinin tarayıcısı üzerinden bu çerezle istek atamaz.
#   - Secure: canlıda yalnız HTTPS üzerinden gönderilir.
# Çerez adreste görünmez, sunucu erişim kayıtlarına düşmez.
CEREZ_ADI = "sepet"

def ozet(anahtar):
    # Tek yönlü özet: anahtardan özet çıkar, özetten anahtar çıkmaz.
    return hashlib.sha256(anahtar.encode()).hexdigest()

def mevcut_sepet(request: Request):
    # Çerezde geçerli ve süresi dolmamış bir sepet varsa onun kimliğini döndürür, yoksa None.
    anahtar = request.cookies.get(CEREZ_ADI)
    if anahtar is None or len(anahtar) > 100:
        return None
    sinir = (datetime.now() - timedelta(days=SEPET_OMRU_GUN)).isoformat(timespec="seconds")
    baglanti = baglan()
    satir = baglanti.execute(
        "SELECT id FROM carts WHERE id = ? AND created_at >= ?", (ozet(anahtar), sinir)
    ).fetchone()
    baglanti.close()
    if satir is None:
        return None
    return satir["id"]

def sepet_gerekli(request: Request, response: Response):
    # Yazma işlemleri için: sepet yoksa yenisini açar ve çerezini cevaba ekler.
    kimlik = mevcut_sepet(request)
    if kimlik is not None:
        return kimlik

    anahtar = secrets.token_urlsafe(32)
    kimlik = ozet(anahtar)
    baglanti = baglan()
    baglanti.execute(
        "INSERT INTO carts (id, created_at) VALUES (?, ?)",
        (kimlik, datetime.now().isoformat(timespec="seconds")),
    )
    baglanti.commit()
    baglanti.close()

    yerel = request.url.hostname in ("localhost", "127.0.0.1")
    response.set_cookie(
        CEREZ_ADI, anahtar,
        max_age=SEPET_OMRU_GUN * 24 * 60 * 60,
        httponly=True,
        samesite="strict",
        secure=not yerel,
        path="/",
    )
    return kimlik

# ---------------------------------------------------------------
# YARDIMCI FONKSİYONLAR
# ---------------------------------------------------------------
def kitap_bul(product_id):
    baglanti = baglan()
    satir = baglanti.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    baglanti.close()
    if satir is None:
        return None
    return dict(satir)

def sepetteki_adet(baglanti, cart_id, product_id):
    # Sepette bu kitaptan kaç tane var? Hiç yoksa 0.
    # Bağlantıyı çağıran verir: böylece okuma ve yazma AYNI işlemin içinde kalır.
    satir = baglanti.execute(
        "SELECT quantity FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, product_id),
    ).fetchone()
    if satir is None:
        return 0
    return satir["quantity"]

def sepet_hesapla(baglanti, cart_id):
    # Sepeti kitap bilgileriyle birleştirip (JOIN) siteye gidecek hale getirir.
    # Fiyat ve toplam backend'de hesaplanır; frontend'den gelen fiyata güvenmeyiz.
    satirlar = baglanti.execute(
        """
        SELECT cart_items.product_id, cart_items.quantity,
               products.name, products.price, products.image_url, products.stock
        FROM cart_items
        INNER JOIN products ON products.id = cart_items.product_id
        WHERE cart_items.cart_id = ?
        """,
        (cart_id,),
    ).fetchall()

    urunler = []
    toplam = 0
    for s in satirlar:
        # Önce satırı kuruşa yuvarla, sonra topla: ekrandaki satırların toplamı genel toplamla aynı olur.
        satir_toplami = round(s["price"] * s["quantity"], 2)
        toplam = toplam + satir_toplami
        urunler.append({
            "product_id": s["product_id"],
            "name": s["name"],
            "price": s["price"],
            "image_url": s["image_url"],
            "stock": s["stock"],
            "quantity": s["quantity"],
            "line_total": satir_toplami,
        })
    return {"items": urunler, "total": round(toplam, 2)}

def sepet_gorunumu(cart_id):
    baglanti = baglan()
    sepet = sepet_hesapla(baglanti, cart_id)
    baglanti.close()
    return sepet

# ---------------------------------------------------------------
# İSTEK ŞABLONLARI
# ---------------------------------------------------------------
# Field(...) alanlara sınır koyar; sınırı aşan istek fonksiyona hiç girmeden 422 alır.
# ge = en az (greater or equal), le = en çok (less or equal), max_length = en uzun yazı.
class SepeteEkle(BaseModel):
    product_id: int = Field(ge=1, le=EN_BUYUK_ID)
    quantity: int = Field(le=1000)

class AdetGuncelle(BaseModel):
    quantity: int = Field(le=1000)

class SiparisOlustur(BaseModel):
    customer_name: str = Field(max_length=100)
    address: str = Field(max_length=300)
    note: str | None = Field(default=None, max_length=500)

class YeniKitap(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    author: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=2000)
    price: float = Field(gt=0, le=100_000)
    image_url: str = Field(pattern=r"^https://", max_length=500)
    stock: int = Field(ge=0, le=100_000)

# ---------------------------------------------------------------
# GENEL
# ---------------------------------------------------------------
@app.get("/")
def ana_sayfa():
    return {"mesaj": "Knowledge Shop Sanırım Çalışıyor!"}

@app.get("/hakkinda")
def hakkinda():
    return {"magaza": "Knowledge Shop", "kurulus_yili": 2026, "kurucu": "Yunus", "sehir": "Eskişehir"}

# ---------------------------------------------------------------
# KİTAPLAR
# ---------------------------------------------------------------
URUN_LIMITI = 100   # tek cevapta en çok bu kadar kitap

@app.get("/products")
def kitaplari_getir(q: str | None = Query(default=None, max_length=100)):
    baglanti = baglan()
    if q is None:
        satirlar = baglanti.execute(
            "SELECT * FROM products ORDER BY id LIMIT ?", (URUN_LIMITI,)
        ).fetchall()
    else:
        kalip = "%" + q + "%"
        satirlar = baglanti.execute(
            "SELECT * FROM products WHERE name LIKE ? OR author LIKE ? OR description LIKE ? ORDER BY id LIMIT ?",
            (kalip, kalip, kalip, URUN_LIMITI),
        ).fetchall()
    baglanti.close()

    sonuc = []
    for s in satirlar:
        sonuc.append(dict(s))
    return sonuc

@app.get("/products/{product_id}")
def kitap_getir(product_id: int = Path(ge=1, le=EN_BUYUK_ID)):
    kitap = kitap_bul(product_id)
    if kitap is None:
        raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
    return kitap

@app.post("/products")
def kitap_ekle(istek: YeniKitap, x_api_key: str | None = Header(default=None)):
    # Yalnız yönetici: X-API-Key başlığı .env'deki anahtarla aynı olmalı.
    if not YONETICI_ACIK or x_api_key is None or not secrets.compare_digest(x_api_key, ADMIN_API_KEY):
        raise HTTPException(status_code=401, detail="Yetkisiz.")
    # Fiyat en çok iki ondalık (kuruş) olabilir: 12.345 TL diye bir şey yok.
    if round(istek.price, 2) != istek.price:
        raise HTTPException(status_code=422, detail="Fiyat en çok iki ondalık basamak olabilir.")

    baglanti = baglan()
    imlec = baglanti.execute(
        "INSERT INTO products (name, author, description, price, image_url, stock) VALUES (?, ?, ?, ?, ?, ?)",
        (istek.name, istek.author, istek.description, istek.price, istek.image_url, istek.stock),
    )
    baglanti.commit()
    yeni_id = imlec.lastrowid
    baglanti.close()
    return kitap_bul(yeni_id)

# ---------------------------------------------------------------
# SEPET
# ---------------------------------------------------------------
# Adreste artık sepet kimliği yok: hangi sepet olduğunu sunucu çerezden bilir.
# "BEGIN IMMEDIATE": SQLite'a "şimdi yazacağım, başkası araya girmesin" demek.
# Kontrol (stok yeter mi?) ve yazma aynı kilitli işlemde yapılır; aynı anda gelen
# iki istek birbirinin sonucunu ezemez. commit edilmeden kapanan bağlantı her şeyi geri alır.
@app.get("/cart")
def sepeti_getir(kimlik: str | None = Depends(mevcut_sepet)):
    if kimlik is None:
        return {"items": [], "total": 0}
    return sepet_gorunumu(kimlik)

@app.post("/cart/items")
def sepete_ekle(istek: SepeteEkle, kimlik: str = Depends(sepet_gerekli)):
    if istek.quantity < 1:
        raise HTTPException(status_code=400, detail="Adet en az 1 olmalı.")

    baglanti = baglan()
    try:
        baglanti.execute("BEGIN IMMEDIATE")

        #1 Kitap var mı?
        kitap = baglanti.execute("SELECT stock FROM products WHERE id = ?", (istek.product_id,)).fetchone()
        if kitap is None:
            raise HTTPException(status_code=404, detail="Kitap bulunamadı.")

        #2 Sepetteki + yeni eklenen stoğu geçmesin
        mevcut = sepetteki_adet(baglanti, kimlik, istek.product_id)
        if mevcut + istek.quantity > kitap["stock"]:
            raise HTTPException(status_code=400, detail=f"Stokta yalnız {kitap['stock']} adet var.")

        #3 Kitap sepette yoksa yeni satır ekle, varsa adedini arttır (tek komutla: UPSERT)
        baglanti.execute(
            """
            INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?)
            ON CONFLICT (cart_id, product_id) DO UPDATE SET quantity = quantity + excluded.quantity
            """,
            (kimlik, istek.product_id, istek.quantity),
        )
        baglanti.commit()
        return sepet_hesapla(baglanti, kimlik)
    finally:
        baglanti.close()

@app.patch("/cart/items/{product_id}")
def adet_guncelle(istek: AdetGuncelle,
                  product_id: int = Path(ge=1, le=EN_BUYUK_ID),
                  kimlik: str | None = Depends(mevcut_sepet)):
    if istek.quantity < 1:
        raise HTTPException(status_code=400, detail="Adet en az 1 olmalı.")
    if kimlik is None:
        raise HTTPException(status_code=404, detail="Sepette bu kitap bulunamadı.")

    baglanti = baglan()
    try:
        baglanti.execute("BEGIN IMMEDIATE")
        kitap = baglanti.execute("SELECT stock FROM products WHERE id = ?", (product_id,)).fetchone()
        if kitap is None:
            raise HTTPException(status_code=404, detail="Kitap bulunamadı.")
        if istek.quantity > kitap["stock"]:
            raise HTTPException(status_code=400, detail=f"Stokta yalnız {kitap['stock']} adet var.")

        imlec = baglanti.execute(
            "UPDATE cart_items SET quantity = ? WHERE cart_id = ? AND product_id = ?",
            (istek.quantity, kimlik, product_id),
        )
        # rowcount: komutun değiştirdiği satır sayısı. 0 ise o kitap sepette yok.
        if imlec.rowcount == 0:
            raise HTTPException(status_code=404, detail="Sepette bu kitap bulunamadı.")
        baglanti.commit()
        return sepet_hesapla(baglanti, kimlik)
    finally:
        baglanti.close()

@app.delete("/cart/items/{product_id}")
def sepetten_sil(product_id: int = Path(ge=1, le=EN_BUYUK_ID),
                 kimlik: str | None = Depends(mevcut_sepet)):
    if kimlik is None:
        raise HTTPException(status_code=404, detail="Bu kitap sepette yok.")

    baglanti = baglan()
    try:
        imlec = baglanti.execute(
            "DELETE FROM cart_items WHERE cart_id = ? AND product_id = ?",
            (kimlik, product_id),
        )
        if imlec.rowcount == 0:
            raise HTTPException(status_code=404, detail="Bu kitap sepette yok.")
        baglanti.commit()
        return sepet_hesapla(baglanti, kimlik)
    finally:
        baglanti.close()

# ---------------------------------------------------------------
# SİPARİŞ
# ---------------------------------------------------------------
@app.post("/orders")
def siparis_olustur(istek: SiparisOlustur, kimlik: str | None = Depends(mevcut_sepet)):
    #1 İsim ve adres boş olamaz
    if istek.customer_name.strip() == "" or istek.address.strip() == "":
        raise HTTPException(status_code=422, detail="İsim ve adres zorunlu.")
    if kimlik is None:
        raise HTTPException(status_code=400, detail="Sepet boş.")

    zaman = datetime.now().isoformat(timespec="seconds")
    baglanti = baglan()
    try:
        # GÜVENLİK (yarış durumu): sepeti okumadan ÖNCE yazma kilidini al. Aynı sepetle
        # aynı anda iki sipariş gelirse ikincisi birincinin bitmesini bekler, sonra
        # sepeti boş bulur. Sonuç: tek sipariş, tek stok düşüşü.
        baglanti.execute("BEGIN IMMEDIATE")

        #2 Sepet boş olamaz (aynı bağlantıda, kilidin içinde okunur)
        sepet = sepet_hesapla(baglanti, kimlik)
        if len(sepet["items"]) == 0:
            raise HTTPException(status_code=400, detail="Sepet boş.")

        #3 Stoğu düş. "AND stock >= ?" ikinci bir emniyet: stok asla eksiye düşmez.
        for urun in sepet["items"]:
            imlec = baglanti.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                (urun["quantity"], urun["product_id"], urun["quantity"]),
            )
            if imlec.rowcount == 0:
                raise HTTPException(status_code=400, detail=f"{urun['name']} için stok yetersiz.")

        #4 Siparişi ve satırlarını yaz, sepeti boşalt; hepsi tek commit.
        imlec = baglanti.execute(
            "INSERT INTO orders (cart_id, customer_name, address, note, total, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (kimlik, istek.customer_name.strip(), istek.address.strip(), istek.note,
             sepet["total"], "alındı", zaman),
        )
        siparis_id = imlec.lastrowid

        for urun in sepet["items"]:
            baglanti.execute(
                "INSERT INTO order_items (order_id, product_id, name, price, quantity, line_total) VALUES (?, ?, ?, ?, ?, ?)",
                (siparis_id, urun["product_id"], urun["name"], urun["price"], urun["quantity"], urun["line_total"]),
            )

        baglanti.execute("DELETE FROM cart_items WHERE cart_id = ?", (kimlik,))
        baglanti.commit()
    finally:
        # try içinde ne olursa olsun (hata dahil) bağlantı kapanır; commit edilmemiş her şey geri alınır.
        baglanti.close()

    # Cevapta ad ve adres yok: müşteri onları zaten biliyor, ikinci kopyaya gerek yok.
    satirlar = []
    for u in sepet["items"]:
        satirlar.append({
            "product_id": u["product_id"],
            "name": u["name"],
            "price": u["price"],
            "quantity": u["quantity"],
            "line_total": u["line_total"],
        })
    return {"id": siparis_id, "status": "alındı", "total": sepet["total"], "created_at": zaman, "items": satirlar}

SIPARIS_LIMITI = 20   # "Siparişlerim" en son 20 siparişi gösterir

@app.get("/orders")
def siparisleri_getir(kimlik: str | None = Depends(mevcut_sepet)):
    if kimlik is None:
        return []

    # İki sorgu: önce siparişler, sonra bu siparişlerin bütün satırları birden.
    # Ad, adres ve not listede yok: ekranın ihtiyacı sipariş no, tarih, toplam ve kitaplar.
    baglanti = baglan()
    siparisler = baglanti.execute(
        "SELECT id, status, total, created_at FROM orders WHERE cart_id = ? ORDER BY id DESC LIMIT ?",
        (kimlik, SIPARIS_LIMITI),
    ).fetchall()
    satirlar = baglanti.execute(
        """
        SELECT order_id, product_id, name, price, quantity, line_total FROM order_items
        WHERE order_id IN (SELECT id FROM orders WHERE cart_id = ? ORDER BY id DESC LIMIT ?)
        """,
        (kimlik, SIPARIS_LIMITI),
    ).fetchall()
    baglanti.close()

    sonuc = []
    siparis_sozlugu = {}
    for s in siparisler:
        siparis = dict(s)
        siparis["items"] = []
        sonuc.append(siparis)
        siparis_sozlugu[s["id"]] = siparis
    for satir in satirlar:
        bilgi = dict(satir)
        siparis_sozlugu[bilgi.pop("order_id")]["items"].append(bilgi)
    return sonuc
