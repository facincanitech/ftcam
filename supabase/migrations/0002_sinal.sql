-- FTCam Remoto: pareamento (segredo) + sinalização WebRTC mediada.
-- Tudo passa pela Edge Function (service role). RLS fica 100% fechado pro público.

-- 1) segredo de pareamento por aparelho (vem no QR; o app precisa dele pra sinalizar)
alter table public.ftcam_aparelhos
  add column if not exists segredo text;

-- 2) caixa de recados da sinalização (offer/answer/ICE) entre PC e app
create table if not exists public.ftcam_sinais (
  id         uuid primary key default gen_random_uuid(),
  aparelho   uuid not null,
  sessao     text not null,                 -- uma conexão (o app sorteia por acesso)
  lado       text not null check (lado in ('pc','app')),
  tipo       text not null check (tipo in ('oferta','resposta','ice','tchau')),
  payload    jsonb,
  criado_em  timestamptz not null default now()
);
create index if not exists ftcam_sinais_busca
  on public.ftcam_sinais (aparelho, sessao, lado, criado_em);

-- RLS fechado: ninguém acessa direto; só a Edge Function (service role) mexe aqui.
alter table public.ftcam_sinais enable row level security;
revoke all on public.ftcam_sinais from anon, authenticated;
