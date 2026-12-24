// Medidor do Puppeteer (Node). Mesmo protocolo dos medidores em Python.
const puppeteer = require(process.env.PUPPETEER_PATH || "puppeteer-core");
const readline = require("readline");
const rl = readline.createInterface({ input: process.stdin });
const linhas = []; let espera = null;
rl.on("line", (l) => { if (espera) { const f = espera; espera = null; f(l); } else linhas.push(l); });
const marca = (n) => new Promise((ok) => { console.log("MARK " + n); if (linhas.length) { linhas.shift(); ok(); } else espera = ok; });
const BASE = process.env.BENCH_BASE, MODO = process.env.BENCH_MODO || "padrao";
async function medir(fn, n) {
  const ts = [];
  for (let i = 0; i < n; i++) { const t = performance.now(); await fn(); ts.push(performance.now() - t); }
  ts.sort((a, b) => a - b); return n % 2 ? ts[(n - 1) / 2] : (ts[n / 2 - 1] + ts[n / 2]) / 2;
}
(async () => {
  const t0 = performance.now();
  // padrão do Puppeteer: headless "novo" no Chrome completo; no modo shell, o chrome-headless-shell
  const b = await puppeteer.launch({ executablePath: MODO === "shell" ? process.env.BENCH_SHELL : process.env.BENCH_CHROME,
                                     headless: MODO === "shell" ? "shell" : true, args: ["--no-sandbox"] });
  const p = await b.newPage();
  const r = { abrir_s: (performance.now() - t0) / 1000 };
  await marca("parado");
  await marca("pesada_ini");
  let t = performance.now(); await p.goto(BASE + "/pesada", { waitUntil: "load" }); r.pesada_load_s = (performance.now() - t) / 1000;
  await marca("pesada_fim");
  await p.goto(BASE + "/func", { waitUntil: "load" });
  r.executar_js_ms = await medir(() => p.evaluate(() => 1), 200);
  r.achar_e_ler_ms = await medir(() => p.$eval("#b", (e) => e.innerText), 200);
  r.clicar_ms = await medir(() => p.click("#b"), 200);
  r.digitar_ms = await medir(() => p.type("#i", "abc"), 100);
  r.navegar_ms = await medir(() => p.goto(BASE + "/frame", { waitUntil: "load" }), 40);
  console.log("RESULT " + JSON.stringify(r));
  await marca("fim");
  await b.close(); rl.close();
})();
