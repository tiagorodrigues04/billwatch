-- BillWatch: os talões guardados por quem tem conta (ver ui/conta.py e contas/talao_guardado.py).
-- Corre isto uma vez no SQL Editor do Supabase (Dashboard -> SQL Editor -> New query -> Run).
--
-- Guarda-se SÓ o resumo do talão: para cada serviço o nome, a categoria, o valor por mês e a
-- frequência, mais o total por mês e a data em que foi guardado. Nunca os movimentos, as descrições,
-- os ficheiros nem o nome do titular.
-- Com o Row Level Security ligado, cada pessoa só vê, só guarda e só apaga os seus talões. Um talão
-- guardado não se altera (não há política de update): para mudar, guarda-se outro.

create table if not exists public.taloes (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  guardado_em  timestamptz not null default now(),
  total_mensal numeric(10, 2) not null check (total_mensal >= 0),
  -- [{"nome": "Netflix", "categoria": "Streaming", "valor_mensal": 9.99, "frequencia": "Mensal"}, ...]
  servicos     jsonb not null check (jsonb_typeof(servicos) = 'array' and jsonb_array_length(servicos) <= 100)
);

create index if not exists taloes_por_pessoa on public.taloes (user_id, guardado_em desc);

alter table public.taloes enable row level security;

drop policy if exists "ver os meus talões" on public.taloes;
create policy "ver os meus talões" on public.taloes
  for select to authenticated using (auth.uid() = user_id);

drop policy if exists "guardar os meus talões" on public.taloes;
create policy "guardar os meus talões" on public.taloes
  for insert to authenticated with check (auth.uid() = user_id);

drop policy if exists "apagar os meus talões" on public.taloes;
create policy "apagar os meus talões" on public.taloes
  for delete to authenticated using (auth.uid() = user_id);

-- Quem não tem sessão iniciada (o papel anon) não chega à tabela, nem para ler.
revoke all on public.taloes from anon;
grant select, insert, delete on public.taloes to authenticated;
