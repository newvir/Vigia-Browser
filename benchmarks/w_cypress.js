// Medidor do Cypress (Node). Mesmo protocolo dos outros medidores, com uma diferença: o Cypress roda o teste
// dentro do próprio executor, então este script abre uma conexão HTTP local, inicia o `cypress run` e repassa
// as marcas que o spec manda (benchmarks/cypress/bench.cy.js) para o run.py.
// abrir_s = do início até o spec começar a rodar (inclui a partida do Cypress e do navegador dele).
const http = require("http");
const path = require("path");
const readline = require("readline");
const { spawn } = require("child_process");

const t0 = performance.now();
const rl = readline.createInterface({ input: process.stdin });
const linhas = []; let espera = null;
rl.on("line", (l) => { if (espera) { const f = espera; espera = null; f(l); } else linhas.push(l); });
const marca = (n) => new Promise((ok) => { console.log("MARK " + n); if (linhas.length) { linhas.shift(); ok(); } else espera = ok; });

const PASTA = path.join(__dirname, "cypress");
const BIN = process.env.CYPRESS_CLI || path.join(PASTA, "node_modules", "cypress", "bin", "cypress");
let resultado = null;

const srv = http.createServer((req, res) => {
  let corpo = "";
  req.on("data", (c) => { corpo += c; });
  req.on("end", async () => {
    const dados = corpo ? JSON.parse(corpo) : {};
    if (req.url === "/marca") {
      if (dados.nome === "parado") resultado = { abrir_s: (performance.now() - t0) / 1000 };
      if (dados.nome === "fim") console.log("RESULT " + JSON.stringify(resultado));
      await marca(dados.nome);
    } else if (req.url === "/resultado") {
      Object.assign(resultado, dados);
    }
    res.end("ok");
  });
});

srv.listen(0, "127.0.0.1", () => {
  const args = [BIN, "run", "--project", PASTA, "--env", "base=" + process.env.BENCH_BASE, "--quiet"];
  // padrão do Cypress: o Electron que vem com ele, sem janela
  const filho = spawn(process.execPath, args, {
    env: { ...process.env, VIGIA_PONTE: String(srv.address().port), NO_COLOR: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  // a saída do Cypress vai para o stderr, para não se misturar com as linhas do protocolo
  filho.stdout.on("data", (d) => process.stderr.write(d));
  filho.stderr.on("data", (d) => process.stderr.write(d));
  filho.on("exit", (code) => {
    srv.close(); rl.close();
    if (!resultado || resultado.navegar_ms === undefined) {
      process.stderr.write(`o cypress run terminou (código ${code}) sem resultado\n`);
      process.exit(1);
    }
    process.exit(0);
  });
});
