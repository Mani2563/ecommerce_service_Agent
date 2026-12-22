// Configure your backend API URL here.
// When running locally, it automatically points to FastAPI on port 8000.
// After deploying the backend to Render, replace the production URL below
// (e.g., "https://shopease-api.onrender.com").
(function () {
  const isLocal =
    window.location.hostname === "127.0.0.1" ||
    window.location.hostname === "localhost" ||
    window.location.protocol === "file:";

  window.SHOPEASE_API_BASE = isLocal
    ? "http://127.0.0.1:8000"
    : "https://ecommerce-service-agent.onrender.com";
})();
