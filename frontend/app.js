// =====================================================================
//  app.js — Arayüz mantığı. Backend'le konuşmak için yalnız `api`
//  nesnesini (api.js) kullanır. Sepet kimliğini backend üretir ve
//  HttpOnly çerezde tutar; frontend onu hiç görmez.
// =====================================================================

const $ = (sel) => document.querySelector(sel);
const money = (n) => Number(n || 0).toLocaleString("tr-TR", { style: "currency", currency: "TRY" });
// Backend'den gelen yazılar HTML olarak değil düz metin olarak basılır (XSS'e karşı).
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

let products = [];      // son yüklenen ürün listesi
let cart = { items: [], total: 0 };

// ---------- Küçük yardımcılar ----------
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), 3200);
}
function showError(e) {
  const code = e.status ? `[${e.status}] ` : "";
  toast(code + e.message, true);
}
function imageHtml(url, name, cls = "thumb") {
  const initial = (name || "?").trim()[0] || "?";
  // Fotoğraf yoksa ya da yüklenemezse çizgili kutu + baş harf gösterilir.
  // Satır içi onerror kodu YOK: yedek kutuyu aşağıdaki olay dinleyicisi textContent ile kurar.
  return url
    ? `<img class="${cls}" src="${esc(url)}" alt="${esc(name)}" data-fallback="${esc(initial)}">`
    : `<div class="${cls} placeholder">${esc(initial)}</div>`;
}
// Görsel yüklenemezse (error olayı kabarcıklanmaz, bu yüzden "capture" = true).
document.addEventListener("error", (ev) => {
  const img = ev.target;
  if (!(img instanceof HTMLImageElement) || img.dataset.fallback === undefined) return;
  const kutu = document.createElement("div");
  kutu.className = img.className + " placeholder";
  kutu.textContent = img.dataset.fallback; // HTML olarak değil, düz yazı olarak
  img.replaceWith(kutu);
}, true);

// ---------- Ürünler ----------
// Hızlı yazarken eski arama cevabı yenisinden sonra gelirse ekranı ezmesin.
let sonArama = 0;
async function loadProducts(q = "") {
  const no = ++sonArama;
  try {
    const sonuc = await api.listProducts(q);
    if (no !== sonArama) return; // daha yeni bir arama başladı, bu cevap eskidi
    products = sonuc;
    renderProducts();
  } catch (e) { if (no === sonArama) showError(e); }
}

function renderProducts() {
  const box = $("#products");
  $("#empty-products").hidden = products.length > 0;
  box.innerHTML = products.map((p) => {
    const out = (p.stock ?? 1) <= 0;
    return `
      <article class="card">
        <button type="button" class="cover-btn" data-open="${p.id}" aria-label="${esc(p.name)} ayrıntıları">${imageHtml(p.image_url, p.name)}</button>
        <div class="body">
          <h3>${esc(p.name)}</h3>
          ${p.author ? `<div class="author">${esc(p.author)}</div>` : ""}
          <div class="muted small">${esc(p.description)}</div>
          <div class="stock ${out ? "out" : ""}">${out ? "Tükendi" : p.stock != null ? `Stok: ${p.stock}` : ""}</div>
          <div class="row">
            <span class="price">${money(p.price)}</span>
            <button class="primary" data-add="${p.id}" ${out ? "disabled" : ""}>Sepete ekle</button>
          </div>
        </div>
      </article>`;
  }).join("");
}

async function openProduct(id) {
  try {
    const p = await api.getProduct(id);
    const out = (p.stock ?? 1) <= 0;
    $("#product-detail").innerHTML = `
      <div class="detail">
        ${imageHtml(p.image_url, p.name)}
        <div>
          <h2 style="margin-top:0">${esc(p.name)}</h2>
          ${p.author ? `<p class="author">${esc(p.author)}</p>` : ""}
          <p class="muted">${esc(p.description)}</p>
          <p class="price" style="font-size:1.3rem">${money(p.price)}</p>
          <p class="stock ${out ? "out" : ""}">${out ? "Tükendi" : `Stok: ${p.stock ?? "?"}`}</p>
          <div class="qty">
            <button type="button" data-step="-1">−</button>
            <input id="detail-qty" type="number" min="1" value="1" />
            <button type="button" data-step="1">+</button>
          </div>
          <p><button class="primary" id="detail-add" ${out ? "disabled" : ""}>Sepete ekle</button></p>
        </div>
      </div>`;
    const qty = $("#detail-qty");
    $("#product-detail").querySelectorAll("[data-step]").forEach((b) =>
      b.addEventListener("click", () => (qty.value = Math.max(1, Number(qty.value) + Number(b.dataset.step))))
    );
    $("#detail-add").addEventListener("click", async () => {
      if (await addToCart(p.id, Number(qty.value))) $("#product-dialog").close();
    });
    $("#product-dialog").showModal();
  } catch (e) { showError(e); }
}

// ---------- Sepet ----------
// Backend eksik alan dönerse (ör. sadece product_id + quantity) ürün listesinden tamamlarız.
function normalizeCart(data) {
  const items = (data?.items || []).map((i) => {
    const p = products.find((x) => x.id === i.product_id) || {};
    const price = i.price ?? p.price ?? 0;
    return {
      product_id: i.product_id,
      quantity: i.quantity,
      name: i.name ?? p.name ?? `Ürün #${i.product_id}`,
      image_url: i.image_url ?? p.image_url,
      price,
      line_total: i.line_total ?? price * i.quantity,
    };
  });
  const total = data?.total ?? items.reduce((s, i) => s + i.line_total, 0);
  return { items, total };
}

async function refreshCart() {
  try {
    cart = normalizeCart(await api.getCart());
    renderCart();
  } catch (e) {
    if (e.status === 404) { cart = { items: [], total: 0 }; renderCart(); } // henüz sepet yok
    else showError(e);
  }
}

async function addToCart(productId, quantity = 1) {
  try {
    const data = await api.addToCart(productId, quantity);
    if (data && data.items) { cart = normalizeCart(data); renderCart(); } else await refreshCart();
    toast("Sepete eklendi");
    return true;
  } catch (e) { showError(e); return false; }
}

async function changeQty(productId, quantity) {
  try {
    const data = quantity < 1
      ? await api.removeCartItem(productId)
      : await api.updateCartItem(productId, quantity);
    if (data && data.items) { cart = normalizeCart(data); renderCart(); } else await refreshCart();
  } catch (e) { showError(e); await refreshCart(); }
}

function renderCart() {
  const count = cart.items.reduce((s, i) => s + i.quantity, 0);
  $("#cart-count").textContent = count;
  $("#cart-total").textContent = money(cart.total);
  $("#checkout-form button[type=submit]").disabled = count === 0 || isOffline || siparisGonderiliyor;
  $("#cart-items").innerHTML = cart.items.length
    ? cart.items.map((i) => `
        <div class="cart-item">
          ${imageHtml(i.image_url, i.name)}
          <div>
            <div class="name">${esc(i.name)}</div>
            <div class="muted small">${money(i.price)} × ${i.quantity} = <strong>${money(i.line_total)}</strong></div>
            <button class="link" data-remove="${i.product_id}">Kaldır</button>
          </div>
          <div class="qty">
            <button data-qty="${i.product_id}" data-to="${i.quantity - 1}">−</button>
            <span>${i.quantity}</span>
            <button data-qty="${i.product_id}" data-to="${i.quantity + 1}">+</button>
          </div>
        </div>`).join("")
    : `<p class="muted center" style="margin-top:2rem">Sepetin boş.</p>`;
}

function openCart(open = true) {
  $("#cart-drawer").classList.toggle("open", open);
  $("#cart-drawer").setAttribute("aria-hidden", String(!open));
  $("#backdrop").hidden = !open;
}

// ---------- Sipariş ----------
let isOffline = false;  // sunucuya ulaşılamadıysa sipariş verilemez
// Sipariş giderken düğme kilitli: çift tıklama iki istek göndermesin.
let siparisGonderiliyor = false;
async function checkout(form) {
  if (siparisGonderiliyor) return;
  const fd = new FormData(form);
  const order = {
    customer_name: fd.get("customer_name").trim(),
    address: fd.get("address").trim(),
    note: fd.get("note").trim() || null,
  };
  siparisGonderiliyor = true;
  renderCart();
  try {
    const created = await api.createOrder(order);
    form.reset();
    openCart(false);
    $("#success-body").innerHTML = `
      <h2 class="ok" style="margin-top:0">Sipariş alındı 🎉</h2>
      <p>Sipariş no: <strong>#${esc(created?.id ?? "?")}</strong></p>
      <p>Toplam: <strong>${money(created?.total)}</strong></p>
      <p class="muted small">Ödeme alınmadı; sipariş kaydedildi. Teşekkürler!</p>`;
    $("#success-dialog").showModal();
    await Promise.all([refreshCart(), loadProducts($("#search").value)]); // stok değişti
  } catch (e) { showError(e); }
  finally {
    siparisGonderiliyor = false;
    renderCart();
  }
}

async function showOrders() {
  try {
    const orders = await api.listOrders();
    $("#orders-list").innerHTML = orders?.length
      ? orders.map((o) => `
          <div class="order">
            <div class="head"><span>#${esc(o.id)} • ${esc(o.status ?? "alındı")}</span><span>${money(o.total)}</span></div>
            <div class="muted small">${o.created_at ? new Date(o.created_at).toLocaleString("tr-TR") : ""}</div>
            <ul>${(o.items || []).map((i) => `<li>${esc(i.name ?? "Ürün #" + i.product_id)} × ${i.quantity}</li>`).join("")}</ul>
          </div>`).join("")
      : `<p class="muted">Henüz sipariş yok.</p>`;
    $("#orders-dialog").showModal();
  } catch (e) { showError(e); }
}

// ---------- Olaylar ----------
document.addEventListener("click", (ev) => {
  const t = ev.target.closest("[data-add],[data-open],[data-qty],[data-remove],[data-close]");
  if (!t) return;
  if (t.dataset.add) addToCart(Number(t.dataset.add));
  else if (t.dataset.open) openProduct(Number(t.dataset.open));
  else if (t.dataset.qty) changeQty(Number(t.dataset.qty), Number(t.dataset.to));
  else if (t.dataset.remove) changeQty(Number(t.dataset.remove), 0);
  else if (t.hasAttribute("data-close")) t.closest("dialog").close();
});
$("#cart-btn").addEventListener("click", () => openCart(true));
$("#cart-close").addEventListener("click", () => openCart(false));
$("#backdrop").addEventListener("click", () => openCart(false));
$("#orders-btn").addEventListener("click", showOrders);
$("#home-link").addEventListener("click", (e) => { e.preventDefault(); $("#search").value = ""; loadProducts(); });
$("#checkout-form").addEventListener("submit", (e) => { e.preventDefault(); checkout(e.target); });
let searchTimer;
$("#search").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadProducts(e.target.value.trim()), 250);
});

// ---------- Başlangıç ----------
// Sunucuya ulaşılamazsa uyarı gösterilir ve sipariş düğmesi kilitli kalır.
(async function start() {
  try {
    products = await api.listProducts();
    renderProducts();
  } catch (e) {
    if (e.status === 0) {
      isOffline = true;
      const serit = $("#offline-banner");
      serit.textContent = "Sunucuya ulaşılamadı. Sipariş şu anda verilemiyor; biraz sonra sayfayı yenile.";
      serit.hidden = false;
      renderCart();
      return;
    }
    showError(e);
  }
  await refreshCart();
})();
