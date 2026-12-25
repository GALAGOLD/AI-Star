const fs = require("fs");
const path = require("path");
const mod = require("./neb-model.js");

function normalizeOutput(res) {
  const label = Number(res.label ?? 0);
  const out0 = res.sums ? Number(res.sums[0]) : 0;
  const out1 = res.sums ? Number(res.sums[1]) : 0;
  return { label, out0, out1, margin: out1 - out0 };
}

function main() {
  const inputPath = process.argv[2] || path.join(__dirname, "data", "neb_input.json");
  const binPath = path.join(__dirname, "tess.bin");
  const outPath = path.join(__dirname, "data", "neb_output.json");

  if (!fs.existsSync(inputPath)) { console.error("Input not found", inputPath); process.exit(1); }
  if (!fs.existsSync(binPath)) { console.error("tess.bin not found", binPath); process.exit(1); }

  const raw = JSON.parse(fs.readFileSync(inputPath, "utf8"));
  const vectors = Array.isArray(raw) ? raw : raw.vectors;
  if (!Array.isArray(vectors) || !vectors.length) { console.error("No vectors"); process.exit(1); }

  const bin = fs.readFileSync(binPath);
  let weights = bin;
  if (typeof mod.unpackWeights === "function") {
    weights = mod.unpackWeights(bin);
  }

  const outputs = [];
  for (let i = 0; i < vectors.length; i++) {
    const vec = vectors[i];
    if (!Array.isArray(vec) || vec.length !== 784) {
      console.error("Bad vector", i, vec && vec.length);
      process.exit(1);
    }
    const x = Uint8Array.from(vec);
    const res = mod.predict(weights, x);
    outputs.push(normalizeOutput(res));
  }

  fs.writeFileSync(outPath, JSON.stringify(outputs, null, 2), "utf8");
  console.log("Wrote", outputs.length, "predictions ->", outPath);
}

try { main(); } catch (e) { console.error(e && e.stack || e); process.exit(1); }