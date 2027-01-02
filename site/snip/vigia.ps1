# Sobe o navegador leve do Vigia (preset "leve" do Windows) na porta 9222
# Este preset desliga o isolamento de sites do Chrome: abra só sites confiáveis
# (ou defina $env:VIGIA_CHROME com o caminho que o vigia-instalar mostrou)
$shell = if ($env:VIGIA_CHROME) { $env:VIGIA_CHROME } else { "$env:USERPROFILE\.vigia\chrome-headless-shell-win64\chrome-headless-shell.exe" }
$flags = @(
  '--disable-gpu', '--disable-extensions', '--disable-dev-shm-usage',
  '--disable-background-networking', '--disable-component-update',
  '--disable-default-apps', '--disable-sync', '--no-first-run', '--mute-audio',
  '--disable-breakpad', '--disable-crash-reporter', '--metrics-recording-only',
  '--password-store=basic', '--use-mock-keychain', '--renderer-process-limit=1',
  '--in-process-gpu', '--disable-site-isolation-trials', '--disk-cache-size=1',
  '--disable-back-forward-cache', '--aggressive-cache-discard',
  '--disable-features=Translate,OptimizationHints,MediaRouter,InterestFeedContentSuggestions,CalculateNativeWinOcclusion,AutofillServerCommunication,CertificateTransparencyComponentUpdater,IsolateOrigins,site-per-process',
  '--enable-features=NetworkServiceInProcess2',
  '--js-flags="--max-old-space-size=256 --optimize-for-size"',
  '--window-size=1366,768', '--remote-debugging-port=9222',
  "--user-data-dir=$env:TEMP\vigia-perfil", 'about:blank'
)
Start-Process -FilePath $shell -ArgumentList $flags -WindowStyle Hidden
