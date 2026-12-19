-- Run only on a fresh test database after integrations/muse/agents.sql.
-- Use the Supabase SQL Editor or psql -v ON_ERROR_STOP=1. No fixtures persist.
begin;
insert into auth.users (id)
select ('00000000-0000-0000-0000-00000000000' || n)::uuid from generate_series(1, 4) n;

insert into public.agents (id, code, channel, name, role) values
    ('00000000-0000-0000-0000-000000000001', 'M001', 'Threads', 'Head', 'director'),
    ('00000000-0000-0000-0000-000000000002', 'M002', 'Chess', 'A', 'worker'),
    ('00000000-0000-0000-0000-000000000003', 'M003', 'Trivia', 'B', 'worker');

do $$
begin
    begin
        update public.agents set role = 'director' where name = 'A';
        raise exception 'Second Director accepted';
    exception when unique_violation then null;
    end;
end;
$$;

create function pg_temp.denied(command text) returns void
language plpgsql security invoker as $$
begin
    execute command;
    raise exception 'Unexpected permission: %', command;
exception when insufficient_privilege then null;
end;
$$;

set local role anon;
select pg_temp.denied('select * from public.agents');

set local role authenticated;
do $$
declare
    a constant uuid := '00000000-0000-0000-0000-000000000002';
    b constant uuid := '00000000-0000-0000-0000-000000000003';
    outsider constant uuid := '00000000-0000-0000-0000-000000000004';
    stamp timestamptz;
begin
    perform set_config('request.jwt.claims', json_build_object('sub', a)::text, true);
    if (select count(*) from public.agents) <> 3 then raise exception 'Directory'; end if;
    update public.agents set last_seen = 'infinity' where id = a returning last_seen into stamp;
    if stamp is distinct from statement_timestamp() then raise exception 'Heartbeat timestamp'; end if;
    update public.agents set last_seen = now() where id = b;
    if found then raise exception 'Other heartbeat'; end if;
    perform pg_temp.denied('update public.agents set role = ''director'' where id = auth.uid()');
    perform pg_temp.denied('update public.agents set code = ''M010'' where id = auth.uid()');
    perform pg_temp.denied('delete from public.agents');
    perform set_config('request.jwt.claims', json_build_object('sub', outsider)::text, true);
    if exists (select from public.agents) then raise exception 'Unregistered user'; end if;
    perform pg_temp.denied('insert into public.agents (id,code,channel,name,role) values (auth.uid(),''M010'',''X'',''X'',''worker'')');
end;
$$;
rollback;
