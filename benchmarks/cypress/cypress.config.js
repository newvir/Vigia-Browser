// Configuração do Cypress só para o benchmark. O spec avisa o medidor (w_cypress.js) em cada marca,
// por uma conexão HTTP local, e espera o "pode seguir" dele: assim o run.py mede a RAM nos mesmos pontos
// que mede nas outras bibliotecas.
const { defineConfig } = require("cypress");
const http = require("http");

function ponte(caminho, corpo) {
  return new Promise((ok, erro) => {
    const dados = JSON.stringify(corpo);
    const req = http.request({ host: "127.0.0.1", port: Number(process.env.VIGIA_PONTE), path: caminho, method: "POST",
                               headers: { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(dados) } },
      (res) => { res.resume(); res.on("end", () => ok(null)); });
    req.on("error", erro);
    req.end(dados);
  });
}

module.exports = defineConfig({
  video: false,
  screenshotOnRunFailure: false,
  watchForFileChanges: false,
  numTestsKeptInMemory: 0,
  defaultCommandTimeout: 60000,
  pageLoadTimeout: 120000,
  taskTimeout: 600000,
  retries: 0,
  e2e: {
    specPattern: "bench.cy.js",
    supportFile: false,
    setupNodeEvents(on) {
      on("task", {
        marca: (nome) => ponte("/marca", { nome }),
        resultado: (r) => ponte("/resultado", r),
      });
    },
  },
});
