-- Convidados: emails Google que o dono libera pra ver uma câmera (local e de fora).
create table if not exists ftcam_convidados (
  aparelho   uuid        not null references ftcam_aparelhos(id) on delete cascade,
  email      text        not null,
  criado_em  timestamptz not null default now(),
  primary key (aparelho, email)
);
create index if not exists ftcam_convidados_email on ftcam_convidados (email);
-- RLS fechado: só a Edge Function (service role) acessa.
alter table ftcam_convidados enable row level security;
