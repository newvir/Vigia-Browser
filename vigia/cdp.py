"""Conexão mínima com o Chrome pelo DevTools Protocol (CDP), sem chromedriver."""
import collections
import heapq
import itertools
import json
import logging
import re
import socket
import threading
import time
from concurrent.futures import Future, InvalidStateError, ThreadPoolExecutor
from concurrent.futures import TimeoutError as _PrazoDoFuture  # até o Python 3.10 não é o TimeoutError comum

import websocket  # pacote websocket-client

try:  # acelerador opcional: se o orjson estiver instalado, lê o JSON do Chrome ~3x mais rápido
    from orjson import loads as _loads
except ImportError:  # sem ele, o json da biblioteca padrão
    _loads = json.loads


def _ler_json(raw):
    """Lê uma mensagem do Chrome. O orjson recusa meio par substituto (um emoji cortado no meio, que o JavaScript
    permite e o Chrome manda como \\ud83d); o json padrão aceita, então ele fica como segunda tentativa."""
    try:
        return _loads(raw)
    except ValueError:
        if _loads is json.loads:
            raise
        return json.loads(raw)


_ID_DA_RESPOSTA = re.compile(r'\s*\{\s*"id"\s*:\s*(\d+)')

log = logging.getLogger("vigia.cdp")

# Eventos cujo tratamento pode demorar (o código do usuário roda neles). Vão para um grupo de
# threads, para que um handler lento não atrase os outros eventos nem as outras requisições.
EVENTOS_PARALELOS = {"Fetch.requestPaused", "Fetch.authRequired", "Runtime.bindingCalled"}


class CDPError(Exception):
    pass


class UnexpectedAlertOpenException(Exception):
    """Há um diálogo aberto na aba (alert, confirm, prompt ou beforeunload) e o comando precisa da página, que fica
    parada até alguém responder. O diálogo continua aberto: use accept_alert() ou dismiss_alert() e repita.
    `alert_text` é o texto dele, `tipo` é o tipo, e `durante` diz se ele abriu com o comando já em andamento."""

    def __init__(self, mensagem="há um diálogo aberto na aba", alert_text=None, tipo=None, durante=False):
        super().__init__(mensagem)
        self.alert_text, self.tipo, self.durante = alert_text, tipo, durante


class _Relogio:
    """Uma thread só que chama funções quando o prazo delas vence (prazo dos handlers de route).
    agendar() devolve um código; cancelar(código) desliga o aviso. Cancelar um código que já venceu ou já foi
    cancelado não faz nada, então nada se acumula num navegador que fica ligado por semanas."""

    def __init__(self):
        self._heap = []
        self._ativos = set()          # códigos agendados que ainda não venceram nem foram cancelados
        self._cv = threading.Condition()
        self._ids = itertools.count(1)
        self._th, self._fim = None, False

    def agendar(self, atraso, fn):
        with self._cv:
            tok = next(self._ids)
            heapq.heappush(self._heap, (time.monotonic() + atraso, tok, fn))
            self._ativos.add(tok)
            if self._th is None:
                self._th = threading.Thread(target=self._loop, daemon=True, name="vigia-prazos")
                self._th.start()
            self._cv.notify()
        return tok

    def cancelar(self, tok):
        with self._cv:
            self._ativos.discard(tok)
            # muitos cancelados esperando a vez: refaz a fila só com os ativos (memória fica proporcional aos ativos)
            if len(self._heap) > 64 and len(self._heap) > 2 * len(self._ativos):
                self._heap = [x for x in self._heap if x[1] in self._ativos]
                heapq.heapify(self._heap)

    def pendentes(self):
        with self._cv:
            return len(self._ativos)

    def tamanho(self):
        """Itens guardados na fila interna (ativos + cancelados que ainda não saíram)."""
        with self._cv:
            return len(self._heap)

    def parar(self):
        with self._cv:
            self._fim = True
            self._cv.notify()

    def _loop(self):
        while True:
            with self._cv:
                fn = None
                while not self._fim:
                    while self._heap and self._heap[0][1] not in self._ativos:
                        heapq.heappop(self._heap)
                    agora = time.monotonic()
                    if self._heap and self._heap[0][0] <= agora:
                        _, tok, fn = heapq.heappop(self._heap)
                        self._ativos.discard(tok)
                        break
                    self._cv.wait(self._heap[0][0] - agora if self._heap else None)
                if fn is None:
                    return
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                log.warning("erro ao tratar um prazo vencido: %s", e)


# -- fila de entrada dos eventos comuns ------------------------------------------------------------------
# Eventos que não podem se perder: uma espera de navegação, alerta, download ou aba depende deles.
# Tudo que não está na lista de descartáveis é tratado como crítico (o mais seguro para eventos novos).
DESCARTAVEIS = {
    "Network.responseReceived", "Network.dataReceived", "Network.requestWillBeSentExtraInfo",
    "Network.responseReceivedExtraInfo", "Network.resourceChangedPriority", "Network.requestServedFromCache",
    "Network.webSocketFrameReceived", "Network.webSocketFrameSent", "Network.eventSourceMessageReceived",
    "Network.reportingApiReportAdded", "Network.reportingApiReportUpdated", "Network.policyUpdated",
    "Runtime.consoleAPICalled", "Runtime.exceptionThrown", "Log.entryAdded",
    "Page.screencastFrame", "Target.targetInfoChanged",
}


# Críticos de navegação, abas, alertas e downloads: a thread de despacho os entrega antes dos outros, para uma aba
# não esperar atrás de milhares de eventos de rede ou de console de outra aba.
PRIORIDADE_ALTA = ("Page.", "Target.", "Browser.", "Inspector.")


def _chave_juntar(method, sid, params):
    """Eventos repetitivos com a mesma chave são juntados: fica só o mais novo (ou a soma, no dataReceived)."""
    if method == "Browser.downloadProgress" and params.get("state") == "inProgress":
        return ("dl", params.get("guid"))
    if method == "Target.targetInfoChanged":
        return ("ti", (params.get("targetInfo") or {}).get("targetId"))
    if method == "Page.screencastFrame":
        return ("sc", sid)
    if method == "Network.dataReceived":
        return ("dr", sid, params.get("requestId"))
    return None


_evento_atual = threading.local()  # dados do evento que a thread do handler está tratando agora


def recebido_agora():
    """Momento (time.monotonic) em que o evento tratado por esta thread de handler chegou do Chrome, ou None."""
    return getattr(_evento_atual, "recebido", None)


class _Marca:
    """Marca de sincronizar(). Entra nas duas filas da _Entrada; quando a segunda sai, tudo o que chegou antes já saiu."""

    def __init__(self, fn):
        self.fn, self.faltam = fn, 2

    def passou(self):  # só a thread de despacho chama
        self.faltam -= 1
        if not self.faltam:
            self.fn()


class _Entrada:
    """Fila dos eventos comuns entre a leitura e a thread de despacho. A leitura NUNCA espera aqui:
    - eventos críticos (navegação, alertas, abas, fim de download, início e fim de requisição) nunca são descartados;
    - eventos repetitivos são juntados (progresso de download, quadros de screencast, dados recebidos...);
    - se os descartáveis passarem do limite, o mais antigo deles sai e é contado;
    - os críticos têm um teto de segurança (10 vezes o limite): só passam dele se a thread de despacho ficar presa
      por muito tempo, e aí o mais antigo sai, com erro no log, para a memória nunca crescer sem fim.
    Os críticos de navegação, abas, alertas e downloads (PRIORIDADE_ALTA) saem antes dos outros, mas com justiça:
    a cada JUSTICA eventos prioritários seguidos, sai um da fila normal, para ela nunca ficar parada.
    Assim as respostas dos comandos, que a leitura entrega direto, nunca ficam atrás de eventos.

    Estruturas (cada item é [msg, critico, chave, seq]; msg None = item que já saiu):
    - _alta: só críticos prioritários, consumidos na ordem: nunca guarda item morto.
    - _fila: os demais, na ordem de chegada. Descartes deixam itens mortos aqui; quando eles passam dos vivos,
      a fila é refeita só com os vivos (custo diluído), então o tamanho real fica proporcional aos vivos.
    - _desc e _crit_normal: os mesmos itens de _fila, separados por tipo, para achar o mais antigo de cada tipo.
      Como cada um é consumido na ordem, os itens mortos só ficam na frente e saem logo."""

    JUSTICA = 8

    def __init__(self, limite, ao_descartar=None):
        self.limite = limite
        self.limite_criticos = max(limite * 10, 1000)
        self._cv = threading.Condition()
        self._alta = collections.deque()
        self._fila = collections.deque()
        self._desc = collections.deque()
        self._crit_normal = collections.deque()
        self._mortos_fila = 0
        self._n_desc = self._n_crit = 0
        self._chaves = {}
        self._seq = itertools.count()
        self._seguidos_alta = 0
        self._fim = False
        self._ao_descartar = ao_descartar
        self.descartados_por_metodo = {}  # quantos de cada evento saíram pelo limite
        self.est = {"entrada_pico": 0, "entrada_descartados": 0, "entrada_juntados": 0, "entrada_criticos_pico": 0,
                    "entrada_descartaveis_pico": 0, "entrada_criticos_descartados": 0, "entrada_compactacoes": 0}

    # -- auxiliares (com a trava) --
    @staticmethod
    def _frente_viva(d):
        while d and d[0][0] is None:
            d.popleft()
        return d[0] if d else None

    def _matar(self, item, na_fila):
        """Tira um item vivo (descarte). Ele fica morto em _fila até a próxima compactação."""
        msg, item[0] = item[0], None
        if item[2] is not None and self._chaves.get(item[2]) is item:
            del self._chaves[item[2]]
        if na_fila:
            self._mortos_fila += 1
            if self._mortos_fila > 1000 and self._mortos_fila > len(self._fila) // 2:
                self._fila = collections.deque(x for x in self._fila if x[0] is not None)
                self._mortos_fila = 0
                self.est["entrada_compactacoes"] += 1
        return msg

    def put(self, msg):
        method, sid, params = msg.get("method"), msg.get("sessionId"), msg.get("params") or {}
        critico = method not in DESCARTAVEIS
        alta = critico and bool(method) and method.startswith(PRIORIDADE_ALTA)
        chave = _chave_juntar(method, sid, params)
        tirados = []
        with self._cv:
            item = self._chaves.get(chave) if chave is not None else None
            if item is not None and item[0] is not None:          # junta com o pendente de mesma chave
                antigo = item[0]
                if method == "Network.dataReceived":
                    pa = antigo.get("params") or {}
                    for k in ("dataLength", "encodedDataLength"):
                        params[k] = params.get(k, 0) + pa.get(k, 0)
                item[0] = msg
                self.est["entrada_juntados"] += 1
                tirados.append(antigo)
            else:
                item = [msg, critico, chave, next(self._seq)]
                if chave is not None:
                    self._chaves[chave] = item
                if alta:
                    self._alta.append(item)
                else:
                    self._fila.append(item)
                    (self._crit_normal if critico else self._desc).append(item)
                if critico:
                    self._n_crit += 1
                    self.est["entrada_criticos_pico"] = max(self.est["entrada_criticos_pico"], self._n_crit)
                    while self._n_crit > self.limite_criticos:
                        a, b = self._frente_viva(self._alta), self._frente_viva(self._crit_normal)
                        velho = a if (b is None or (a is not None and a[3] < b[3])) else b
                        if velho is None:
                            break
                        (self._alta if velho is a else self._crit_normal).popleft()
                        self._matar(velho, velho is b)
                        self._n_crit -= 1
                        self.est["entrada_criticos_descartados"] += 1
                        if self.est["entrada_criticos_descartados"] in (1, 100, 1000):
                            log.error("a thread de despacho está presa: %d eventos críticos descartados",
                                      self.est["entrada_criticos_descartados"])
                else:
                    self._n_desc += 1
                    while self._n_desc > self.limite:
                        velho = self._frente_viva(self._desc)
                        if velho is None:
                            break
                        self._desc.popleft()
                        tirado = self._matar(velho, True)
                        tirados.append(tirado)
                        self._n_desc -= 1
                        self.est["entrada_descartados"] += 1
                        m = tirado.get("method")
                        self.descartados_por_metodo[m] = self.descartados_por_metodo.get(m, 0) + 1
                    if self._n_desc > self.est["entrada_descartaveis_pico"]:  # depois do descarte: o que ficou guardado
                        self.est["entrada_descartaveis_pico"] = self._n_desc
                self.est["entrada_pico"] = max(self.est["entrada_pico"], self._n_desc + self._n_crit)
            self._cv.notify()
        if self._ao_descartar:
            for m in tirados:  # fora da trava (ex.: confirmar um quadro de screencast que saiu)
                self._ao_descartar(m)

    def marcar(self, fn):
        """Chama fn, na thread de despacho, depois que todos os eventos que já estão nas filas forem tratados."""
        marca = _Marca(fn)
        with self._cv:
            self._alta.append([marca, True, None, next(self._seq)])
            normal = [marca, True, None, next(self._seq)]
            self._fila.append(normal)
            self._crit_normal.append(normal)
            self._n_crit += 2
            self._cv.notify()

    def _tirar(self, d):
        """Tira o próximo item vivo de d (alta ou fila), ou None."""
        while d:
            item = d.popleft()
            msg = item[0]
            if msg is None:
                if d is self._fila:
                    self._mortos_fila -= 1
                continue
            item[0] = None
            if item[1]:
                self._n_crit -= 1
                if d is self._fila:
                    self._frente_viva(self._crit_normal)
            else:
                self._n_desc -= 1
                self._frente_viva(self._desc)
            if item[2] is not None and self._chaves.get(item[2]) is item:
                del self._chaves[item[2]]
            return msg
        return None

    def get(self):
        """Próximo evento; None quando a conexão fecha. Prioritários primeiro, com justiça para a fila normal."""
        with self._cv:
            while True:
                msg = None
                if self._alta and self._seguidos_alta < self.JUSTICA:
                    msg = self._tirar(self._alta)
                    if msg is not None:
                        self._seguidos_alta += 1
                        return msg
                msg = self._tirar(self._fila)
                if msg is not None:
                    self._seguidos_alta = 0
                    return msg
                msg = self._tirar(self._alta)
                if msg is not None:
                    self._seguidos_alta = 0  # a fila normal está vazia: ninguém espera
                    return msg
                if self._fim:
                    return None
                self._cv.wait()

    def fechar(self):
        with self._cv:
            self._fim = True
            self._cv.notify_all()

    def qsize(self):
        with self._cv:
            return self._n_desc + self._n_crit

    def tamanhos(self):
        with self._cv:
            return self._n_crit, self._n_desc

    def estruturas(self):
        """Tamanho real de cada estrutura interna (itens guardados, vivos ou mortos)."""
        with self._cv:
            return {"alta": len(self._alta), "fila": len(self._fila), "fila_mortos": self._mortos_fila,
                    "descartaveis": len(self._desc), "criticos_normais": len(self._crit_normal),
                    "chaves": len(self._chaves)}


class Connection:
    """Um websocket para o navegador inteiro. Cada aba é uma 'sessão' dentro dele
    (Target.attachToTarget com flatten=True), então um único socket serve tudo."""

    def __init__(self, ws_url, timeout=30, workers=16, max_fila=1024, max_entrada=10000):
        try:
            self.ws = websocket.create_connection(ws_url, suppress_origin=True,
                                                  timeout=timeout,  # só para conectar; veja settimeout abaixo
                                                  http_no_proxy=["127.0.0.1", "localhost"],
                                                  enable_multithread=True,
                                                  # o Chrome sempre manda UTF-8 válido; a checagem em Python puro custava dezenas
                                                  # de microssegundos por mensagem e atrasava as respostas numa rajada
                                                  skip_utf8_validation=True)
        except websocket.WebSocketTimeoutException:
            raise TimeoutError(f"o Chrome não aceitou a conexão em {timeout}s") from None
        self.ws.settimeout(None)      # a leitura espera o próximo evento o tempo que for
        self.timeout, self.ws_url = timeout, ws_url
        self._ids = itertools.count(1)
        self._pending = {}
        # (lista de (method, session_id, callback), {method: só os ouvintes dele}). Cada mudança troca o par inteiro,
        # então quem está percorrendo a lista antiga não é atrapalhado; o índice é montado quando um evento chega.
        self._ouvintes = ([], {})
        self._trava_ouvintes = threading.Lock()
        self._lock = threading.Lock()
        self._closed = False
        self._fechando = False        # close() já foi chamado
        self._esperas = set()         # Futures que falham se a conexão cair (wait_event, sincronizar)
        self._despacho_fim = False    # a thread de despacho já entregou tudo e terminou
        # Eventos comuns (navegação, downloads, console...) vão para a _Entrada, que a thread de despacho esvazia.
        # A leitura nunca espera nela; veja _Entrada para o que acontece quando ela enche.
        self.max_entrada = max_entrada
        self._ultimos_avisos = {}
        self._events = _Entrada(max_entrada, ao_descartar=self._evento_descartado)
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="vigia-evento")
        # Eventos que rodam código do usuário (route, autenticação, expose_function) não passam pela fila comum:
        # a leitura os entrega direto ao grupo de threads, que tem limite de tarefas (rodando + esperando).
        # Sem vaga, roda na hora a resposta padrão de ao_lotar (ex.: a requisição segue sem o handler).
        # Assim nenhuma thread espera vaga e um evento comum nunca fica atrás de um handler lento.
        self.workers, self.max_fila = workers, max_fila
        self._vagas = threading.BoundedSemaphore(workers + max_fila)
        self._em_uso = 0
        self.ao_lotar = {}            # método -> fn(params, session_id)
        self.estatisticas = {"eventos_sem_vaga": 0, "prazos_vencidos": 0, "em_uso_pico": 0,
                             "rodando_pico": 0, "esperando_pico": 0,
                             # quanto um evento de handler esperou um trabalhador livre (da leitura até o handler)
                             "handlers_iniciados": 0, "espera_trabalhador_ms_total": 0.0, "espera_trabalhador_ms_max": 0.0}
        self._rodando = 0
        self.relogio = _Relogio()
        self._reader = threading.Thread(target=self._read_loop, daemon=True, name="vigia-leitor")
        self._reader.start()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, daemon=True, name="vigia-eventos")
        self._dispatcher.start()

    # -- envio/recebimento -------------------------------------------------
    def send(self, method, params=None, session_id=None, timeout=None):
        if threading.current_thread() is self._reader:  # ela é quem receberia a resposta: esperar travaria tudo
            raise CDPError(f"{method}: a thread que lê o Chrome não pode esperar uma resposta; use send_async()")
        fut = self.send_async(method, params, session_id)
        t = timeout if timeout is not None else self.timeout
        try:
            return fut.result(t)
        except (TimeoutError, _PrazoDoFuture):
            raise TimeoutError(f"o Chrome não respondeu {method} em {t}s") from None
        finally:
            with self._lock:
                self._pending.pop(fut.mid, None)

    def send_async(self, method, params=None, session_id=None):
        if self._closed:
            raise CDPError("conexão com o navegador fechada")
        mid = next(self._ids)
        fut = Future()
        fut.sessao, fut.mid, fut.enviado = session_id, mid, time.monotonic()
        msg = {"id": mid, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        try:
            # NaN e Infinity não existem em JSON: o Chrome recusaria sem dizer de qual comando, e a espera iria até o prazo
            dados = json.dumps(msg, allow_nan=False)
        except (TypeError, ValueError, RecursionError) as e:
            raise CDPError(f"não deu para enviar {method}: {e}") from e
        with self._lock:
            if self._closed:  # caiu agora há pouco: quem falha os pendentes já passou, e este ficaria esperando
                raise CDPError("conexão com o navegador fechada")
            self._pending[mid] = fut
        try:
            self.ws.send(dados)
        except Exception as e:  # não deixa o Future pendurado para sempre
            with self._lock:
                self._pending.pop(mid, None)
            raise CDPError(f"não deu para enviar {method}: {e}") from e
        return fut

    def falhar_sessao(self, session_id, motivo, erro=CDPError, antes=None):
        """Faz os comandos que esperam resposta de uma aba falharem na hora (a aba caiu e não vai responder).
        erro(motivo) cria a exceção; com `antes` (time.monotonic), só falham os comandos enviados até esse momento."""
        with self._lock:
            alvos = [(k, f) for k, f in self._pending.items() if getattr(f, "sessao", None) == session_id
                     and (antes is None or f.enviado <= antes)]
            for k, _ in alvos:
                del self._pending[k]
        for _, f in alvos:
            if not f.done():
                f.set_exception(erro(motivo))
        return len(alvos)

    def _handle_raw(self, raw):
        """Trata uma mensagem do Chrome. Uma mensagem inválida é ignorada (com aviso no log)."""
        try:
            msg = _ler_json(raw)
        except (ValueError, TypeError, RecursionError) as e:
            log.warning("mensagem inválida do Chrome ignorada: %s", e)
            m = _ID_DA_RESPOSTA.match(raw) if isinstance(raw, str) else None
            with self._lock:
                fut = self._pending.pop(int(m.group(1)), None) if m else None
            if fut and not fut.done():  # era a resposta de um comando: ele falha agora, sem esperar o prazo
                fut.set_exception(CDPError(f"o Chrome mandou uma resposta que não deu para ler: {e}"))
            return
        if not isinstance(msg, dict):
            return
        if "id" in msg:
            with self._lock:
                fut = self._pending.pop(msg["id"], None)
            if fut and not fut.done():
                if "error" in msg:
                    err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
                    fut.set_exception(CDPError(f"{err.get('message')} ({err.get('data', '')})"))
                else:
                    fut.set_result(msg.get("result", {}))
        elif msg.get("method") in EVENTOS_PARALELOS:
            self._despachar_paralelo(msg)
        else:
            self._entrar(msg)

    def _entrar(self, msg):
        n0 = self._events.est["entrada_descartados"]
        self._events.put(msg)  # nunca bloqueia
        n = self._events.est["entrada_descartados"]
        if n != n0 and self._pode_avisar("entrada"):
            log.warning("fila de entrada cheia (%d eventos descartáveis): %d descartados até agora; um ouvinte "
                        "está segurando a thread de despacho?", self.max_entrada, n)

    AVISO_A_CADA = 5.0  # segundos entre avisos repetidos de fila cheia

    def _pode_avisar(self, tipo):
        """No máximo um aviso de cada tipo a cada AVISO_A_CADA segundos. Esses avisos saem da thread que lê o
        Chrome, e escrever no console (lento no Windows) atrasaria as respostas dos comandos."""
        agora = time.monotonic()
        ultimo = self._ultimos_avisos.get(tipo)
        if ultimo is not None and agora - ultimo < self.AVISO_A_CADA:
            return False
        self._ultimos_avisos[tipo] = agora
        return True

    def _evento_descartado(self, msg):
        """Um quadro de screencast que saiu da fila ainda precisa de confirmação, senão o Chrome para de mandar."""
        if msg.get("method") == "Page.screencastFrame":
            try:
                self.send_async("Page.screencastFrameAck", {"sessionId": msg["params"]["sessionId"]}, msg.get("sessionId"))
            except Exception:  # noqa: BLE001
                pass

    def _despachar_paralelo(self, msg):
        """Entrega um evento de handler ao grupo de threads, sem esperar. Sem vaga: resposta padrão."""
        method, sid, params = msg.get("method"), msg.get("sessionId"), msg.get("params", {})
        for m, s, cb in self._ouvintes_de(method):
            if s is None or s == sid:
                if not self._vagas.acquire(blocking=False):
                    self._sem_vaga(method, params, sid, m == "*")
                    continue
                with self._lock:
                    self._em_uso += 1
                    if self._em_uso > self.estatisticas["em_uso_pico"]:
                        self.estatisticas["em_uso_pico"] = self._em_uso
                    esperando = self._em_uso - self._rodando
                    if esperando > self.estatisticas["esperando_pico"]:
                        self.estatisticas["esperando_pico"] = esperando
                try:
                    self._pool.submit(self._na_fila, method, cb, params, m == "*", time.monotonic())
                except RuntimeError:  # o grupo de threads já foi fechado
                    with self._lock:
                        self._em_uso -= 1
                    self._vagas.release()

    def _read_loop(self):
        while not self._closed:
            try:
                raw = self.ws.recv()
            except Exception:
                break
            if raw:
                try:
                    self._handle_raw(raw)
                except Exception as e:  # noqa: BLE001 - uma mensagem estranha não derruba a leitura (e com ela tudo)
                    log.warning("erro ao tratar uma mensagem do Chrome: %s: %s", type(e).__name__, e)
        self._falhar_pendentes()
        self._events.fechar()

    def _falhar_pendentes(self):
        with self._lock:
            self._closed = True  # com a trava: depois daqui send_async() não registra mais nada
            pend, self._pending = list(self._pending.values()), {}
        for fut in pend:
            if not fut.done():
                fut.set_exception(CDPError("conexão com o navegador fechada"))

    def _na_fila(self, method, cb, params, todos, recebido=None):
        espera = (time.monotonic() - recebido) * 1000 if recebido is not None else 0.0
        with self._lock:
            self._rodando += 1
            if self._rodando > self.estatisticas["rodando_pico"]:
                self.estatisticas["rodando_pico"] = self._rodando
            e = self.estatisticas
            e["handlers_iniciados"] += 1
            e["espera_trabalhador_ms_total"] += espera
            if espera > e["espera_trabalhador_ms_max"]:
                e["espera_trabalhador_ms_max"] = espera
        _evento_atual.recebido = recebido  # a Requisicao de route() guarda quando o evento chegou
        try:
            # Requisições pausadas que esperavam um trabalhador quando a conexão fechou: não existem mais, e rodar
            # centenas de handlers lentos só seguraria a saída do Python. As chamadas de expose_function() ainda rodam.
            if not (self._closed and method.startswith("Fetch.")):
                self._chamar(method, cb, params, todos)
        finally:
            with self._lock:
                self._rodando -= 1
                self._em_uso -= 1
            self._vagas.release()

    def _sem_vaga(self, method, params, sid, todos):
        self.estatisticas["eventos_sem_vaga"] += 1
        fn = None if todos else self.ao_lotar.get(method)
        n = self.estatisticas["eventos_sem_vaga"]
        if self._pode_avisar("handlers"):
            log.warning("fila de eventos cheia (limite %d): %d eventos sem vaga até agora; %s %s",
                        self.workers + self.max_fila, n, method, "recebeu a resposta padrão" if fn else "foi descartado")
        if fn:
            try:
                fn(params, sid)
            except Exception as e:  # noqa: BLE001
                log.warning("resposta padrão de %s falhou: %s", method, e)

    def fila(self):
        """Estado das filas. Handlers: rodando (no máximo `workers`) e esperando um trabalhador; em_uso é a soma,
        com limite `limite`. Entrada: eventos comuns esperando a thread de despacho, críticos e descartáveis."""
        with self._lock:
            em_uso, rodando = self._em_uso, self._rodando
        criticos, descartaveis = self._events.tamanhos()
        return dict(self.estatisticas, **self._events.est, em_uso=em_uso, rodando=rodando, esperando=em_uso - rodando,
                    trabalhadores=self.workers, limite=self.workers + self.max_fila,
                    entrada=criticos + descartaveis, entrada_criticos=criticos, entrada_descartaveis=descartaveis,
                    entrada_limite=self.max_entrada, entrada_limite_criticos=self._events.limite_criticos,
                    entrada_descartados_por_metodo=dict(self._events.descartados_por_metodo),
                    entrada_estruturas=self._events.estruturas(),
                    prazos_ativos=self.relogio.pendentes(), prazos_guardados=self.relogio.tamanho())

    def _chamar(self, method, cb, params, todos=False):
        try:
            cb(method, params) if todos else cb(params)
        except BaseException as e:  # noqa: BLE001 - um erro num ouvinte não derruba os outros. sys.exit() e
            # pytest.fail() não são Exception: sem isto, encerravam a thread de despacho e nenhum evento chegava mais
            log.warning("erro ao tratar %s: %s", method, e if isinstance(e, Exception) else repr(e))

    def _dispatch_loop(self):
        while True:
            msg = self._events.get()
            if msg is None:
                break
            if msg.__class__ is _Marca:
                msg.passou()
                continue
            method, sid, params = msg.get("method"), msg.get("sessionId"), msg.get("params", {})
            for m, s, cb in self._ouvintes_de(method):
                if s is None or s == sid:
                    self._chamar(method, cb, params, m == "*")

        with self._lock:
            self._despacho_fim = True
            esperas, self._esperas = self._esperas, set()
        for fut in esperas:
            if not fut.done():
                fut.set_exception(CDPError("conexão com o navegador fechada"))

    def _nova_espera(self):
        """Future que falha se a conexão cair antes de alguém completá-lo. Quem cria chama _fim_espera() no final."""
        fut = Future()
        with self._lock:
            if self._despacho_fim:
                raise CDPError("conexão com o navegador fechada")
            self._esperas.add(fut)
        return fut

    def _fim_espera(self, fut):
        with self._lock:
            self._esperas.discard(fut)

    def sincronizar(self, timeout=2.0):
        """Espera a thread de despacho tratar todos os eventos que já chegaram. Depois de um comando respondido,
        isso garante que os eventos que o Chrome mandou antes da resposta já passaram pelos ouvintes.
        Devolve False se isso não aconteceu no prazo, se a conexão caiu, ou na hora quando é chamado de dentro de um
        ouvinte: ali os eventos seguintes só andam depois que o ouvinte voltar, e esperar só gastaria o prazo."""
        if threading.current_thread() in (self._dispatcher, self._reader):
            return False
        try:
            fut = self._nova_espera()
        except CDPError:
            return False
        try:
            self._events.marcar(lambda: fut.done() or fut.set_result(True))
            return fut.result(timeout)
        except (TimeoutError, _PrazoDoFuture, CDPError):
            return False
        finally:
            self._fim_espera(fut)

    # -- eventos -------------------------------------------------------------
    def on(self, method, callback, session_id=None):
        item = (method, session_id, callback)
        with self._trava_ouvintes:
            self._ouvintes = (self._ouvintes[0] + [item], {})
        return item

    def off(self, item):
        with self._trava_ouvintes:
            lista = list(self._ouvintes[0])
            try:
                lista.remove(item)
            except ValueError:
                return
            self._ouvintes = (lista, {})

    def off_session(self, session_id):
        """Remove todos os ouvintes de uma aba (chamado ao fechar a aba)."""
        with self._trava_ouvintes:
            self._ouvintes = ([l for l in self._ouvintes[0] if l[1] != session_id], {})

    @property
    def _listeners(self):
        return self._ouvintes[0]

    def _ouvintes_de(self, method):
        """Os ouvintes de um evento (e os de "*"), na ordem em que foram registrados."""
        lista, indice = self._ouvintes
        achados = indice.get(method)
        if achados is None:
            achados = indice[method] = [l for l in lista if l[0] == method or l[0] == "*"]
        return achados

    def wait_event(self, method, session_id=None, timeout=30, predicate=None, trigger=None):
        """Espera um evento. `trigger` roda depois de registrar o ouvinte (evita perder o evento)."""
        fut, box = self._nova_espera(), {}

        def cb(params):
            if not fut.done() and (predicate is None or predicate(params)):
                try:
                    fut.set_result(params)
                except InvalidStateError:  # outro trabalhador entregou antes
                    pass
        item = self.on(method, cb, session_id)
        try:
            if trigger:
                box["trigger_result"] = trigger()
            try:
                return fut.result(timeout), box.get("trigger_result")
            except (TimeoutError, _PrazoDoFuture):
                raise TimeoutError(f"evento {method} não chegou em {timeout}s") from None
        finally:
            self.off(item)
            self._fim_espera(fut)

    PRAZO_DESPEDIDA = 1.0  # segundos que close() espera o Chrome responder à despedida antes de cortar a conexão

    def close(self):
        """Fecha a conexão. Pode ser chamado mais de uma vez e de qualquer thread. Não fica preso nem com o Chrome
        congelado: depois de PRAZO_DESPEDIDA a conexão é cortada."""
        with self._lock:
            repetido, self._fechando, self._closed = self._fechando, True, True
        if repetido:
            return
        prazo, sock = self.PRAZO_DESPEDIDA, self.ws.sock
        try:
            # ws.close() não serve aqui: espera, sem prazo, a trava que a thread de leitura segura dentro do recv()
            self.ws.settimeout(prazo)
            if self._reader.is_alive() and self.ws.lock.acquire(timeout=prazo):  # sem a trava, um envio está preso
                self.ws.lock.release()
                self.ws.send_close()
                if threading.current_thread() is not self._reader:
                    self._reader.join(prazo)
        except Exception:  # noqa: BLE001 - a conexão já tinha caído
            pass
        try:
            sock.shutdown(socket.SHUT_RDWR)  # acorda quem ainda estiver lendo ou escrevendo
        except (OSError, AttributeError):
            pass
        self.ws.shutdown()
        self._falhar_pendentes()
        self._events.fechar()
        self._pool.shutdown(wait=False)
        self.relogio.parar()
