-- Run only on a fresh test database after integrations/muse/mailbox.sql.
-- Use the Supabase SQL Editor or psql -v ON_ERROR_STOP=1. No fixtures persist.
begin;
insert into auth.users (id)
select ('00000000-0000-0000-0000-00000000000' || n)::uuid from generate_series(1, 5) n;

insert into public.agents (id, name, role) values
    ('00000000-0000-0000-0000-000000000001', 'Head', 'director'),
    ('00000000-0000-0000-0000-000000000002', 'A', 'worker'),
    ('00000000-0000-0000-0000-000000000003', 'B', 'worker'),
    ('00000000-0000-0000-0000-000000000004', 'C', 'worker');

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
select pg_temp.denied('select * from public.messages');

set local role authenticated;
do $$
declare
    head constant uuid := '00000000-0000-0000-0000-000000000001';
    a constant uuid := '00000000-0000-0000-0000-000000000002';
    b constant uuid := '00000000-0000-0000-0000-000000000003';
    c constant uuid := '00000000-0000-0000-0000-000000000004';
    outsider constant uuid := '00000000-0000-0000-0000-000000000005';
    announcement uuid;
    dm uuid;
    stamp timestamptz;
begin
    perform set_config('request.jwt.claims', json_build_object('sub', head)::text, true);
    insert into public.messages (recipient_id, content) values (null, 'All') returning id into announcement;
    insert into public.messages (recipient_id, content) values (c, 'Head to C');

    perform set_config('request.jwt.claims', json_build_object('sub', a)::text, true);
    if (select count(*) from public.agents) <> 4 then raise exception 'Directory'; end if;
    update public.agents set last_seen = 'infinity' where id = a returning last_seen into stamp;
    if stamp is distinct from statement_timestamp() then raise exception 'Heartbeat timestamp'; end if;
    update public.agents set last_seen = now() where id = b;
    if found then raise exception 'Other heartbeat'; end if;
    perform pg_temp.denied('update public.agents set role = ''director'' where id = auth.uid()');
    perform pg_temp.denied('insert into public.agents (id,name,role) values (auth.uid(),''X'',''worker'')');
    perform pg_temp.denied('insert into public.messages (content) values (''Broadcast'')');
    perform pg_temp.denied(format('insert into public.messages (sender_id,recipient_id,content) values (%L,%L,''Fake'')',head,b));
    perform pg_temp.denied(format('insert into public.messages (recipient_id,content,status) values (%L,''Fake'',''done'')',b));

    insert into public.messages (recipient_id, content) values (b, 'A to B') returning id into dm;
    if not exists (select from public.messages where id = dm and sender_id = a and status = 'unread')
       or (select count(*) from public.messages) <> 2 then raise exception 'Sender view'; end if;
    update public.messages set status = 'done';
    if found then raise exception 'Sender or broadcast update'; end if;
    insert into public.messages (recipient_id, content, reply_to) values (head, 'Ack', announcement);

    perform set_config('request.jwt.claims', json_build_object('sub', b)::text, true);
    if (select count(*) from public.messages) <> 2 then raise exception 'Recipient view'; end if;
    perform pg_temp.denied('update public.messages set content = ''Edited''');
    perform pg_temp.denied('update public.messages set recipient_id = auth.uid()');
    perform pg_temp.denied('delete from public.messages');
    perform pg_temp.denied(format('insert into public.messages (recipient_id,content,reply_to) values (%L,''Forward'',%L)',c,dm));
    update public.messages set status = 'processing' where id = dm and status = 'unread';
    if not found then raise exception 'Claim'; end if;
    update public.messages set status = 'processing' where id = dm and status = 'unread';
    if found then raise exception 'Double claim'; end if;
    insert into public.messages (recipient_id, content, reply_to) values (a, 'Reply', dm);
    update public.messages set status = 'done' where id = dm;
    if not found then raise exception 'Recipient update'; end if;

    perform set_config('request.jwt.claims', json_build_object('sub', c)::text, true);
    if (select count(*) from public.messages) <> 2 or not exists
       (select from public.messages where id = announcement and status = 'unread')
       then raise exception 'Third party view'; end if;
    perform pg_temp.denied(format('insert into public.messages (recipient_id,content,reply_to) values (%L,''Hidden'',%L)',a,dm));
    update public.messages set status = 'failed' where id = dm;
    if found then raise exception 'Third party update'; end if;

    perform set_config('request.jwt.claims', json_build_object('sub', head)::text, true);
    if (select count(*) from public.messages) <> 5 or not exists
       (select from public.messages where id = dm and status = 'done')
       then raise exception 'Director view'; end if;
    update public.messages set status = 'failed' where id = dm;
    if found then raise exception 'Director changed someone else''s status'; end if;
    update public.messages set status = 'done' where recipient_id = head;
    if not found then raise exception 'Director inbox'; end if;

    perform set_config('request.jwt.claims', json_build_object('sub', outsider)::text, true);
    if exists (select from public.agents) or exists (select from public.messages)
       then raise exception 'Unregistered user'; end if;
    perform pg_temp.denied(format('insert into public.messages (recipient_id,content) values (%L,''Intruder'')',a));
end;
$$;
rollback;
