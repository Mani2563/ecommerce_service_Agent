/* Lightweight hash-based router for clean multi-page navigation on Vercel. */

export function parseRoute() {
  const raw = window.location.hash.replace(/^#\/?/, "").trim();
  if (!raw) return { name: "home", param: null };
  const [name, param] = raw.split("/");
  return { name: name || "home", param: param ? decodeURIComponent(param) : null };
}

export function navigate(route) {
  const clean = route.startsWith("#") ? route : `#${route.replace(/^\/+/, "")}`;
  if (window.location.hash === clean) {
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  } else {
    window.location.hash = clean;
  }
}
