// Prueba de navegador del catalogo 3D y de la sesion (T9 y T13).
// Uso: FRONTEND_DIR=../marketplace-frontend FRONTEND_URL=http://localhost:3000 node scripts/e2e-browser.mjs
// Requiere el stack de e2e-catalog.sh --keep, un Chromium de Playwright y node_modules del frontend (FRONTEND_DIR).
// El navegador y la API hablan SOLO con el frontend (proxy de /api/v1). Capturas en SHOTS_DIR (por defecto /tmp/T13-shots).
// Ver docs/phase5/04-local-run.md.
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
const require = createRequire(path.resolve(process.env.FRONTEND_DIR ?? "../marketplace-frontend", "package.json"));
const { chromium } = require("@playwright/test");
const FRONT = (process.env.FRONTEND_URL ?? "http://localhost:3000").replace(/\/$/, "");
const API = `${FRONT}/api/v1`;
const DIRECT_BACKEND_PORT = process.env.BACKEND_HOST_PORT ?? "8000"; // el navegador no debe tocarlo
const SHOTS = process.env.SHOTS_DIR ?? "/tmp/T13-shots";
const CLIENT_IP = process.env.E2E_CLIENT_IP ?? "198.51.100.250"; // el frontend la reenvia como X-Forwarded-For
fs.mkdirSync(SHOTS, { recursive: true });
let fails = 0;
const ok = (m) => console.log("OK     [nav] " + m);
const fail = (m) => { fails++; console.log("FALLO  [nav] " + m); };
const check = (c, m, d = "") => (c ? ok(m) : fail(m + (d ? " -> " + d : "")), c);

async function api(path, opts = {}) {
  const r = await fetch(API + path, { ...opts, headers: { "Content-Type": "application/json", "X-Forwarded-For": CLIENT_IP, ...(opts.headers || {}) } });
  return { status: r.status, data: await r.json().catch(() => null) };
}
const email = `e2e-nav-${crypto.randomBytes(4).toString("hex")}@example.com`;
const password = "e2e-password-local-1";
await api("/auth/register", { method: "POST", body: JSON.stringify({ name: "Nav E2E", email, password }) });
const login = await api("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
const token = login.data.access_token;
const auth = { Authorization: `Bearer ${token}` };
const prods = (await api("/products", { headers: auth })).data;
const box = prods.find((p) => p.code === "MUSIC_BOX_3D");

const browser = await chromium.launch({ headless: true, args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
const consoleErrors = [];
const failedReqs = [];
const modelPosts = [];
const minioGets = [];
const allRequests = [];
const setCookies = [];
page.on("console", (m) => { if (["error", "warning"].includes(m.type())) consoleErrors.push(`${m.type()}: ${m.text().slice(0, 300)}`); });
page.on("pageerror", (e) => consoleErrors.push("pageerror: " + String(e).slice(0, 300)));
page.on("response", (r) => { if (r.status() >= 400) failedReqs.push(`HTTP ${r.status()} ${r.request().method()} ${r.url().split("?")[0]}`); });
page.on("requestfailed", (r) => failedReqs.push(`${r.method()} ${r.url().split("?")[0]} ${r.failure()?.errorText}`));
page.on("response", async (r) => {
  if (r.url().startsWith(`${API}/auth/`)) {
    const sc = (await r.headersArray().catch(() => [])).filter((h) => h.name.toLowerCase() === "set-cookie").map((h) => h.value);
    for (const v of sc) setCookies.push({ url: r.url(), status: r.status(), value: v });
  }
});
page.on("request", (r) => {
  allRequests.push(`${r.method()} ${r.url().split("?")[0]}`);
  if (r.method() === "POST" && r.url().endsWith("/model")) modelPosts.push(r.postData());
  if (r.url().includes("minio.localhost")) minioGets.push(r.url().split("?")[0]);
});

// Píxeles: captura del lienzo y cuenta de colores distintos y de píxeles que no son del fondo, calculado en el propio navegador.
async function canvasStats(label) {
  const canvas = page.locator("section.viewer3d canvas").first();
  await canvas.waitFor({ state: "visible", timeout: 60000 });
  await page.waitForTimeout(2500);
  const buf = await canvas.screenshot();
  fs.writeFileSync(`${SHOTS}/${label}-canvas.png`, buf);
  const stats = await page.evaluate(async (b64) => {
    const img = new Image();
    img.src = "data:image/png;base64," + b64;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width; c.height = img.height;
    const g = c.getContext("2d");
    g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    const bg = [d[0], d[1], d[2]];
    let nonBg = 0; const colors = new Set(); let hash = 0;
    for (let i = 0; i < d.length; i += 4) {
      if (Math.abs(d[i] - bg[0]) + Math.abs(d[i + 1] - bg[1]) + Math.abs(d[i + 2] - bg[2]) > 24) nonBg++;
      colors.add((d[i] >> 3) << 10 | (d[i + 1] >> 3) << 5 | (d[i + 2] >> 3));
      hash = (hash * 31 + d[i] + 3 * d[i + 1] + 7 * d[i + 2]) | 0;
    }
    return { w: c.width, h: c.height, nonBgPct: +(100 * nonBg / (d.length / 4)).toFixed(1), colors: colors.size, hash };
  }, buf.toString("base64"));
  console.log(`INFO   [nav] ${label}: lienzo ${stats.w}x${stats.h}, ${stats.nonBgPct}% de píxeles distintos del fondo, ${stats.colors} colores`);
  return stats;
}

// 1) inicio de sesión por la interfaz
await page.goto(`${FRONT}/login`);
await page.locator('input[type="email"]').fill(email);
await page.locator('input[type="password"]').fill(password);
await page.locator('button[type="submit"]').click();
await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30000 }).catch(() => {});
check(!page.url().includes("/login"), "inicio de sesión en el frontend", page.url());
await page.screenshot({ path: `${SHOTS}/01-after-login.png` });

// 1b) Sesión tras recargar (T13): la cookie de refresco la fija el host del frontend (a través del proxy), con Path=/api/v1/auth.
const loginCookie = setCookies.find((c) => c.url === `${API}/auth/login`);
check(!!loginCookie, "la respuesta de POST /auth/login (del origen del frontend) trae Set-Cookie", JSON.stringify(setCookies.map((c) => c.url)));
if (loginCookie) {
  const v = loginCookie.value;
  console.log(`INFO   [nav] Set-Cookie del inicio de sesión (sin el valor): ${v.replace(/^(refresh_token)=[^;]*/, "$1=<oculto>")}`);
  check(/^refresh_token=/.test(v), "la cookie se llama refresh_token");
  check(/;\s*Path=\/api\/v1\/auth(;|$)/i.test(v), "Path=/api/v1/auth", v.replace(/=[^;]*/, "=<oculto>"));
  check(/;\s*HttpOnly/i.test(v), "HttpOnly");
  check(/;\s*SameSite=Lax/i.test(v), "SameSite=Lax");
  check(!/;\s*Domain=/i.test(v), "sin atributo Domain (cookie solo del host que respondió)");
}
// La cookie solo es visible para URLs bajo su Path: se consulta con la URL de la ruta de refresco.
const jar = await page.context().cookies(`${API}/auth/refresh`);
const rc = jar.find((c) => c.name === "refresh_token");
check(!!rc, "el navegador guardó la cookie refresh_token para el origen del frontend", JSON.stringify(jar.map((c) => c.name)));
if (rc) {
  check(rc.path === "/api/v1/auth" && rc.httpOnly && rc.sameSite === "Lax", "cookie del navegador: path /api/v1/auth, HttpOnly, SameSite=Lax", JSON.stringify({ path: rc.path, httpOnly: rc.httpOnly, sameSite: rc.sameSite }));
  check(rc.domain === new URL(FRONT).hostname, `cookie del host del frontend (${rc.domain})`, rc.domain);
}
// Recarga completa: el token de acceso vive solo en memoria, así que la sesión depende de POST /auth/refresh con la cookie.
const refreshCalls = [];
page.on("response", (r) => { if (r.url() === `${API}/auth/refresh`) refreshCalls.push(r.status()); });
await page.goto(`${FRONT}/quotations`);
await page.waitForTimeout(1500);
const urlBefore = page.url();
refreshCalls.length = 0;
await page.reload();
await page.waitForLoadState("networkidle").catch(() => {});
await page.waitForTimeout(2500);
console.log(`INFO   [nav] tras recargar: ${page.url()} (antes ${urlBefore}); POST /auth/refresh -> ${JSON.stringify(refreshCalls)}`);
check(!page.url().includes("/login"), "tras recargar la página sigue la sesión (no vuelve al inicio de sesión)", page.url());
check(refreshCalls.includes(200), "la recarga llamó a POST /auth/refresh y respondió 200 (la cookie viajó por el proxy)", JSON.stringify(refreshCalls));
await page.screenshot({ path: `${SHOTS}/01b-after-reload.png` });

// 2) producto de caja musical con visor
const firstModel = page.waitForResponse((r) => r.url().endsWith(`/products/${box.id}/model`), { timeout: 60000 }).catch(() => null);
await page.goto(`${FRONT}/products/${box.id}`);
const resp = await firstModel;
check(resp && resp.status() === 200, "el configurador pidió el modelo (POST /model 200)", resp ? String(resp.status()) : "sin petición");
const s1 = await canvasStats("02-box-default");
check(s1.nonBgPct > 1 && s1.colors > 8, "el lienzo del visor tiene píxeles renderizados (no vacío)", JSON.stringify(s1));
check(minioGets.some((u) => u.endsWith(".glb")), "el GLB se pidió a MinIO", minioGets.join(" | "));
await page.screenshot({ path: `${SHOTS}/02-box-default-page.png`, fullPage: true });

// 3) cambiar diseno y tamano
await page.getByRole("button", { name: "Personalizar" }).click();
await page.waitForTimeout(800);
await page.screenshot({ path: `${SHOTS}/03-box-customize-open.png`, fullPage: true });
const selects = page.locator('select');
const n = await selects.count();
console.log(`INFO   [nav] selectores del configurador: ${n}`);
const info = [];
for (let i = 0; i < n; i++) {
  const lab = await selects.nth(i).evaluate((s) => (document.querySelector(`label[for="${s.id}"]`)?.textContent || s.id).trim());
  const opts = await selects.nth(i).locator("option").evaluateAll((os) => os.map((o) => [o.value, o.textContent.trim()]));
  info.push({ lab, opts });
  console.log(`INFO   [nav] select ${i}: ${lab} -> ${JSON.stringify(opts)}`);
}
const before = modelPosts.length;
let prev = s1;
const stages = [];
for (let i = 0; i < n; i++) {
  const cur = await selects.nth(i).inputValue();
  const next = info[i].opts.map((o) => o[0]).filter((v) => v && v !== cur).pop();
  const waitModel = page.waitForResponse((r) => r.url().endsWith(`/products/${box.id}/model`), { timeout: 30000 }).catch(() => null);
  await selects.nth(i).selectOption(next);
  const r = await waitModel;
  check(r && r.status() === 200, `cambiar «${info[i].lab}» a ${next} pide otro modelo (POST /model)`, r ? String(r.status()) : "sin petición");
  const st = await canvasStats(`03-box-change-${i}-${next}`);
  check(st.hash !== prev.hash, `lo que se ve cambió tras modificar «${info[i].lab}»`, `hash ${prev.hash} -> ${st.hash}`);
  prev = st;
  await page.screenshot({ path: `${SHOTS}/03-box-change-${i}-page.png`, fullPage: true });
}
check(n >= 2 && modelPosts.length - before >= n, `se hicieron ${modelPosts.length - before} peticiones de modelo tras ${n} cambios`);
console.log("INFO   [nav] cuerpos de POST /model: " + modelPosts.join(" "));

// 4) cotización enviada (creada por la API para el mismo usuario) y su detalle
const cfg = { diseno: "mandala", tamano: "grande" };
const q = await api("/quotations", { method: "POST", headers: auth, body: JSON.stringify({ product_id: box.id, configuration: cfg, destination: { country_code: "CO", city: "Bogota", postal_code: "110111", address_line: "Calle 1 # 2-3" } }) });
check(q.status === 202, "cotización creada para el usuario del navegador", String(q.status));
let status = "";
for (let i = 0; i < 120 && !["SENT", "FAILED", "REQUIRES_REVIEW"].includes(status); i++) {
  await new Promise((r) => setTimeout(r, 2000));
  status = (await api(`/quotations/${q.data.id}/status`, { headers: auth })).data?.status;
}
check(status === "SENT", "la cotización llegó a SENT", status);
const detModel = page.waitForResponse((r) => r.url().includes("/model") && r.request().method() === "POST", { timeout: 60000 }).catch(() => null);
await page.goto(`${FRONT}/quotations/${q.data.id}`);
const dr = await detModel;
check(dr && dr.status() === 200, "el detalle de la cotización pidió el modelo", dr ? String(dr.status()) : "sin petición");
const sd = await canvasStats("04-quotation-detail");
check(sd.nonBgPct > 1 && sd.colors > 8, "el visor del detalle de la cotización muestra el modelo", JSON.stringify(sd));
await page.screenshot({ path: `${SHOTS}/04-quotation-detail-page.png`, fullPage: true });

// 4b) Todo el tráfico de API del navegador fue al origen del frontend, nunca al backend directo.
const toBackend = allRequests.filter((x) => new RegExp(`://[^/]+:${DIRECT_BACKEND_PORT}/`).test(x));
check(toBackend.length === 0, "el navegador no hizo ninguna petición directa al backend", toBackend.slice(0, 3).join(" | "));
check(allRequests.some((x) => x.includes(`${API}/`)), `las peticiones de API van a ${API}`);

// 5) consola y red
const cors = consoleErrors.filter((e) => /cors|access-control|blocked/i.test(e));
check(cors.length === 0, "sin errores de CORS en la consola", cors.join(" | "));
console.log("INFO   [nav] peticiones con error: " + (failedReqs.join(" | ") || "ninguna") + " (un 401 de POST /auth/refresh antes de iniciar sesión es normal: aún no hay cookie)");
check(!failedReqs.some((x) => /minio/.test(x)), "sin peticiones fallidas a MinIO", failedReqs.join(" | "));
console.log("INFO   [nav] mensajes de consola (error/warning): " + (consoleErrors.length ? "\n  " + consoleErrors.join("\n  ") : "ninguno"));
await browser.close();
console.log(fails ? `RESULTADO nav: ${fails} FALLO(s)` : "RESULTADO nav: todo OK");
process.exit(fails ? 1 : 0);
