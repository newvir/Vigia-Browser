#!/bin/sh
# Sobe o navegador leve do Vigia (preset "leve" do Linux) na porta 9222
# Este preset desliga o sandbox e o isolamento de sites do Chrome: abra só sites confiáveis
SHELL_BIN="${VIGIA_CHROME:-$HOME/.vigia/chrome-headless-shell-linux64/chrome-headless-shell}"
exec "$SHELL_BIN" \
  --disable-gpu --disable-extensions --disable-dev-shm-usage \
  --disable-background-networking --disable-component-update \
  --disable-default-apps --disable-sync --no-first-run --mute-audio \
  --disable-breakpad --disable-crash-reporter --metrics-recording-only \
  --password-store=basic --use-mock-keychain --renderer-process-limit=1 \
  --no-zygote --no-sandbox --in-process-gpu \
  --disable-site-isolation-trials --disk-cache-size=1 \
  --disable-back-forward-cache --aggressive-cache-discard \
  --disable-features=Translate,OptimizationHints,MediaRouter,InterestFeedContentSuggestions,CalculateNativeWinOcclusion,AutofillServerCommunication,CertificateTransparencyComponentUpdater,IsolateOrigins,site-per-process \
  --enable-features=NetworkServiceInProcess2 \
  --js-flags="--max-old-space-size=256 --optimize-for-size" \
  --window-size=1366,768 \
  --remote-debugging-port=9222 --user-data-dir="${TMPDIR:-/tmp}/vigia-perfil" \
  about:blank
