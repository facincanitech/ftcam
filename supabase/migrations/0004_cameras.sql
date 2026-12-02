-- FTCam 1.2: o PC publica a lista das câmeras dele (só id, nome, modelo e se está online;
-- nunca imagem). É o que a tela inicial do app mostra, em casa ou fora.
alter table public.ftcam_aparelhos
  add column if not exists cameras jsonb;
