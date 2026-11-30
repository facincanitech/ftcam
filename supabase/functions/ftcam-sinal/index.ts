// FTCam Remoto — sinalização WebRTC mediada (offer/answer/ICE) entre o PC e o app.
// O vídeo NUNCA passa por aqui; isto só carrega os "apertos de mão".
// Segurança: o PC define um `segredo` (vai no QR). App e PC provam esse segredo.
// RLS fica 100% fechado: só esta função (service role) mexe nas tabelas.
import { createClient } from "npm:@supabase/supabase-js@2";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ONLINE_MS = 90_000;     // PC visto nos últimos 90s = online
const VELHO_MIN = 10;         // apaga recados com mais de 10 min

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false },
});
const json = (b: unknown, s = 200) =>
  new Response(JSON.stringify(b), { status: s, headers: { ...CORS, "Content-Type": "application/json" } });

async function aparelho(id: string) {
  const { data } = await db.from("ftcam_aparelhos").select("id, segredo, visto_em").eq("id", id).maybeSingle();
  return data as { id: string; segredo: string | null; visto_em: string } | null;
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ erro: "use POST" }, 405);
  let b: Record<string, unknown>;
  try { b = await req.json(); } catch { return json({ erro: "json inválido" }, 400); }

  const id = String(b.id || "");
  if (!UUID.test(id)) return json({ erro: "id inválido" }, 400);
  const acao = String(b.acao || "");
  const segredo = b.segredo == null ? "" : String(b.segredo);

  // PC se anuncia e fixa o segredo. Não deixa trocar o segredo de um aparelho já pareado.
  if (acao === "pc_online") {
    const ap = await aparelho(id);
    if (ap?.segredo && ap.segredo !== segredo) return json({ erro: "segredo não confere" }, 401);
    const { error } = await db.from("ftcam_aparelhos").upsert(
      { id, segredo: segredo || ap?.segredo || null, visto_em: new Date().toISOString(),
        versao: String(b.versao || "").slice(0, 20) },
      { onConflict: "id" },
    );
    return error ? json({ erro: "falhou" }, 500) : json({ ok: true });
  }

  // App pergunta se o FTCam de casa está ligado (antes de tentar conectar).
  if (acao === "online") {
    const ap = await aparelho(id);
    if (!ap || !ap.segredo) return json({ online: false, motivo: "não pareado" });
    if (ap.segredo !== segredo) return json({ erro: "segredo não confere" }, 401);
    const online = ap.visto_em && (Date.now() - new Date(ap.visto_em).getTime()) < ONLINE_MS;
    return json({ online: !!online, visto: ap.visto_em });
  }

  // daqui pra baixo exige segredo conferido
  const ap = await aparelho(id);
  if (!ap || !ap.segredo) return json({ erro: "não pareado" }, 401);
  if (ap.segredo !== segredo) return json({ erro: "segredo não confere" }, 401);

  const sessao = String(b.sessao || "").slice(0, 60);
  const lado = b.lado === "pc" ? "pc" : "app";

  if (acao === "enviar") {
    const tipo = String(b.tipo || "");
    if (!["oferta", "resposta", "ice", "tchau"].includes(tipo) || !sessao) return json({ erro: "dados" }, 400);
    await db.from("ftcam_sinais").insert({ aparelho: id, sessao, lado, tipo, payload: b.payload ?? null });
    // faxina dos recados velhos
    db.from("ftcam_sinais").delete().lt("criado_em",
      new Date(Date.now() - VELHO_MIN * 60_000).toISOString()).then(() => {});
    return json({ ok: true });
  }

  // busca os recados do OUTRO lado desde um instante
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
