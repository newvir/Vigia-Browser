"""Memória de um processo para os benchmarks: PSS no Linux, USS no Windows e no Mac."""
import psutil

aproximados = set()  # PIDs medidos por RSS, porque o sistema não deixou ler o PSS


def mem_bytes(p):
    """Bytes do processo `p`. Como usuário comum no Linux, o kernel não deixa ler o PSS dos processos que o sandbox do
    Chrome isola: aí vale o RSS, que conta as páginas compartilhadas inteiras (dá mais do que é, nunca menos)."""
    try:
        m = p.memory_full_info()
        return getattr(m, "pss", None) or m.uss
    except psutil.NoSuchProcess:
        return 0
    except psutil.Error:
        try:
            r = p.memory_info().rss
        except psutil.Error:
            return 0
        aproximados.add(p.pid)
        return r


def mem_mb(p):
    return mem_bytes(p) / 2**20


def avisar():
    """Diz no fim se algum número não é comparável. Devolve quantos processos foram medidos por RSS."""
    if aproximados:
        print(f"AVISO: {len(aproximados)} processos medidos por RSS (sem permissão para ler o PSS): a RAM saiu maior do que "
              "é. Para comparar, rode como root ou com o mesmo usuário e as mesmas opções para todos.", flush=True)
    return len(aproximados)
