/* Dedicated Login, Sign Up & Super Admin authentication screen with password visibility toggle. */

import { api } from "../api.js";
import { navigate } from "../router.js";
import { store } from "../store.js";
import { escapeHtml, ICONS, toast } from "../utils.js";

function wirePasswordToggles(root) {
  root.querySelectorAll("[data-toggle-pw]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.togglePw);
      if (!target) return;
      const show = target.type === "password";
      target.type = show ? "text" : "password";
      btn.innerHTML = show ? ICONS.eyeOff : ICONS.eye;
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });
}

export function renderAuth(root, initialTab = "login") {
  const cleanTab = ["login", "signup", "admin"].includes(initialTab) ? initialTab : "login";
  const notice = store.authNotice;
  store.authNotice = "";

  root.innerHTML = `
    <div class="container fade-in">
      <div class="auth-page">
        <div class="auth-visual">
          <img src="assets/auth_banner.jpg" alt="ShopEase secure vibrant shopping illustration" />
          <div class="auth-visual-copy">
            <h2>Welcome to ShopEase</h2>
            <p>Track live deliveries, manage orders seamlessly, and chat with our Human-in-the-Loop AI support assistant.</p>
          </div>
        </div>

        <div class="auth-form-side">
          <h1 id="auth-heading">${
            cleanTab === "signup" ? "Create your account" : cleanTab === "admin" ? "Admin Console" : "Sign in to continue"
          }</h1>
          <p class="muted">Secure PBKDF2 authentication backed by MySQL.</p>

          ${notice ? `<div class="alert alert-info" style="margin-top:1rem;">${escapeHtml(notice)}</div>` : ""}

          <div class="auth-tabs" role="tablist">
            <button class="auth-tab ${cleanTab === "login" ? "active" : ""}" data-tab="login" type="button">Login</button>
            <button class="auth-tab ${cleanTab === "signup" ? "active" : ""}" data-tab="signup" type="button">Sign up</button>
            <button class="auth-tab ${cleanTab === "admin" ? "active" : ""}" data-tab="admin" type="button">Admin</button>
          </div>

          <!-- Login Form -->
          <form id="auth-login-form" class="${cleanTab === "login" ? "" : "hidden"}">
            <div class="field">
              <label for="login-id">Mobile number, username, or Customer ID</label>
              <input id="login-id" type="text" required placeholder="e.g., 9876543210 or CUST_101" />
            </div>
            <div class="field">
              <label for="login-pw">Password</label>
              <div class="password-wrap">
                <input id="login-pw" type="password" placeholder="Enter your password" />
                <button type="button" class="pw-toggle" data-toggle-pw="login-pw" aria-label="Show password">${ICONS.eye}</button>
              </div>
            </div>
            <div id="login-err" class="alert alert-error hidden"></div>
            <button type="submit" class="btn btn-primary btn-lg btn-block btn-pill">Sign in</button>
          </form>

          <!-- Signup Form -->
          <form id="auth-signup-form" class="${cleanTab === "signup" ? "" : "hidden"}">
            <div class="form-row-2">
              <div class="field">
                <label for="su-username">Username</label>
                <input id="su-username" type="text" required placeholder="Aarav2026" />
              </div>
              <div class="field">
                <label for="su-mobile">Mobile number</label>
                <input id="su-mobile" type="tel" required placeholder="10 digits or +91..." />
              </div>
            </div>
            <div class="field">
              <label for="su-email">Email address</label>
              <input id="su-email" type="email" required placeholder="aarav@example.com" />
            </div>
            <div class="field">
              <label for="su-pw">Password (8–13 chars: upper, lower, digit, symbol)</label>
              <div class="password-wrap">
                <input id="su-pw" type="password" required placeholder="e.g., Shop@1234" />
                <button type="button" class="pw-toggle" data-toggle-pw="su-pw" aria-label="Show password">${ICONS.eye}</button>
              </div>
            </div>
            <div class="field">
              <label for="su-address">Delivery address</label>
              <textarea id="su-address" rows="2" required placeholder="Flat 201, Jubilee Hills, Hyderabad"></textarea>
            </div>
            <div id="signup-err" class="alert alert-error hidden"></div>
            <button type="submit" class="btn btn-primary btn-lg btn-block btn-pill">Create account</button>
          </form>

          <!-- Admin Login Form -->
          <form id="auth-admin-form" class="${cleanTab === "admin" ? "" : "hidden"}">
            <div class="field">
              <label for="admin-pw">Super Admin password</label>
              <div class="password-wrap">
                <input id="admin-pw" type="password" required placeholder="Enter admin password" />
                <button type="button" class="pw-toggle" data-toggle-pw="admin-pw" aria-label="Show password">${ICONS.eye}</button>
              </div>
            </div>
            <div id="admin-err" class="alert alert-error hidden"></div>
            <button type="submit" class="btn btn-dark btn-lg btn-block btn-pill">Sign in as Super Admin</button>
          </form>
        </div>
      </div>
    </div>
  `;

  wirePasswordToggles(root);

  root.querySelectorAll(".auth-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      root.querySelectorAll(".auth-tab").forEach((t) => t.classList.toggle("active", t === tab));
      document.getElementById("auth-login-form").classList.toggle("hidden", target !== "login");
      document.getElementById("auth-signup-form").classList.toggle("hidden", target !== "signup");
      document.getElementById("auth-admin-form").classList.toggle("hidden", target !== "admin");
      document.getElementById("auth-heading").textContent =
        target === "signup" ? "Create your account" : target === "admin" ? "Admin Console" : "Sign in to continue";
    });
  });

  document.getElementById("auth-login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = document.getElementById("login-err");
    err.classList.add("hidden");
    try {
      const data = await api.login(
        document.getElementById("login-id").value.trim(),
        document.getElementById("login-pw").value
      );
      store.setSession({ token: data.token, role: "customer", customer: data.customer });
      toast(`Welcome back, ${data.customer.name}!`, "success");
      const next = store.postLoginRoute || "home";
      store.postLoginRoute = null;
      navigate(next);
    } catch (ex) {
      err.textContent = ex.message;
      err.classList.remove("hidden");
    }
  });

  document.getElementById("auth-signup-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = document.getElementById("signup-err");
    err.classList.add("hidden");
    try {
      const data = await api.signup({
        username: document.getElementById("su-username").value.trim(),
        mobile_number: document.getElementById("su-mobile").value.trim(),
        email: document.getElementById("su-email").value.trim(),
        password: document.getElementById("su-pw").value,
        address: document.getElementById("su-address").value.trim(),
      });
      store.setSession({ token: data.token, role: "customer", customer: data.customer });
      toast(`Account ${data.customer.customer_id} created!`, "success");
      const next = store.postLoginRoute || "home";
      store.postLoginRoute = null;
      navigate(next);
    } catch (ex) {
      err.textContent = ex.message;
      err.classList.remove("hidden");
    }
  });

  document.getElementById("auth-admin-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = document.getElementById("admin-err");
    err.classList.add("hidden");
    try {
      const data = await api.adminLogin(document.getElementById("admin-pw").value);
      store.setSession({ token: data.token, role: "admin", customer: null });
      toast("Signed in as Super Admin.", "success");
      navigate("admin");
    } catch (ex) {
      err.textContent = ex.message;
      err.classList.remove("hidden");
    }
  });
}
