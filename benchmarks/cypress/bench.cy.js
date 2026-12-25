// As mesmas operações dos outros medidores (benchmarks/_protocolo.py), com comandos do Cypress.
const BASE = Cypress.env("base");
const mediana = (ts) => { const s = [...ts].sort((a, b) => a - b), n = s.length;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };

function medir(nome, n, passo, r) {
  const ts = [];
  for (let i = 0; i < n; i++) {
    let t;
    cy.then(() => { t = performance.now(); });
    passo();
    cy.then(() => { ts.push(performance.now() - t); });
  }
  cy.then(() => { r[nome] = mediana(ts); });
}

describe("vigia-bench", () => {
  it("mede", () => {
    const r = {};
    cy.task("marca", "parado", { log: false });
    cy.task("marca", "pesada_ini", { log: false });
    let t;
    cy.then(() => { t = performance.now(); });
    cy.visit(BASE + "/pesada", { log: false });
    cy.then(() => { r.pesada_load_s = (performance.now() - t) / 1000; });
    cy.task("marca", "pesada_fim", { log: false });
    cy.visit(BASE + "/func", { log: false });
    medir("executar_js_ms", 200, () => cy.window({ log: false }).then((w) => w.eval("1")), r);
    medir("achar_e_ler_ms", 200, () => cy.get("#b", { log: false }).invoke({ log: false }, "text"), r);
    medir("clicar_ms", 200, () => cy.get("#b", { log: false }).click({ log: false }), r);
    medir("digitar_ms", 100, () => cy.get("#i", { log: false }).type("abc", { log: false }), r);
    medir("navegar_ms", 40, () => cy.visit(BASE + "/frame", { log: false }), r);
    cy.then(() => cy.task("resultado", r, { log: false }));
    cy.task("marca", "fim", { log: false });
  });
});
