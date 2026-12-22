/* Client-side state store persisted to localStorage (no business logic duplicated). */

import { toast } from "./utils.js";

const KEYS = {
  token: "shopease_token",
  role: "shopease_role",
  user: "shopease_user",
  cart: "shopease_cart",
  wishlist: "shopease_wishlist",
};

function readJson(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

export const store = {
  token: localStorage.getItem(KEYS.token) || "",
  role: localStorage.getItem(KEYS.role) || "",
  customer: readJson(KEYS.user, null),
  cart: readJson(KEYS.cart, []),
  wishlist: readJson(KEYS.wishlist, []),
  products: [],
  categories: ["All"],
  bounds: { min: 0, max: 55000 },
  catalogLoaded: false,
  pendingCartAddition: null,
  postLoginRoute: null,
  authNotice: "",
  pendingDeliveryAction: null,
  selectedCategoryFilter: "All",
  currentThreadId: null,
  chatSessions: [],
  chatMessages: [],
  chatPendingActions: [],
  listeners: new Set(),

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  },

  emit() {
    this.listeners.forEach((fn) => fn(this));
  },

  persist() {
    if (this.token) localStorage.setItem(KEYS.token, this.token);
    else localStorage.removeItem(KEYS.token);

    if (this.role) localStorage.setItem(KEYS.role, this.role);
    else localStorage.removeItem(KEYS.role);

    if (this.customer) localStorage.setItem(KEYS.user, JSON.stringify(this.customer));
    else localStorage.removeItem(KEYS.user);

    localStorage.setItem(KEYS.cart, JSON.stringify(this.cart));
    localStorage.setItem(KEYS.wishlist, JSON.stringify(this.wishlist));
  },

  isCustomer() {
    return Boolean(this.token && this.role === "customer" && this.customer);
  },

  isAdmin() {
    return Boolean(this.token && this.role === "admin");
  },

  cartCount() {
    return this.cart.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
  },

  cartTotal() {
    return this.cart.reduce((sum, item) => sum + Number(item.price) * Number(item.quantity), 0);
  },

  setSession({ token, role, customer = null }) {
    this.token = token;
    this.role = role;
    this.customer = customer;
    this.persist();
    if (customer && this.pendingCartAddition) {
      const { product, quantity } = this.pendingCartAddition;
      this.pendingCartAddition = null;
      this.addToCartDirect(product, quantity);
    }
    this.emit();
  },

  clearSession() {
    this.token = "";
    this.role = "";
    this.customer = null;
    this.currentThreadId = null;
    this.chatSessions = [];
    this.chatMessages = [];
    this.chatPendingActions = [];
    this.persist();
    this.emit();
  },

  addToCartDirect(product, quantity = 1) {
    const stock = Number(product.stock_quantity || 0);
    const existing = this.cart.find((i) => i.product_id === product.product_id);
    const nextQty = (existing ? existing.quantity : 0) + Number(quantity);
    if (nextQty > stock) {
      toast(`Only ${stock} unit(s) of ${product.name} available.`, "error");
      return false;
    }
    if (existing) existing.quantity = nextQty;
    else {
      this.cart.push({
        product_id: product.product_id,
        name: product.name,
        slug: product.slug,
        category: product.category,
        price: Number(product.price),
        quantity: Number(quantity),
        stock_quantity: stock,
      });
    }
    this.persist();
    this.emit();
    toast(`Added ${quantity} × ${product.name} to cart.`, "success");
    return true;
  },

  updateCartQty(productId, delta) {
    const item = this.cart.find((i) => i.product_id === productId);
    if (!item) return;
    const next = item.quantity + delta;
    if (next <= 0) {
      this.removeFromCart(productId);
      return;
    }
    const maxStock = Number(item.stock_quantity || 999);
    if (next > maxStock) {
      toast(`Only ${maxStock} unit(s) available in stock.`, "error");
      return;
    }
    item.quantity = next;
    this.persist();
    this.emit();
  },

  removeFromCart(productId) {
    this.cart = this.cart.filter((i) => i.product_id !== productId);
    this.persist();
    this.emit();
  },

  clearCart() {
    this.cart = [];
    this.persist();
    this.emit();
  },

  toggleWishlist(productId) {
    const idx = this.wishlist.indexOf(productId);
    if (idx >= 0) {
      this.wishlist.splice(idx, 1);
      toast("Removed from wishlist.");
    } else {
      this.wishlist.push(productId);
      toast("Saved to wishlist!", "success");
    }
    this.persist();
    this.emit();
    return idx < 0;
  },

  isWishlisted(productId) {
    return this.wishlist.includes(productId);
  },
};
