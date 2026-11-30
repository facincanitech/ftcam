// FTCam Remoto — sinalização WebRTC + conta (Google).
// O vídeo NUNCA passa por aqui; isto só carrega os "apertos de mão" e o pareamento.
// Autorização: segredo do QR (pareamento rápido) OU dono logado (conta Google).
// RLS 100% fechado: só esta função (service role) mexe nas tabelas.
import { createClient } from "npm:@supabase/supabase-js@2";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ONLINE_MS = 90_000;
const VELHO_MIN = 10;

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
async function uidDoToken(token?: string): Promise<string | null> {
  if (!token) return null;
  try { const { data, error } = await db.auth.getUser(token); return error ? null : (data.user?.id ?? null); }
  catch { return null; }
}
const online = (visto?: string) => !!visto && (Date.now() - new Date(visto).getTime()) < ONLINE_MS;

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ erro: "use POST" }, 405);
  let b: Record<string, unknown>;
  try { b = await req.json(); } catch { return json({ erro: "json inválido" }, 400); }

  const acao = String(b.acao || "");
  const token = b.token ? String(b.token) : undefined;
  const segredo = b.segredo == null ? "" : String(b.segredo);

  // ---- conta: listar as câmeras do usuário logado ----
  if (acao === "meus") {
    const uid = await uidDoToken(token);
    if (!uid) return json({ erro: "faça login" }, 401);
    const { data } = await db.from("ftcam_aparelhos")
      .select("id, nome, versao, visto_em, lan").eq("dono", uid).order("visto_em", { ascending: false });
    return json({ aparelhos: (data || []).map((a) => ({ ...a, online: online(a.visto_em) })) });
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
    const { error } = await db.from("ftcam_aparelhos").upsert(upd, { onConflict: "id" });
    return error ? json({ erro: "falhou" }, 500) : json({ ok: true });
  }

  // conta: reivindicar o aparelho (via QR = id+segredo) pra ficar na conta — uma vez só
  if (acao === "reivindicar") {
    const uid = await uidDoToken(token);
    if (!uid) return json({ erro: "faça login" }, 401);
    const ap = await aparelho(id);
    if (!ap || !ap.segredo || ap.segredo !== segredo) return json({ erro: "QR inválido" }, 401);
    if (ap.dono && ap.dono !== uid) return json({ erro: "já é de outra conta" }, 403);
    const nome = b.nome ? String(b.nome).slice(0, 40) : (ap.nome || "FTCam");
    await db.from("ftcam_aparelhos").update({ dono: uid, nome }).eq("id", id);
    return json({ ok: true, nome });
  }

  // daqui pra baixo: autorizado por segredo (QR) OU por dono (conta)
  const ap = await aparelho(id);
  if (!ap) return json({ erro: "não pareado" }, 401);
  const uid = await uidDoToken(token);
  const donoOk = !!uid && !!ap.dono && ap.dono === uid;
  const segOk = !!ap.segredo && ap.segredo === segredo;
  if (!donoOk && !segOk) return json({ erro: "sem acesso" }, 401);

  if (acao === "online") return json({ online: online(ap.visto_em), visto: ap.visto_em, nome: ap.nome });

  const sessao = String(b.sessao || "").slice(0, 60);
  const lado = b.lado === "pc" ? "pc" : "app";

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
    const { data } = await db.from("ftcam_sinais")
      .select("tipo, payload, criado_em")
      .eq("aparelho", id).eq("sessao", sessao).eq("lado", outro)
      .gt("criado_em", desde).order("criado_em", { ascending: true }).limit(50);
    return json({ sinais: data || [], agora: new Date().toISOString() });
  }

  return json({ erro: "ação desconhecida" }, 400);
});
