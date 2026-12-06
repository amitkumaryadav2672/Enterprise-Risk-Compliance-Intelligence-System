import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = path.resolve(__dirname, "..");
const SRC_ROOT = path.join(FRONTEND_ROOT, "src");

function listSourceFiles(dir) {
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listSourceFiles(full));
    } else if (/\.(js|jsx)$/.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

test("frontend source never exposes secrets or stores auth tokens in browser storage", () => {
  const files = listSourceFiles(SRC_ROOT);
  assert.ok(files.length >= 10, "Expected at least 10 frontend source files");

  for (const file of files) {
    const content = fs.readFileSync(file, "utf8");
    assert.equal(content.includes("GEMINI_API_KEY"), false, `${file} must not reference GEMINI_API_KEY`);
    assert.equal(content.includes("SECRET_KEY"), false, `${file} must not reference SECRET_KEY`);
    assert.equal(content.includes("Qase123"), false, `${file} must not contain database credentials`);
    assert.equal(content.includes("dangerouslySetInnerHTML"), false, `${file} must not use dangerouslySetInnerHTML`);
    assert.equal(content.includes("localStorage.setItem"), false, `${file} must not persist session in localStorage`);
    assert.equal(content.includes("sessionStorage.setItem"), false, `${file} must not persist session in sessionStorage`);
  }
});

test("App.jsx defines all required application routes", () => {
  const appCode = fs.readFileSync(path.join(SRC_ROOT, "App.jsx"), "utf8");
  const expectedRoutes = [
    "/login",
    "/signup",
    "/dashboard",
    "/documents",
    "/assistant",
    "/assessments",
    "/controls",
    "/heatmap",
    "/governance",
    "/approvals",
    "/reports",
    "/audit-logs",
    "/profile",
  ];
  for (const route of expectedRoutes) {
    assert.ok(appCode.includes(`path="${route}"`), `Missing route ${route} in App.jsx`);
  }
});

test("api.js uses HttpOnly cookie credentials and CSRF protection", () => {
  const apiCode = fs.readFileSync(path.join(SRC_ROOT, "services", "api.js"), "utf8");
  assert.ok(apiCode.includes('credentials: "include"'), "api.js must send credentials: include");
  assert.ok(apiCode.includes("X-CSRF-Token"), "api.js must attach X-CSRF-Token header");
  assert.ok(apiCode.includes("/api/v1/documents/${documentId}/simplify"), "api.js must expose simplify endpoint");
  assert.ok(apiCode.includes("/api/v1/reports/export/pdf"), "api.js must expose PDF report export endpoint");
});

test("vercel.json provides SPA rewrite fallback", () => {
  const vercelCfg = JSON.parse(fs.readFileSync(path.join(FRONTEND_ROOT, "vercel.json"), "utf8"));
  assert.ok(Array.isArray(vercelCfg.rewrites) && vercelCfg.rewrites.length > 0);
  assert.equal(vercelCfg.rewrites[0].destination, "/index.html");
});
