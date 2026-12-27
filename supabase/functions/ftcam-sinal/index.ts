// FTCam Remoto — sinalização WebRTC + conta (Google) + convidados + passe da rede de casa.
// O vídeo NUNCA passa por aqui; isto só carrega os "apertos de mão" e o pareamento.
// Quem pode o quê:
//   PC  (lado "pc")  → prova com o segredo do aparelho (fica só no PC, nunca vai pro app).
//   App (lado "app") → prova com o login Google: dono do aparelho ou email convidado.
// RLS 100% fechado: só esta função (service role) mexe nas tabelas.
import { createClient } from "npm:@supabase/supabase-js@2";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// cota do Supabase (grátis): cada chamada conta. O PC agora avisa que está vivo junto com a espera
// longa (uma vez por minuto, mais ou menos), então "online" tolera um pouco mais de silêncio.
const ONLINE_MS = 150_000;
const VELHO_MIN = 10;
const PASSE_S = 1800; // o passe pra abrir o PC na rede de casa vale 30 min (o app guarda e reaproveita)
const ESPERA_MAX_S = 55; // espera longa no "buscar" (o Supabase corta em 150 s)

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false },
});
const json = (b: unknown, s = 200) =>
  new Response(JSON.stringify(b), { status: s, headers: { ...CORS, "Content-Type": "application/json" } });

type Ap = { id: string; segredo: string | null; visto_em: string; dono: string | null; nome: string | null };
async function aparelho(id: string) {
  const { data } = await db.from("ftcam_aparelhos")
    .select("id, segredo, visto_em, dono, nome").eq("id", id).maybeSingle();
  return data as Ap | null;
}
async function contaDoToken(token?: string): Promise<{ uid: string | null; email: string | null }> {
  if (!token) return { uid: null, email: null };
  try {
    const { data, error } = await db.auth.getUser(token);
    if (error) return { uid: null, email: null };
    return { uid: data.user?.id ?? null, email: (data.user?.email ?? "").toLowerCase() || null };
  } catch { return { uid: null, email: null }; }
}
async function ehConvidado(id: string, email: string | null): Promise<boolean> {
  if (!email) return false;
  const { data } = await db.from("ftcam_convidados")
    .select("email").eq("aparelho", id).eq("email", email).maybeSingle();
  return !!data;
}
const online = (visto?: string) => !!visto && (Date.now() - new Date(visto).getTime()) < ONLINE_MS;

// lista de câmeras que o PC publica: só texto curto, nunca imagem
function limpaCameras(v: unknown) {
  if (!Array.isArray(v)) return undefined;
  return v.slice(0, 32).map((c) => {
    const o = (c ?? {}) as Record<string, unknown>;
    return {
      id: String(o.id ?? "").slice(0, 40),
      nome: String(o.nome ?? "").slice(0, 60),
      modelo: String(o.modelo ?? "").slice(0, 40),
      online: !!o.online,
    };
  }).filter((c) => c.id);
}

// passe = HMAC com o segredo do aparelho: o PC confere sozinho, sem perguntar pra cá
async function assina(chave: string, msg: string) {
  const enc = new TextEncoder();
  const k = await crypto.subtle.importKey("raw", enc.encode(chave), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const s = new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(msg)));
  return Array.from(s, (x) => x.toString(16).padStart(2, "0")).join("").slice(0, 32);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ erro: "use POST" }, 405);
  let b: Record<string, unknown>;
  try { b = await req.json(); } catch { return json({ erro: "json inválido" }, 400); }

  const acao = String(b.acao || "");
  const token = b.token ? String(b.token) : undefined;
  const segredo = b.segredo == null ? "" : String(b.segredo);

  // ---- conta: listar os PCs do usuário (próprios + onde é convidado), com as câmeras ----
  if (acao === "meus") {
    const { uid, email } = await contaDoToken(token);
    if (!uid) return json({ erro: "faça login" }, 401);
    const campos = "id, nome, versao, visto_em, lan, cameras";
    const { data: proprios } = await db.from("ftcam_aparelhos")
      .select(campos).eq("dono", uid).order("visto_em", { ascending: false });
    let convs: Record<string, unknown>[] = [];
    if (email) {
      const { data: ids } = await db.from("ftcam_convidados").select("aparelho").eq("email", email);
      const lista = (ids || []).map((x) => x.aparelho);
      if (lista.length) {
        const { data } = await db.from("ftcam_aparelhos").select(campos).in("id", lista);
        convs = (data || []).map((a) => ({ ...a, convidado: true }));
      }
    }
    const todos = [...(proprios || []), ...convs];
    return json({ aparelhos: todos.map((a) => ({ ...a, online: online(a.visto_em as string) })) });
  }

  const id = String(b.id || "");
  if (!UUID.test(id)) return json({ erro: "id inválido" }, 400);

  // PC se anuncia e fixa o segredo (não deixa trocar o de um aparelho já pareado).
  if (acao === "pc_online") {
    const ap = await aparelho(id);
    if (ap?.segredo && ap.segredo !== segredo) return json({ erro: "segredo não confere" }, 401);
    const upd: Record<string, unknown> = { id, segredo: segredo || ap?.segredo || null,
      visto_em: new Date().toISOString(), versao: String(b.versao || "").slice(0, 20) };
    if (b.lan) upd.lan = String(b.lan).slice(0, 40);
    const cams = limpaCameras(b.cameras);
    if (cams) upd.cameras = cams;
    const { error } = await db.from("ftcam_aparelhos").upsert(upd, { onConflict: "id" });
    return error ? json({ erro: "falhou" }, 500) : json({ ok: true });
  }

  // PC logado na conta: amarra o aparelho à conta (id+segredo vêm do próprio PC) — uma vez só
  if (acao === "reivindicar") {
    const uid = (await contaDoToken(token)).uid;
    if (!uid) return json({ erro: "faça login" }, 401);
    const ap = await aparelho(id);
    if (!ap || !ap.segredo || ap.segredo !== segredo) return json({ erro: "QR inválido" }, 401);
    if (ap.dono && ap.dono !== uid) return json({ erro: "já é de outra conta" }, 403);
    const nome = b.nome ? String(b.nome).slice(0, 40) : (ap.nome || "FTCam");
    await db.from("ftcam_aparelhos").update({ dono: uid, nome }).eq("id", id);
    return json({ ok: true, nome });
  }

  // conta: gerenciar convidados (só o dono) — adicionar / listar / remover
  if (acao === "convidar" || acao === "convidados" || acao === "remover_convidado") {
    const uid = (await contaDoToken(token)).uid;
    const ap = await aparelho(id);
    if (!uid || !ap?.dono || ap.dono !== uid) return json({ erro: "só o dono" }, 403);
    if (acao === "convidados") {
      const { data } = await db.from("ftcam_convidados")
        .select("email, criado_em").eq("aparelho", id).order("criado_em", { ascending: true });
      return json({ convidados: data || [] });
    }
    const email = String(b.email || "").trim().toLowerCase();
    if (!email || !email.includes("@")) return json({ erro: "email inválido" }, 400);
    if (acao === "convidar") {
      await db.from("ftcam_convidados").upsert({ aparelho: id, email }, { onConflict: "aparelho,email" });
      return json({ ok: true });
    }
    await db.from("ftcam_convidados").delete().eq("aparelho", id).eq("email", email);
    return json({ ok: true });
  }

  // (PC até a 1.1.x) pergunta se este token pode ver a câmera. O 1.2 usa o passe abaixo.
  if (acao === "pode_ver") {
    const { uid, email } = await contaDoToken(token);
    const ap = await aparelho(id);
    if (!ap) return json({ ok: false });
    const donoOk = !!uid && !!ap.dono && ap.dono === uid;
    const convOk = await ehConvidado(id, email);
    return json({ ok: donoOk || convOk, dono: donoOk, email });
  }

  // daqui pra baixo: o PC prova com o segredo; o app, com o login (dono ou convidado)
  const ap = await aparelho(id);
  if (!ap) return json({ erro: "não pareado" }, 401);
  const lado = b.lado === "pc" ? "pc" : "app";
  const segOk = !!ap.segredo && ap.segredo === segredo;
  let appOk = false;
  let quem: string | null = null;
  if (!(segOk && lado === "pc")) {
    const { uid, email } = await contaDoToken(token);
    appOk = (!!uid && !!ap.dono && ap.dono === uid) || await ehConvidado(id, email);
    quem = email || uid;
  }

  if (acao === "online") {
    if (!segOk && !appOk) return json({ erro: "sem acesso" }, 401);
    return json({ online: online(ap.visto_em), visto: ap.visto_em, nome: ap.nome });
  }

  // app em casa: passe curto que só abre ESTE PC (o login Google nunca vai pro PC)
  if (acao === "passe") {
    if (!appOk || !quem || !ap.segredo) return json({ erro: "sem acesso" }, 401);
    const exp = Math.floor(Date.now() / 1000) + PASSE_S;
    const q = quem.replace(/\|/g, "");
    return json({ passe: `${q}|${exp}|${await assina(ap.segredo, `${id}|${q}|${exp}`)}`, dura: PASSE_S });
  }

  // sinalização: cada lado só fala como ele mesmo (o app não se passa pelo PC)
  if (lado === "pc" ? !segOk : !appOk) return json({ erro: "sem acesso" }, 401);

  const sessao = String(b.sessao || "").slice(0, 60);

  if (acao === "enviar") {
    const tipo = String(b.tipo || "");
    if (!["oferta", "resposta", "ice", "tchau"].includes(tipo) || !sessao) return json({ erro: "dados" }, 400);
    await db.from("ftcam_sinais").insert({ aparelho: id, sessao, lado, tipo, payload: b.payload ?? null });
    db.from("ftcam_sinais").delete().lt("criado_em",
      new Date(Date.now() - VELHO_MIN * 60_000).toISOString()).then(() => {});
    return json({ ok: true });
  }

  if (acao === "buscar") {
    if (!sessao) return json({ erro: "sessao" }, 400);
    const outro = lado === "pc" ? "app" : "pc";
    const desde = typeof b.desde === "string" && b.desde ? b.desde : "1970-01-01T00:00:00Z";
    // espera longa: segura a pergunta aqui (olhando a tabela) até chegar sinal ou dar o tempo.
    // Uma chamada a cada ~50 s em vez de uma por segundo. Quem não manda "esperar" (app/PC
    // antigos) recebe na hora, como antes.
    const esperar = Math.max(0, Math.min(ESPERA_MAX_S, Number(b.esperar) || 0)) * 1000;
    const fim = Date.now() + esperar;
    // o PC esperando pedidos = PC ligado: marca aqui e dispensa o "pc_online" a cada volta
    if (lado === "pc") {
      db.from("ftcam_aparelhos").update({ visto_em: new Date().toISOString() }).eq("id", id).then(() => {});
    }
    const passo = sessao === "_novas" ? 1500 : 1000;
    while (true) {
      const { data } = await db.from("ftcam_sinais")
        .select("tipo, payload, criado_em")
        .eq("aparelho", id).eq("sessao", sessao).eq("lado", outro)
        .gt("criado_em", desde).order("criado_em", { ascending: true }).limit(50);
      const falta = fim - Date.now();
      if ((data && data.length) || falta <= 50 || req.signal.aborted) {
        return json({ sinais: data || [], agora: new Date().toISOString() });
      }
      await new Promise((ok) => setTimeout(ok, Math.min(passo, falta)));
    }
  }

  return json({ erro: "ação desconhecida" }, 400);
});
