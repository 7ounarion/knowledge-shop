// =====================================================================
//  api.js — Frontend ile backend arasındaki köprü.
//  Sitedeki bütün HTTP istekleri bu dosyadaki fonksiyonlardan geçer.
//
//  GÜVENLİK: Bu dosyaya şifre, API anahtarı ya da gizli değer konmaz.
//  Frontend kodu ziyaretçinin tarayıcısına gönderilir; herkes F12 ile
//  okuyabilir. Gizli değerler yalnız backend'de, .env dosyasında durur.
//  Aşağıdaki adres gizli değildir: "backend nerede" bilgisidir.
// =====================================================================

// Yerelde backend aynı bilgisayarın 8000 portunda. Canlıda aynı alan adının
// /api yolunda durur (ör. https://knowledgeshop.org/api).
const YEREL = ["localhost", "127.0.0.1"].includes(location.hostname);
const API_BASE = YEREL ? `${location.protocol}//${location.hostname}:8000` : "/api";

class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
  }
}

// Bütün istekler bu fonksiyondan geçer.
// credentials: "include" → tarayıcı sepet çerezini (HttpOnly) isteğe ekler.
// JavaScript çerezi göremez; yalnız tarayıcı taşır.
async function request(method, path, body) {
  const options = { method, headers: {}, credentials: "include" };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(API_BASE + path, options);
  } catch (networkError) {
    // Sunucu hiç cevap vermedi (kapalı ya da CORS engeli).
    throw new ApiError(0, "Sunucuya ulaşılamadı");
  }

  let data = null;
  if (res.status !== 204) {
    try { data = await res.json(); } catch { data = null; }
  }

  if (!res.ok) {
    // FastAPI hataları {"detail": ...} biçiminde döner.
    let detail = data?.detail ?? res.statusText;
    if (Array.isArray(detail)) {
      // 422 doğrulama hatası: Pydantic hangi alanın yanlış olduğunu söyler.
      detail = detail.map((d) => `${(d.loc || []).join(".")}: ${d.msg}`).join(" | ");
    }
    throw new ApiError(res.status, String(detail));
  }
  return data;
}

const api = {
  // GET /products            → ürün listesi
  // GET /products?q=orwell   → ad/yazar/açıklamada "orwell" geçenler
  listProducts: (q) => request("GET", "/products" + (q ? `?q=${encodeURIComponent(q)}` : "")),

  // GET /products/{id}       → tek ürün (yoksa 404)
  getProduct: (id) => request("GET", `/products/${id}`),

  // Sepet kimliği adreste yok: backend hangi sepet olduğunu çerezden bilir.
  // GET /cart                → sepetin içeriği
  getCart: () => request("GET", "/cart"),

  // POST /cart/items         gövde: {"product_id": 1, "quantity": 2}
  addToCart: (productId, quantity) =>
    request("POST", "/cart/items", { product_id: productId, quantity }),

  // PATCH /cart/items/{product_id}   gövde: {"quantity": 3}
  updateCartItem: (productId, quantity) =>
    request("PATCH", `/cart/items/${productId}`, { quantity }),

  // DELETE /cart/items/{product_id}
  removeCartItem: (productId) => request("DELETE", `/cart/items/${productId}`),

  // POST /orders   gövde: {"customer_name": "...", "address": "...", "note": "..."}
  // Ödeme yok: sipariş kaydedilir, stok düşer, sepet boşalır.
  createOrder: (order) => request("POST", "/orders", order),

  // GET /orders              → bu tarayıcının son siparişleri
  listOrders: () => request("GET", "/orders"),
};
