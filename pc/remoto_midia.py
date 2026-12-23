"""Peças do acesso de fora usadas pela versão web (facincanitech.github.io/ftcam/web).

- HD sem recodificar: o gravador já gera o vídeo original da câmera em MP4 fragmentado (é o HD
  da janela). Aqui ele vira pacotes H.264 pro WebRTC. Não abre outra conexão com a câmera (a Tapo
  aceita poucas) e o PC quase não gasta processador.
- Som: o MP3 que o gravador já solta, decodificado pro WebRTC.
- Canal de dados: SÓ leitura (lista de câmeras, foto, lista de gravações, miniatura e clipe).
  Nada aqui muda ajuste nenhum.

A parte de MP4 é Python puro (o teste roda sem aiortc). O aiortc/PyAV só é importado quando
alguém assiste de fora (eles são instalados só quando liga o acesso de fora).
"""
import asyncio
import fractions
import json
import queue
import struct


INICIO = b"\x00\x00\x00\x01"
TB90 = fractions.Fraction(1, 90000)
PEDACO = 16 * 1024            # pedaço de arquivo por mensagem (todo navegador aceita)
FILA_MAX = 1024 * 1024        # segura o envio se o canal tiver 1 MB parado (não estoura a memória)


# ---------------------------------------------------------------- MP4 fragmentado
def _caixas(buf, ini=0, fim=None):
    """Percorre as caixas (box) de um MP4: devolve (tipo, início do conteúdo, fim)."""
    fim = len(buf) if fim is None else fim
    i = ini
    while i + 8 <= fim:
        tam, tipo = struct.unpack_from(">I4s", buf, i)
        cab = 8
        if tam == 1:
            tam = struct.unpack_from(">Q", buf, i + 8)[0]
            cab = 16
        elif tam == 0:
            tam = fim - i
        if tam < cab or i + tam > fim:
            return
        yield tipo, i + cab, i + tam
        i += tam


def _filho(buf, ini, fim, *caminho):
    for tipo, a, b in _caixas(buf, ini, fim):
        if tipo == caminho[0]:
            return (a, b) if len(caminho) == 1 else _filho(buf, a, b, *caminho[1:])
    return None


class LeitorFMP4:
    """Transforma o MP4 fragmentado do gravador (só vídeo H.264) em quadros Annex-B com horário."""

    def __init__(self, init):
        self.ok = False
        self.escala = 90000
        self.tam_nal = 4
        self.sps_pps = b""
        self.padrao = {"dur": 0, "tam": 0, "flags": 0}
        moov = next(((a, b) for t, a, b in _caixas(init) if t == b"moov"), None)
        if not moov:
            return
        trak = _filho(init, *moov, b"trak")
        mdia = trak and _filho(init, *trak, b"mdia")
        mdhd = mdia and _filho(init, *mdia, b"mdhd")
        if mdhd:
            a = mdhd[0]
            self.escala = struct.unpack_from(">I", init, a + (20 if init[a] == 1 else 12))[0] or 90000
        stsd = mdia and _filho(init, *mdia, b"minf", b"stbl", b"stsd")
        if stsd:
            # stsd: versão/flags(4) + quantidade(4) e depois a entrada avc1 (78 bytes fixos + caixas)
            for tipo, a, b in _caixas(init, stsd[0] + 8, stsd[1]):
                if tipo in (b"avc1", b"avc3"):
                    c = _filho(init, a + 78, b, b"avcC")
                    if c:
                        self._avcc(init[c[0]:c[1]])
        trex = _filho(init, *moov, b"mvex", b"trex")
        if trex:
            _, _, _, dur, tam, flags = struct.unpack_from(">IIIIII", init, trex[0])
            self.padrao = {"dur": dur, "tam": tam, "flags": flags}

    def _avcc(self, c):
        self.tam_nal = (c[4] & 3) + 1
        i, nals = 6, []
        for _ in range(c[5] & 31):
            n = struct.unpack_from(">H", c, i)[0]
            nals.append(c[i + 2:i + 2 + n])
            i += 2 + n
        for _ in range(c[i]):
            n = struct.unpack_from(">H", c, i + 1)[0]
            nals.append(c[i + 3:i + 3 + n])
            i += 2 + n
        self.sps_pps = b"".join(INICIO + n for n in nals)
        self.ok = bool(nals)

    def _annexb(self, amostra):
        out, i, tipos = [], 0, set()
        while i + self.tam_nal <= len(amostra):
            n = int.from_bytes(amostra[i:i + self.tam_nal], "big")
            nal = amostra[i + self.tam_nal:i + self.tam_nal + n]
            i += self.tam_nal + n
            if nal:
                tipos.add(nal[0] & 0x1F)
                out.append(INICIO + nal)
        dados = b"".join(out)
        # quadro-chave sem SPS/PPS na frente: o navegador não consegue começar sem eles
        if 5 in tipos and 7 not in tipos:
            dados = self.sps_pps + dados
        return dados, 5 in tipos

    def quadros(self, frag):
        """Um pedaço (moof+mdat) → [(pts em 1/escala, chave?, bytes Annex-B)]."""
        out = []
        for tipo, a, b in _caixas(frag):
            if tipo != b"moof":
                continue
            moof_ini = a - 8
            for t2, ta, tb in _caixas(frag, a, b):
                if t2 != b"traf":
                    continue
                dur_p, tam_p, flags_p = self.padrao["dur"], self.padrao["tam"], self.padrao["flags"]
                base = moof_ini
                tfhd = _filho(frag, ta, tb, b"tfhd")
                if tfhd:
                    fl = int.from_bytes(frag[tfhd[0] + 1:tfhd[0] + 4], "big")
                    p = tfhd[0] + 8
                    if fl & 0x01:
                        base = struct.unpack_from(">Q", frag, p)[0]
                        p += 8
                    if fl & 0x02:
                        p += 4
                    if fl & 0x08:
                        dur_p = struct.unpack_from(">I", frag, p)[0]
                        p += 4
                    if fl & 0x10:
                        tam_p = struct.unpack_from(">I", frag, p)[0]
                        p += 4
                    if fl & 0x20:
                        flags_p = struct.unpack_from(">I", frag, p)[0]
                dts = 0
                tfdt = _filho(frag, ta, tb, b"tfdt")
                if tfdt:
                    dts = (struct.unpack_from(">Q", frag, tfdt[0] + 4)[0] if frag[tfdt[0]] == 1
                           else struct.unpack_from(">I", frag, tfdt[0] + 4)[0])
                for t3, ra, rb in _caixas(frag, ta, tb):
                    if t3 != b"trun":
                        continue
                    versao = frag[ra]
                    fl = int.from_bytes(frag[ra + 1:ra + 4], "big")
                    qtd = struct.unpack_from(">I", frag, ra + 4)[0]
                    p = ra + 8
                    pos = base
                    if fl & 0x01:
                        pos = base + struct.unpack_from(">i", frag, p)[0]
                        p += 4
                    primeira = None
                    if fl & 0x04:
                        primeira = struct.unpack_from(">I", frag, p)[0]
                        p += 4
                    for k in range(qtd):
                        dur, tam, flags, cto = dur_p, tam_p, flags_p, 0
                        if fl & 0x100:
                            dur = struct.unpack_from(">I", frag, p)[0]
                            p += 4
                        if fl & 0x200:
                            tam = struct.unpack_from(">I", frag, p)[0]
                            p += 4
                        if fl & 0x400:
                            flags = struct.unpack_from(">I", frag, p)[0]
                            p += 4
                        elif k == 0 and primeira is not None:
                            flags = primeira
                        if fl & 0x800:
                            cto = struct.unpack_from(">i" if versao else ">I", frag, p)[0]
                            p += 4
                        if pos + tam > len(frag):
                            return out
                        dados, idr = self._annexb(frag[pos:pos + tam])
                        chave = idr or not (flags & 0x10000)
                        if dados:
                            out.append((dts + cto, chave, dados))
                        pos += tam
                        dts += dur
        return out


def hd_disponivel(w):
    """O gravador está soltando o vídeo original em H.264 (câmera em Alta no PC)?"""
    return bool(w and w.hd_init and str(w.hd_codec or "").startswith("avc1"))


# ---------------------------------------------------------------- trilhas do WebRTC
_CLASSES = {}


def _classes():
    """Cria as trilhas só quando precisa (o aiortc é instalado só no acesso de fora)."""
    if _CLASSES:
        return _CLASSES
    import av
    from aiortc.mediastreams import MediaStreamTrack, MediaStreamError

    class VideoHD(MediaStreamTrack):
        kind = "video"

        def __init__(self, w):
            super().__init__()
            self.w = w
            self.q = None
            self.init = None
            self.leitor = None
            self.fila = []
            self.ultimo = None      # último horário dado (90 kHz): segue contínuo se o gravador reiniciar
            self.desvio = None
            self.atrasados = 0
            self.viu_chave = False

        def _assinar(self):
            if self.q is not None:
                self.w.hd_unsubscribe(self.q)
            self.init = self.w.hd_init
            self.leitor = LeitorFMP4(self.init) if self.init else None
            self.q = self.w.hd_subscribe()
            # a fila já vem com os pedaços desde o último quadro-chave (pra começar com imagem)
            self.atrasados = self.q.qsize()
            self.desvio = None
            self.viu_chave = False   # sem quadro-chave o navegador mostra borrão: espera o primeiro

        async def recv(self):
            loop = asyncio.get_event_loop()
            while not self.fila:
                if self.readyState != "live" or self.w.stop_ev.is_set():
                    raise MediaStreamError
                if self.q is None or self.w.hd_init is not self.init:
                    if not self.w.hd_init:
                        await asyncio.sleep(0.5)
                        continue
                    self._assinar()
                try:
                    frag = await loop.run_in_executor(None, self.q.get, True, 2)
                except queue.Empty:
                    continue
                if self.w.hd_init is not self.init:
                    # gravador reiniciou e o pedaço já é do vídeo novo: assina de novo (a fila nova
                    # já vem com ele se for o começo do GOP)
                    continue
                if not self.leitor or not self.leitor.ok:
                    continue
                atrasado = self.atrasados > 0
                self.atrasados -= 1
                for pts, chave, dados in self.leitor.quadros(frag):
                    if not self.viu_chave and not chave:
                        continue
                    self.viu_chave = True
                    if atrasado:
                        # o que já tinha passado sai colado (1 tique): o navegador mostra e já fica no ao vivo
                        p = 0 if self.ultimo is None else self.ultimo + 1
                        self.desvio = None
                    else:
                        p90 = pts * 90000 // self.leitor.escala
                        if self.desvio is None:   # emenda no último quadro (início ou gravador reiniciou)
                            self.desvio = 0 if self.ultimo is None else self.ultimo + 3000 - p90
                        p = p90 + self.desvio
                    if self.ultimo is not None and p <= self.ultimo:
                        p = self.ultimo + 1   # horário nunca volta (o navegador descartaria o quadro)
                    self.ultimo = p
                    self.fila.append((p, dados))
            p90, dados = self.fila.pop(0)
            pkt = av.Packet(dados)
            pkt.pts = p90
            pkt.time_base = TB90
            return pkt

        def stop(self):
            super().stop()
            if self.q is not None:
                self.w.hd_unsubscribe(self.q)
                self.q = None

    class SomDoGravador(MediaStreamTrack):
        """O MP3 que o gravador já manda pra janela, em quadros de áudio pro WebRTC."""
        kind = "audio"

        def __init__(self, w):
            super().__init__()
            self.w = w
            self.q = w.audio_subscribe()
            self.dec = av.CodecContext.create("mp3", "r")
            self.res = av.AudioResampler(format="s16", layout="stereo", rate=48000)
            self.fila = []
            self.amostras = 0

        async def recv(self):
            loop = asyncio.get_event_loop()
            while not self.fila:
                if self.readyState != "live" or self.w.stop_ev.is_set():
                    raise MediaStreamError
                try:
                    dados = await loop.run_in_executor(None, self.q.get, True, 2)
                except queue.Empty:
                    continue
                if not dados:
                    continue
                try:
                    for pkt in self.dec.parse(dados):
                        for fr in self.dec.decode(pkt):
                            fr.pts = None
                            for f2 in self.res.resample(fr):
                                f2.pts = self.amostras
                                f2.time_base = fractions.Fraction(1, 48000)
                                self.amostras += f2.samples
                                self.fila.append(f2)
                except Exception:
                    continue   # pedaço quebrado de MP3: pula
            return self.fila.pop(0)

        def stop(self):
            super().stop()
            self.w.audio_unsubscribe(self.q)

    _CLASSES.update(VideoHD=VideoHD, SomDoGravador=SomDoGravador)
    return _CLASSES


def trilhas_hd(w):
    """(vídeo, som) direto do gravador. Som é None se a câmera não tem som."""
    c = _classes()
    som = None if getattr(w, "no_audio", False) else c["SomDoGravador"](w)
    return c["VideoHD"](w), som


def preferir_h264(pc):
    """O HD vai do jeito que a câmera mandou (H.264): o navegador tem que aceitar H.264."""
    from aiortc import RTCRtpSender
    caps = [c for c in RTCRtpSender.getCapabilities("video").codecs if c.mimeType.lower() == "video/h264"]
    for t in pc.getTransceivers():
        if t.kind == "video" and caps:
            t.setCodecPreferences(caps)


# ---------------------------------------------------------------- canal de dados (só leitura)
def _resumo_alerta(a):
    return {"id": a["id"], "cam": a["camera_id"], "camera": a["camera"], "tipo": a["tipo"],
            "inicio": a["inicio"], "duracao": a.get("duracao"), "mb": a.get("mb"),
            "objetos": sorted((a.get("objetos") or {}).keys())[:6],
            "rostos": [str(r.get("nome") if isinstance(r, dict) else r) for r in (a.get("rostos") or [])][:6],
            "pets": [str(p.get("nome") if isinstance(p, dict) else p) for p in (a.get("pets") or [])][:6]}


def atender_canal(ch, mgr):
    """Pedidos do site: {"n": número, "q": o que quer, ...}. Responde JSON ou arquivo em pedaços:
    cabeçalho {"n", "bin": tamanho, "tipo"} e depois mensagens binárias = n (4 bytes) + pedaço."""
    cancelados = set()

    def manda(obj):
        if ch.readyState == "open":
            ch.send(json.dumps(obj))

    async def manda_arquivo(n, dados=None, caminho=None, tipo="application/octet-stream"):
        tam = len(dados) if dados is not None else caminho.stat().st_size
        manda({"n": n, "ok": True, "bin": tam, "tipo": tipo})
        cab = struct.pack(">I", n)
        f = open(caminho, "rb") if caminho else None
        try:
            pos = 0
            while pos < tam:
                if ch.readyState != "open" or n in cancelados:
                    return
                while ch.bufferedAmount > FILA_MAX:   # navegador ainda não recebeu: espera
                    if ch.readyState != "open":
                        return
                    await asyncio.sleep(0.02)
                pedaco = dados[pos:pos + PEDACO] if f is None else f.read(PEDACO)
                if not pedaco:
                    break
                ch.send(cab + pedaco)
                pos += len(pedaco)
        finally:
            if f:
                f.close()

    async def trata(msg):
        loop = asyncio.get_event_loop()
        try:
            p = json.loads(msg)
            n = int(p.get("n", 0))
            q = str(p.get("q", ""))
        except Exception:
            return
        try:
            if q == "cancelar":
                cancelados.add(int(p.get("alvo", 0)))
                return
            if q == "foto":
                w = mgr.worker(str(p.get("cam", "")))
                larg = max(160, min(960, int(p.get("larg") or 480)))
                jpg = await loop.run_in_executor(None, w.jpeg_previa, larg, 60) if w else None
                if not jpg:
                    manda({"n": n, "erro": "sem imagem"})
                else:
                    await manda_arquivo(n, dados=jpg, tipo="image/jpeg")
            elif q == "alertas":
                cam = str(p.get("cam") or "") or None
                desde = float(p["desde"]) if p.get("desde") else None
                ate = float(p["ate"]) if p.get("ate") else None
                lim = max(1, min(500, int(p.get("limite") or 200)))
                lista = await loop.run_in_executor(None, mgr.list_alerts, cam, desde, ate, None)
                manda({"n": n, "ok": True, "r": [_resumo_alerta(a) for a in lista[:lim]], "total": len(lista)})
            elif q in ("miniatura", "clipe"):
                caminho = mgr.clip_path(str(p.get("alerta", "")), ".jpg" if q == "miniatura" else ".mp4")
                if not caminho:
                    manda({"n": n, "erro": "não achei"})
                else:
                    await manda_arquivo(n, caminho=caminho, tipo="image/jpeg" if q == "miniatura" else "video/mp4")
            else:
                manda({"n": n, "erro": "pedido desconhecido"})
        except Exception as e:
            manda({"n": n, "erro": e.__class__.__name__})

    @ch.on("message")
    def _msg(msg):
        if isinstance(msg, str):
            asyncio.ensure_future(trata(msg))
