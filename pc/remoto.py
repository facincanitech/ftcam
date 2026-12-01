"""FTCam Remoto — manda o ao vivo da câmera pro app de qualquer lugar, por WebRTC.

Ideia (tipo Tapo, só que grátis): o vídeo vai DIRETO do note pro celular (P2P).
O Supabase só faz o "aperto de mão" (sinalização) e guarda o pareamento.
A Cloudflare (STUN/TURN) só ajuda a furar o NAT; se não configurar TURN, usa STUN.

É uma peça OPCIONAL: só liga quando o usuário escolhe "Acesso de fora".
O aiortc é pesado, então é instalado SÓ quando liga (não entra no requirements,
pra não mexer em quem não usa nem atrapalhar a atualização do DVR).
"""
import asyncio
import json
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

from core import DATA_DIR, LOG, VERSAO

SUPABASE_URL = "https://xiomzdbvlubzygqevupc.supabase.co"
PUBLICA = "sb_publishable_wfTKS6Y6yTbyeRlLfaFKUg_HSJpURrG"  # chave pública (pode ficar no código)
FUNCS = SUPABASE_URL + "/functions/v1/"
ESTADO_PATH = DATA_DIR / "remoto.json"
MAX_SESSOES = 2            # quantos aparelhos assistindo ao mesmo tempo (protege o PC velho)

STATE = {"ligado": False, "instalando": False, "pronto": False, "erro": "", "assistindo": 0, "conta": None}
_THREAD = None
_LOOP = None
_PARAR = None


# ---------- pareamento (id + segredo que vão no QR) ----------
def _lan_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def identidade():
    try:
        d = json.loads(ESTADO_PATH.read_text(encoding="utf-8"))
        if d.get("id") and d.get("segredo"):
            return d
    except Exception:
        pass
    d = {"id": str(uuid.uuid4()), "segredo": secrets.token_hex(8)}
    ESTADO_PATH.write_text(json.dumps(d), encoding="utf-8")
    return d


def qr_texto():
    d = identidade()
    return f"ftcam:{d['id']}:{d['segredo']}"


CONTA_PATH = DATA_DIR / "conta.json"


def conta():
    try:
        return json.loads(CONTA_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def qr_site_png():
    try:
        import base64
        import io
        import qrcode
        img = qrcode.make("https://facincanitech.github.io/ftcam")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


def sair_conta():
    try:
        CONTA_PATH.unlink(missing_ok=True)
    except Exception:
        pass
    STATE["conta"] = None


# ---------- segurança: quem pode ver (dono ou convidado) ----------
def pode_ver(token):
    """Pergunta ao Supabase se este token (dono ou convidado) pode ver ESTA câmera.
    Retorna (ok: bool, email: str|None)."""
    if not token:
        return False, None
    try:
        r = _post("ftcam-sinal", {"acao": "pode_ver", "id": identidade()["id"], "token": token})
        return bool(r.get("ok")), r.get("email")
    except Exception:
        return False, None


def convidados_listar():
    c = conta()
    if not c.get("token"):
        return []
    try:
        r = _post("ftcam-sinal", {"acao": "convidados", "id": identidade()["id"], "token": c["token"]})
        return r.get("convidados", [])
    except Exception:
        return []


def convidar(email):
    c = conta()
    if not c.get("token"):
        return {"ok": False, "erro": "entre com a conta primeiro"}
    try:
        return _post("ftcam-sinal", {"acao": "convidar", "id": identidade()["id"], "token": c["token"], "email": email})
    except Exception as e:
        return {"ok": False, "erro": e.__class__.__name__}


def remover_convidado(email):
    c = conta()
    if not c.get("token"):
        return {"ok": False, "erro": "sem conta"}
    try:
        return _post("ftcam-sinal", {"acao": "remover_convidado", "id": identidade()["id"], "token": c["token"], "email": email})
    except Exception as e:
        return {"ok": False, "erro": e.__class__.__name__}


def url_login(porta):
    """Link do Google (via Supabase) que volta pro próprio FTCam em http://127.0.0.1:porta/conta."""
    import urllib.parse
    redir = f"http://127.0.0.1:{porta}/conta"
    return SUPABASE_URL + "/auth/v1/authorize?provider=google&redirect_to=" + urllib.parse.quote(redir, safe="")


def vincular_conta(token):
    """Recebe o token do login e amarra ESTE FTCam à conta (dono), dispensando o QR."""
    ident = identidade()
    try:
        _post("ftcam-sinal", {"acao": "pc_online", "id": ident["id"], "segredo": ident["segredo"], "versao": VERSAO})
        r = _post("ftcam-sinal", {"acao": "reivindicar", "id": ident["id"], "segredo": ident["segredo"], "token": token})
    except Exception as e:
        return {"ok": False, "erro": f"{e.__class__.__name__}"}
    if r.get("ok"):
        try:
            CONTA_PATH.write_text(json.dumps({"token": token, "nome": r.get("nome")}), encoding="utf-8")
        except Exception:
            pass
        STATE["conta"] = r.get("nome") or "conta"
    return r


def qr_png():
    try:
        import base64
        import io
        import qrcode
        img = qrcode.make(qr_texto())
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


# ---------- instala aiortc sob demanda ----------
def _tem_aiortc():
    try:
        import aiortc  # noqa: F401
        import av  # noqa: F401
        return True
    except Exception:
        return False


def _instalar_deps():
    STATE["instalando"] = True
    STATE["erro"] = ""
    try:
        LOG.info("acesso de fora: instalando componentes (aiortc)… pode levar 1-2 min na 1ª vez")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "aiortc", "av", "qrcode"],
            check=True, capture_output=True, timeout=600,
        )
        ok = _tem_aiortc()
        if not ok:
            STATE["erro"] = "não consegui instalar o aiortc"
        return ok
    except Exception as e:
        STATE["erro"] = f"instalação falhou ({e.__class__.__name__})"
        LOG.info(f"acesso de fora: {STATE['erro']}")
        return False
    finally:
        STATE["instalando"] = False


# ---------- chamadas às Edge Functions ----------
def _post(func, corpo, timeout=20):
    req = urllib.request.Request(
        FUNCS + func,
        data=json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json", "apikey": PUBLICA,
                 "Authorization": "Bearer " + PUBLICA},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def ice_servers(ident):
    try:
        _post("ftcam-ice", {"acao": "registrar", "id": ident["id"], "versao": VERSAO})
        r = _post("ftcam-ice", {"acao": "ice", "id": ident["id"]})
        return r.get("iceServers") or [{"urls": ["stun:stun.cloudflare.com:3478"]}]
    except Exception:
        return [{"urls": ["stun:stun.cloudflare.com:3478", "stun:stun.l.google.com:19302"]}]


# ---------- uma conexão (um aparelho assistindo) ----------
async def _atende(ident, cfg, sessao, oferta, ice, parar):
    from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
    from aiortc.contrib.media import MediaPlayer, MediaRelay
    import engine

    cam_id = oferta.get("cam")
    cams = cfg.get().get("cameras", [])
    cam = next((c for c in cams if c["id"] == cam_id), (cams[0] if cams else None))
    if not cam:
        return

    conf = RTCConfiguration([
        RTCIceServer(urls=s["urls"], username=s.get("username"), credential=s.get("credential"))
        for s in ice
    ])
    pc = RTCPeerConnection(conf)
    player = None
    STATE["assistindo"] = STATE.get("assistindo", 0) + 1

    async def fecha():
        try:
            await pc.close()
        finally:
            if player:
                try:
                    player.video and player.video.stop()
                    player.audio and player.audio.stop()
                except Exception:
                    pass
            STATE["assistindo"] = max(0, STATE.get("assistindo", 1) - 1)

    # obs: o aiortc não faz "trickle" — os candidatos do PC já vão dentro da resposta (SDP).
    # Só precisamos aplicar os candidatos que o app manda (navegador faz trickle).

    @pc.on("connectionstatechange")
    async def on_st():
        if pc.connectionState in ("failed", "closed", "disconnected"):
            await fecha()

    # abre o stream2 da câmera e manda vídeo+som
    url = engine.rtsp_url(cam, cam.get("stream_leve", "stream2"))
    try:
        player = MediaPlayer(url, format="rtsp", options={"rtsp_transport": "tcp"})
    except Exception as e:
        LOG.info(f"acesso de fora: não abri a câmera ({e.__class__.__name__})")
        await fecha()
        return
    relay = MediaRelay()
    if player.video:
        pc.addTrack(relay.subscribe(player.video))
    if player.audio:
        pc.addTrack(relay.subscribe(player.audio))

    await pc.setRemoteDescription(RTCSessionDescription(sdp=oferta["sdp"]["sdp"], type=oferta["sdp"]["type"]))
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)
    _post("ftcam-sinal", {"acao": "enviar", "id": ident["id"], "segredo": ident["segredo"],
                          "sessao": sessao, "lado": "pc", "tipo": "resposta",
                          "payload": {"type": pc.localDescription.type, "sdp": pc.localDescription.sdp}})

    # aplica os ICE do app e espera acabar
    desde = "1970-01-01T00:00:00Z"
    while not parar.is_set() and pc.connectionState not in ("failed", "closed"):
        try:
            r = await asyncio.get_event_loop().run_in_executor(
                None, lambda: _post("ftcam-sinal", {"acao": "buscar", "id": ident["id"],
                                                     "segredo": ident["segredo"], "sessao": sessao,
                                                     "lado": "pc", "desde": desde}))
            for s in r.get("sinais", []):
                desde = s["criado_em"]
                if s["tipo"] == "ice" and s.get("payload"):
                    from aiortc import RTCIceCandidate
                    from aiortc.sdp import candidate_from_sdp
                    p = s["payload"]
                    try:
                        c = candidate_from_sdp(p["candidate"].split(":", 1)[1])
                        c.sdpMid = p.get("sdpMid")
                        c.sdpMLineIndex = p.get("sdpMLineIndex")
                        await pc.addIceCandidate(c)
                    except Exception:
                        pass
                elif s["tipo"] == "tchau":
                    await fecha()
                    return
        except Exception:
            pass
        await asyncio.sleep(1.2)
    await fecha()


# ---------- laço principal: heartbeat + espera aparelhos ----------
async def _principal(cfg, parar):
    ident = identidade()
    ice = ice_servers(ident)
    ultimo_ice = time.time()
    vistos = set()
    desde = "1970-01-01T00:00:00Z"
    STATE["pronto"] = True
    LOG.info("acesso de fora: ligado e à espera de aparelhos")

    while not parar.is_set():
        try:
            # heartbeat: diz que o FTCam de casa está online
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: _post("ftcam-sinal", {"acao": "pc_online", "id": ident["id"],
                                                    "segredo": ident["segredo"], "versao": VERSAO,
                                                    "lan": f"{_lan_ip()}:{cfg.get()['painel']['porta']}"}))
            # renova o ICE de vez em quando
            if time.time() - ultimo_ice > 3000:
                ice = ice_servers(ident)
                ultimo_ice = time.time()
            # novas ofertas (aparelhos querendo assistir)
            r = await asyncio.get_event_loop().run_in_executor(
                None, lambda: _post("ftcam-sinal", {"acao": "buscar", "id": ident["id"],
                                                    "segredo": ident["segredo"], "sessao": "_novas",
                                                    "lado": "pc", "desde": desde}))
            # nota: as ofertas chegam por sessão própria; o app avisa numa "sala" _novas
            for s in r.get("sinais", []):
                desde = s["criado_em"]
                if s["tipo"] == "oferta" and s.get("payload"):
                    p = s["payload"]
                    ses = p.get("sessao")
                    if ses and ses not in vistos and STATE.get("assistindo", 0) < MAX_SESSOES:
                        vistos.add(ses)
                        asyncio.ensure_future(_atende(ident, cfg, ses, p, ice, parar))
        except Exception:
            pass
        await asyncio.sleep(1.5)


def _rodar(cfg, parar):
    global _LOOP
    _LOOP = asyncio.new_event_loop()
    asyncio.set_event_loop(_LOOP)
    try:
        _LOOP.run_until_complete(_principal(cfg, parar))
    except Exception as e:
        STATE["erro"] = f"parou ({e.__class__.__name__})"
    finally:
        STATE["pronto"] = False


def start(cfg):
    """Liga o acesso de fora (instala deps se faltar e sobe o laço WebRTC)."""
    global _THREAD, _PARAR
    if STATE["ligado"]:
        return STATE
    STATE["ligado"] = True
    if not _tem_aiortc():
        if not _instalar_deps():
            STATE["ligado"] = False
            return STATE
    _PARAR = threading.Event()
    _THREAD = threading.Thread(target=_rodar, args=(cfg, _PARAR), daemon=True)
    _THREAD.start()
    return STATE


def stop():
    global _THREAD
    STATE["ligado"] = False
    STATE["pronto"] = False
    if _PARAR:
        _PARAR.set()
    _THREAD = None
    return STATE
