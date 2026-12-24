// Medidor do chromedp (Go). Mesmo protocolo dos medidores em Python.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"time"

	"github.com/chromedp/chromedp"
)

var in = bufio.NewReader(os.Stdin)

func marca(n string) { fmt.Println("MARK " + n); in.ReadString('\n') }

func medir(fn func() error, n int) float64 {
	ts := make([]float64, 0, n)
	for i := 0; i < n; i++ {
		t := time.Now()
		if err := fn(); err != nil {
			panic(err)
		}
		ts = append(ts, float64(time.Since(t).Microseconds())/1000)
	}
	sort.Float64s(ts)
	if n%2 == 1 {
		return ts[n/2]
	}
	return (ts[n/2-1] + ts[n/2]) / 2
}

func main() {
	base, modo := os.Getenv("BENCH_BASE"), os.Getenv("BENCH_MODO")
	bin := os.Getenv("BENCH_CHROME")
	if modo == "shell" {
		bin = os.Getenv("BENCH_SHELL")
	}
	// padrão do chromedp: as flags de DefaultExecAllocatorOptions (inclui --headless)
	opts := append(chromedp.DefaultExecAllocatorOptions[:], chromedp.ExecPath(bin), chromedp.NoSandbox)
	t0 := time.Now()
	actx, cancelA := chromedp.NewExecAllocator(context.Background(), opts...)
	ctx, cancel := chromedp.NewContext(actx)
	if err := chromedp.Do(ctx); err != nil { // abre o navegador
		panic(err)
	}
	r := map[string]float64{"abrir_s": time.Since(t0).Seconds()}
	marca("parado")
	marca("pesada_ini")
	t := time.Now()
	if err := chromedp.Do(ctx, chromedp.Navigate(base+"/pesada")); err != nil {
		panic(err)
	}
	r["pesada_load_s"] = time.Since(t).Seconds()
	marca("pesada_fim")
	chromedp.Do(ctx, chromedp.Navigate(base+"/func"))
	r["executar_js_ms"] = medir(func() error { _, err := chromedp.Run(ctx, chromedp.Evaluate[int]("1")); return err }, 200)
	r["achar_e_ler_ms"] = medir(func() error { _, err := chromedp.Run(ctx, chromedp.Text(chromedp.CSS("#b"))); return err }, 200)
	r["clicar_ms"] = medir(func() error { return chromedp.Do(ctx, chromedp.Click(chromedp.CSS("#b"))) }, 200)
	r["digitar_ms"] = medir(func() error { return chromedp.Do(ctx, chromedp.SendKeys(chromedp.CSS("#i"), "abc")) }, 100)
	r["navegar_ms"] = medir(func() error { return chromedp.Do(ctx, chromedp.Navigate(base+"/frame")) }, 40)
	b, _ := json.Marshal(r)
	fmt.Println("RESULT " + string(b))
	marca("fim")
	cancel()
	cancelA()
}
