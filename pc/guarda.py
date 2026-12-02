"""Cão de guarda do FTCam: se o programa congelar, anota onde travou e se fecha
pro vigia reabrir.

Por quê: em dez/2026 o processo inteiro congelou logo depois de uma atualização
(nem servidor, nem câmeras, nem IA). A porta continuou aberta, então o vigia, que
só testa se a porta conecta, achou que estava tudo bem e o FTCam ficou horas sem
gravar.

Como: uma thread pergunta ao próprio servidor (/api/ping) a cada 20 s. Cada resposta
rearma o faulthandler. Se ninguém rearmar no prazo, o faulthandler (que roda em C e
não precisa do GIL, então funciona mesmo com o Python todo parado) escreve a pilha de
cada thread em dados/travamento.txt e encerra o processo. O vigia reabre em até 2 min,
e o FTCam novo copia a pilha pro diário.
"""
import faulthandler
import http.client
import threading
import time
from datetime import datetime

from core import DATA_DIR, LOG

ARQ = DATA_DIR / "travamento.txt"
PRAZO_INICIO = 300  # pra subir: folga grande (instalar aiortc, IA, câmeras...)
PRAZO = 240         # depois de no ar: 4 min sem responder = travado
INTERVALO = 20

_FH = None  # o faulthandler escreve direto nesse arquivo; precisa ficar aberto


def _armar(seg):
    faulthandler.dump_traceback_later(seg, repeat=False, file=_FH, exit=True)


def relatar_anterior(arq=None):
    """Se o FTCam anterior foi fechado travado, joga a pilha no diário."""
    arq = arq or ARQ
    try:
        if not arq.exists() or arq.stat().st_size == 0:
            return
        quando = datetime.fromtimestamp(arq.stat().st_mtime).strftime("%d/%m %H:%M:%S")
        txt = arq.read_text(encoding="utf-8", errors="replace").strip()
        LOG.info(f"o FTCam anterior congelou e o cão de guarda fechou ele às {quando}; "
                 f"onde cada parte estava parada:\n{txt[:30000]}")
        arq.replace(arq.with_name("travamento-anterior.txt"))
    except Exception:
        pass


def _responde(porta):
    try:
        c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
        try:
            c.request("GET", "/api/ping")
            return c.getresponse().status == 200
        finally:
            c.close()
    except Exception:
        return False


def _vigiar(porta, prazo, intervalo):
    while True:
        time.sleep(intervalo)
        if _responde(porta):
            _armar(prazo)  # respondeu: mais um prazo inteiro


def ligar(porta, arq=None, prazo_inicio=PRAZO_INICIO, prazo=PRAZO, intervalo=INTERVALO):
    """Chamar cedo, assim que este processo for o FTCam de verdade (antes das câmeras)."""
    global _FH
    arq = arq or ARQ
    relatar_anterior(arq)
    try:
        _FH = open(arq, "a", encoding="utf-8")
        _armar(prazo_inicio)
    except Exception as e:
        LOG.info(f"cão de guarda não ligou ({e.__class__.__name__})")
        return False
    threading.Thread(target=_vigiar, args=(porta, prazo, intervalo), daemon=True, name="guarda").start()
    return True
