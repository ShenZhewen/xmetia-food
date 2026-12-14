const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const projectRoot = path.resolve(__dirname, "..", "..");
const indexHtml = fs.readFileSync(
  path.join(projectRoot, "frontend", "index.html"),
  "utf8",
);
const nginxConfig = fs.readFileSync(
  path.join(projectRoot, "deploy", "nginx.xmetai-food.conf"),
  "utf8",
);

test("frontend entrypoint fingerprints its local styles and scripts", () => {
  const assets = [
    "./styles.css",
    "./game.css",
    "./map-model.js",
    "./game-engine.js",
    "./game-ui.js",
    "./app.js",
  ];

  for (const asset of assets) {
    const escapedAsset = asset.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(
      `(?:href|src)="${escapedAsset}\\?v=20261214-2"`,
    );
    assert.match(indexHtml, pattern, `missing cache-busting version for ${asset}`);
  }
});

test("nginx keeps the HTML shell and static assets revalidated", () => {
  assert.match(
    nginxConfig,
    /location = \/index\.html \{[\s\S]*?add_header Cache-Control "no-cache";/,
  );
  assert.match(
    nginxConfig,
    /location ~\* \\\.\(\?:css\|js\|json\|svg\)\$ \{[\s\S]*?add_header Cache-Control "public, max-age=0, must-revalidate";/,
  );
});
