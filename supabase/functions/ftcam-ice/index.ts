// FTCam Remoto: registra o FTCam do PC e entrega os servidores ICE (STUN e, se configurado, TURN da Cloudflare).
// O vídeo NUNCA passa por aqui: isto só ajuda o PC e o celular a se acharem.
// Secrets opcionais: CF_TURN_KEY_ID e CF_TURN_API_TOKEN (Cloudflare Realtime TURN).
import { createClient } from "npm:@supabase/supabase-js@2";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const STUN = [{ urls: ["stun:stun.cloudflare.com:3478", "stun:stun.l.google.com:19302"] }];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const LIMITE_DIA = 300; // credenciais TURN por aparelho por dia

const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
  auth: { persistSession: false },
});

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { ...CORS, "Content-Type": "application/json" } });
}

async function turn(): Promise<unknown[] | null> {
  const keyId = Deno.env.get("CF_TURN_KEY_ID");
  const token = Deno.env.get("CF_TURN_API_TOKEN");
  if (!keyId || !token) return null;
  const r = await fetch(`https://rtc.live.cloudflare.com/v1/turn/keys/${keyId}/credentials/generate-ice-servers`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ ttl: 6 * 3600 }),
  });
  if (!r.ok) return null;
  const j = await r.json();
  // tira a porta 53 (navegador bloqueia e atrasa a conexão)
  return (j.iceServers || []).map((s: { urls: string | string[] }) => ({
    ...s,
    urls: (Array.isArray(s.urls) ? s.urls : [s.urls]).filter((u) => !/:53(\?|$)/.test(u)),
  }));
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ erro: "use POST" }, 405);
  let b: { acao?: string; id?: string; versao?: string };
  try { b = await req.json(); } catch { return json({ erro: "json inválido" }, 400); }
  const id = String(b.id || "");
  if (!UUID.test(id)) return json({ erro: "id inválido" }, 400);

  if (b.acao === "registrar") {
    const { error } = await db.from("ftcam_aparelhos").upsert(
      { id, visto_em: new Date().toISOString(), versao: String(b.versao || "").slice(0, 20) },
      { onConflict: "id" },
    );
    return error ? json({ erro: "falhou" }, 500) : json({ ok: true });
  }

  if (b.acao === "ice") {
    const { data: ap } = await db.from("ftcam_aparelhos").select("id, turn_em, turn_hoje").eq("id", id).maybeSingle();
    if (!ap) return json({ iceServers: STUN, turn: false, motivo: "aparelho não registrado" });
    const hoje = new Date().toISOString().slice(0, 10);
    const mesmoDia = ap.turn_em && String(ap.turn_em).slice(0, 10) === hoje;
    const usados = mesmoDia ? ap.turn_hoje : 0;
    if (usados >= LIMITE_DIA) return json({ iceServers: STUN, turn: false, motivo: "limite diário" });
    const t = await turn();
    if (!t) return json({ iceServers: STUN, turn: false });
    await db.from("ftcam_aparelhos").update({ turn_em: new Date().toISOString(), turn_hoje: usados + 1 }).eq("id", id);
    return json({ iceServers: t, turn: true });
  }

  return json({ erro: "ação desconhecida" }, 400);
});
