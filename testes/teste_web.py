"""Teste da versão web (facincanitech.github.io/ftcam/web), a parte que roda no PC:
- o HD sai do MP4 fragmentado do gravador sem recodificar: o leitor tem que entregar quadros
  H.264 certinhos (amostra_hd.mp4 foi feito com as MESMAS opções do gravador);
- o canal de dados do site é SÓ leitura: lista, foto, miniatura e clipe; nada fora da pasta
  das gravações, e nenhum pedido que mude ou apague alguma coisa.
Roda no GitHub antes de publicar: python testes/teste_web.py pc"""
import asyncio
import json
import os
import shutil
import struct
import sys
import tempfile
from datetime import datetime
from pathlib import Path

PC = os.path.abspath(sys.argv[1])
sys.path.insert(0, PC)
os.chdir(PC)

import engine  # noqa: E402
import remoto_midia  # noqa: E402

falhas = []


def confere(nome, cond, extra=""):
    print(("ok   " if cond else "FALHOU ") + nome + (f"  [{extra}]" if extra and not cond else ""), flush=True)
    if not cond:
        falhas.append(nome)


# ------------------------------------------------------------ MP4 fragmentado → quadros H.264
buf = (Path(__file__).parent / "amostra_hd.mp4").read_bytes()
init, frags, pend, i = b"", [], None, 0
while i < len(buf):   # separa igual ao engine._pipe_mp4: cabeçalho (ftyp+moov) e pedaços (moof+mdat)
    tam, tipo = struct.unpack_from(">I4s", buf, i)
    box = buf[i:i + tam]
    i += tam
    if tipo in (b"ftyp", b"moov"):
        init += box
    elif tipo == b"moof":
        pend = box
    elif tipo == b"mdat" and pend:
        frags.append(pend + box)
        pend = None
lei = remoto_midia.LeitorFMP4(init)
confere("lê o cabeçalho (SPS/PPS do H.264)", lei.ok and lei.sps_pps.startswith(b"\0\0\0\1\x67"))
quadros = [q for f in frags for q in lei.quadros(f)]
confere("60 quadros (4 s a 15 fps)", len(quadros) == 60, len(quadros))
pts = [q[0] for q in quadros]
confere("horários sempre crescendo", all(b > a for a, b in zip(pts, pts[1:])))
confere("1/15 s entre quadros", abs((pts[1] - pts[0]) / lei.escala - 1 / 15) < 0.002, (pts[1] - pts[0], lei.escala))
chaves = [k for k, q in enumerate(quadros) if q[1]]
confere("quadro-chave a cada 30", chaves == [0, 30], chaves)
confere("todo quadro vira Annex-B (00 00 00 01)", all(q[2].startswith(b"\0\0\0\1") for q in quadros))
confere("quadro-chave leva SPS/PPS na frente (o navegador começa por ele)",
        all(quadros[k][2].startswith(lei.sps_pps) for k in chaves))
confere("cabeçalho quebrado não derruba", not remoto_midia.LeitorFMP4(b"lixo").ok)


class W:   # gravador de mentira
    def __init__(self, init, codec):
        self.hd_init, self.hd_codec = init, codec


confere("HD disponível só com H.264 do gravador", remoto_midia.hd_disponivel(W(init, "avc1.640028"))
        and not remoto_midia.hd_disponivel(W(init, "hvc1")) and not remoto_midia.hd_disponivel(W(None, "avc1"))
        and not remoto_midia.hd_disponivel(None))

# ------------------------------------------------------------ canal de dados (só leitura)
tmp = Path(tempfile.mkdtemp())
rec = tmp / "gravacoes"
segredo = tmp / "dados" / "config.json"
segredo.parent.mkdir(parents=True)
segredo.write_text('{"senha": "nao-pode-sair"}', encoding="utf-8")
dia = datetime.now().strftime("%Y-%m-%d")
pasta = rec / "cam1" / dia
pasta.mkdir(parents=True)
CLIPE = os.urandom(200_000)   # maior que um pedaço: chega em vários
for hora in ("08-00-00", "09-30-00"):
    (pasta / f"{hora}.mp4").write_bytes(CLIPE)
    (pasta / f"{hora}.jpg").write_bytes(b"\xff\xd8jpg" + hora.encode())
    (pasta / f"{hora}.json").write_text(json.dumps({"tipo": "pessoa", "objetos": {"pessoa": 1}, "duracao": 9}),
                                        encoding="utf-8")


class Cfg:
    def get(self):
        return {"cameras": [{"id": "cam1", "nome": "Garagem"}]}

    def recordings_dir(self):
        return rec


class Trab:
    def jpeg_previa(self, larg, q):
        return b"\xff\xd8previa%d" % larg


class Mgr:   # as funções de verdade do engine, numa pasta de teste
    cfg = Cfg()
    list_alerts = engine.Manager.list_alerts
    clip_path = engine.Manager.clip_path

    def worker(self, cid):
        return Trab() if cid == "cam1" else None


class Canal:   # imita o RTCDataChannel do aiortc
    readyState = "open"
    bufferedAmount = 0

    def __init__(self):
        self.saida, self.h = [], {}

    def on(self, ev):
        def deco(f):
            self.h[ev] = f
            return f
        return deco

    def send(self, m):
        self.saida.append(m)


async def pede(ch, **p):
    antes = len(ch.saida)
    ch.h["message"](json.dumps(p))
    for _ in range(100):
        await asyncio.sleep(0.02)
        msgs = ch.saida[antes:]
        cab = next((json.loads(m) for m in msgs if isinstance(m, str)), None)
        if cab is None:
            continue
        if "bin" not in cab:
            return cab, None
        dados = b"".join(m[4:] for m in msgs if isinstance(m, bytes) and struct.unpack(">I", m[:4])[0] == p["n"])
        if len(dados) >= cab["bin"]:
            return cab, dados
    return None, None


async def canal():
    ch = Canal()
    remoto_midia.atender_canal(ch, Mgr())
    cab, _ = await pede(ch, n=1, q="alertas")
    lista = (cab or {}).get("r") or []
    confere("lista as gravações (mais nova primeiro)",
            [a["id"] for a in lista] == [f"cam1/{dia}/09-30-00", f"cam1/{dia}/08-00-00"], lista)
    confere("lista só com o resumo (sem caminho de arquivo)",
            lista and set(lista[0]) == {"id", "cam", "camera", "tipo", "inicio", "duracao", "mb", "objetos", "rostos", "pets"},
            lista and sorted(lista[0]))
    cab, dados = await pede(ch, n=2, q="clipe", alerta=lista[0]["id"])
    confere("clipe chega inteiro, em pedaços", dados == CLIPE and cab["tipo"] == "video/mp4", cab)
    confere("pedaços pequenos (todo navegador aceita)",
            max(len(m) for m in ch.saida if isinstance(m, bytes)) <= remoto_midia.PEDACO + 4)
    cab, dados = await pede(ch, n=3, q="miniatura", alerta=lista[0]["id"])
    confere("miniatura", dados == b"\xff\xd8jpg09-30-00", dados)
    cab, dados = await pede(ch, n=4, q="foto", cam="cam1", larg=99999)
    confere("foto da câmera (largura limitada)", dados == b"\xff\xd8previa960", dados)
    for n, alvo in enumerate(("../dados/config", "../../dados/config", f"cam1/{dia}/../../../dados/config"), 10):
        cab, dados = await pede(ch, n=n, q="clipe", alerta=alvo)
        confere(f"não sai da pasta das gravações ({alvo})", dados is None and cab and cab.get("erro"), cab)
    for n, q in enumerate(("apagar", "config", "salvar", "excluir"), 20):
        cab, _ = await pede(ch, n=n, q=q, alerta=lista[0]["id"])
        confere(f"pedido '{q}' recusado (site é só pra ver)", cab and cab.get("erro") == "pedido desconhecido", cab)
    confere("nenhuma gravação sumiu", len(list(pasta.glob("*.mp4"))) == 2)


try:
    asyncio.run(canal())
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n" + ("TUDO OK" if not falhas else f"{len(falhas)} FALHA(S): {falhas}"), flush=True)
os._exit(1 if falhas else 0)
