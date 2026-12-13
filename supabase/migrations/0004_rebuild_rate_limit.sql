-- Rate-limit buckets are temporary counters and may be discarded safely.
-- Rebuild them to repair deployments where an older table schema exists.
drop function if exists public.consume_rate_limit(text, text, integer, integer);
drop table if exists public.rate_limit_buckets;

create table public.rate_limit_buckets (
    scope text not null,
    key_hash text not null,
    window_started_at timestamptz not null,
    request_count integer not null check (request_count > 0),
    primary key (scope, key_hash)
);

alter table public.rate_limit_buckets enable row level security;
grant all on table public.rate_limit_buckets to service_role;

create or replace function public.consume_rate_limit(
    p_scope text,
    p_key_hash text,
    p_window_seconds integer,
    p_limit integer
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_now timestamptz := pg_catalog.clock_timestamp();
    v_count integer;
begin
    if p_scope is null or p_key_hash is null
       or p_window_seconds <= 0 or p_limit <= 0 then
        raise exception 'Invalid rate limit parameters';
    end if;

    insert into public.rate_limit_buckets as current_bucket
        (scope, key_hash, window_started_at, request_count)
    values (p_scope, p_key_hash, v_now, 1)
    on conflict (scope, key_hash) do update
       set window_started_at = case
               when current_bucket.window_started_at
                    <= v_now - pg_catalog.make_interval(secs => p_window_seconds)
                   then v_now
               else current_bucket.window_started_at
           end,
           request_count = case
               when current_bucket.window_started_at
                    <= v_now - pg_catalog.make_interval(secs => p_window_seconds)
                   then 1
               else current_bucket.request_count + 1
           end
    returning request_count into v_count;

    return v_count <= p_limit;
end;
$$;

revoke all on function public.consume_rate_limit(text, text, integer, integer) from public;
grant execute on function public.consume_rate_limit(text, text, integer, integer)
    to service_role;
