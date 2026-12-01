begin;

create table if not exists public.regions (
    region_code text primary key, name text not null
);
create table if not exists public.raw_api_data (
    id bigint generated always as identity primary key,
    run_id uuid unique not null default gen_random_uuid(),
    source text not null default 'BATCH_RAW' check (source = 'BATCH_RAW'),
    fetched_at timestamptz not null default now(),
    naver_trend_raw text not null,
    tourism_demand_raw text not null,
    tourism_consumption_raw text not null,
    naver_local_raw text not null,
    process_status text not null default 'PENDING' check (process_status in ('PENDING','PROCESSED','ERROR')),
    processed_at timestamptz, error_message text
);
create table if not exists public.naver_trend (
    reference_date date not null, keyword text not null check (length(btrim(keyword)) > 0),
    ratio numeric not null check (ratio between 0 and 100),
    raw_id bigint references public.raw_api_data(id),
    primary key (reference_date, keyword)
);
create table if not exists public.tourism_demand (
    reference_date date not null, region_code text references public.regions(region_code),
    stay_strength numeric not null check (stay_strength >= 0 and stay_strength < 'Infinity'::numeric),
    consumption_strength numeric not null check (consumption_strength >= 0 and consumption_strength < 'Infinity'::numeric),
    raw_id bigint references public.raw_api_data(id),
    primary key (reference_date, region_code)
);
create table if not exists public.local_places (
    place_key text not null, region_code text references public.regions(region_code),
    name text not null check (length(btrim(name)) > 0), category text not null,
    address text not null default '',
    latitude double precision not null check (latitude between 37.4 and 37.75),
    longitude double precision not null check (longitude between 126.7 and 127.3),
    raw_id bigint references public.raw_api_data(id),
    primary key (region_code, place_key)
);
create table if not exists public.ai_region_analysis (
    analysis_date date not null, region_code text references public.regions(region_code),
    summary text not null, limitations text not null, llm_provider text not null, model_name text not null,
    primary key (analysis_date, region_code)
);
create table if not exists public.collection_runs (
    run_id uuid primary key references public.raw_api_data(run_id),
    status text not null, trend_rows integer not null, tourism_rows integer not null,
    place_rows integer not null, created_at timestamptz not null default now()
);

create or replace function public.process_naver_trend_raw(batch public.raw_api_data)
returns integer language plpgsql set search_path = pg_catalog, public as $$
declare n integer;
begin
    insert into public.naver_trend (reference_date, keyword, ratio, raw_id)
    select (point.value->>'period')::date, series.value->>'title',
           (point.value->>'ratio')::numeric, batch.id
    from jsonb_array_elements(batch.naver_trend_raw::jsonb->'results') as series
    cross join lateral jsonb_array_elements(series.value->'data') as point
    on conflict (reference_date, keyword)
    do update set ratio=excluded.ratio, raw_id=excluded.raw_id;
    get diagnostics n = row_count;
    return n;
end $$;

create or replace function public.process_tourism_demand_raw(batch public.raw_api_data)
returns integer language plpgsql set search_path = pg_catalog, public as $$
declare
    a jsonb := batch.tourism_demand_raw::jsonb->'response';
    b jsonb := batch.tourism_consumption_raw::jsonb->'response';
    n integer;
    date_count integer;
begin
    if a#>>'{header,resultCode}' is distinct from '0000'
       or b#>>'{header,resultCode}' is distinct from '0000'
       or (a#>>'{body,totalCount}')::int is distinct from 26
       or (b#>>'{body,totalCount}')::int is distinct from 26
       or jsonb_array_length(a#>'{body,items,item}') is distinct from 26
       or jsonb_array_length(b#>'{body,items,item}') is distinct from 26 then
        raise exception 'Tourism response header or page size failed';
    end if;
    with stay as (
        select x->>'baseYm' ym, coalesce(nullif(x->>'signguCd','0'), x->>'areaCd') region,
               (x->>'tarSjrnDsIxVal')::numeric score
        from jsonb_array_elements(a#>'{body,items,item}') x
        where x->>'tarSjrnDsIxCd'='21' and x->>'areaCd'='11'
          and x->>'baseYm' ~ '^[0-9]{4}(0[1-9]|1[0-2])$'
    ), spending as (
        select x->>'baseYm' ym, coalesce(nullif(x->>'signguCd','0'), x->>'areaCd') region,
               (x->>'tarExpDsIxVal')::numeric score
        from jsonb_array_elements(b#>'{body,items,item}') x
        where x->>'tarExpDsIxCd'='22' and x->>'areaCd'='11'
          and x->>'baseYm' ~ '^[0-9]{4}(0[1-9]|1[0-2])$'
    ), written as (
        insert into public.tourism_demand
            (reference_date, region_code, stay_strength, consumption_strength, raw_id)
        select to_date(s.ym || '01','YYYYMMDD'), s.region, s.score, e.score, batch.id
        from stay s inner join spending e using (ym, region)
        on conflict (reference_date, region_code) do update
        set stay_strength=excluded.stay_strength, consumption_strength=excluded.consumption_strength,
            raw_id=excluded.raw_id
        returning reference_date
    )
    select count(*), count(distinct reference_date) into n, date_count from written;
    if n <> 26 or date_count <> 1 then
        raise exception 'Tourism month/region join failed';
    end if;
    return n;
end $$;

create or replace function public.process_naver_local_raw(batch public.raw_api_data)
returns integer language plpgsql set search_path = pg_catalog, public as $$
declare
    items jsonb := batch.naver_local_raw::jsonb->'items';
    n integer;
begin
    if coalesce(jsonb_array_length(items),0) not between 1 and 5 then
        raise exception 'NAVER Local expected 1 to 5 places';
    end if;
    with places as (
        select btrim(regexp_replace(x->>'title','<[^>]*>','','g')) as name,
               x->>'category' as category,
               coalesce(nullif(x->>'roadAddress',''), x->>'address', '') as address,
               (x->>'mapx')::double precision as longitude,
               (x->>'mapy')::double precision as latitude
        from jsonb_array_elements(items) x
    ), coords as (
        select name, category, address,
               case when abs(longitude)>180 and abs(latitude)>90 then longitude / 10000000 else longitude end as lon,
               case when abs(longitude)>180 and abs(latitude)>90 then latitude / 10000000 else latitude end as lat
        from places
    )
    insert into public.local_places (place_key, region_code, name, category, address, longitude, latitude, raw_id)
    select md5(jsonb_build_array(name, address, lon, lat)::text), '11', name, category,
           address, lon, lat, batch.id
    from coords
    on conflict (region_code, place_key)
    do update set category=excluded.category, raw_id=excluded.raw_id;
    get diagnostics n = row_count;
    return n;
end $$;

create or replace function public.trigger_process_batch_raw()
returns trigger language plpgsql set search_path = pg_catalog, public as $$
declare t integer; d integer; p integer;
begin
    -- This block rolls back every normalized write if any parser fails.
    begin
        t := public.process_naver_trend_raw(new);
        d := public.process_tourism_demand_raw(new);
        p := public.process_naver_local_raw(new);
        if t < 1 or d <> 26 or p not between 1 and 5 then
            raise exception 'Batch coverage checks failed';
        end if;
        update public.raw_api_data set process_status='PROCESSED', processed_at=now(), error_message=null where id=new.id;
        insert into public.collection_runs (run_id, status, trend_rows, tourism_rows, place_rows)
        values (new.run_id,'PROCESSED',t,d,p);
    exception when others then
        update public.raw_api_data set process_status='ERROR', processed_at=now(),
            error_message='SQLSTATE ' || sqlstate where id=new.id;
        insert into public.collection_runs (run_id, status, trend_rows, tourism_rows, place_rows)
        values (new.run_id,'ERROR',0,0,0);
    end;
    return new;
end $$;
create or replace trigger trg_process_batch_raw after insert on public.raw_api_data
for each row execute function public.trigger_process_batch_raw();

revoke execute on function public.process_naver_trend_raw(public.raw_api_data),
    public.process_tourism_demand_raw(public.raw_api_data),
    public.process_naver_local_raw(public.raw_api_data), public.trigger_process_batch_raw()
from public, anon, authenticated;
grant execute on function public.process_naver_trend_raw(public.raw_api_data),
    public.process_tourism_demand_raw(public.raw_api_data),
    public.process_naver_local_raw(public.raw_api_data), public.trigger_process_batch_raw()
to service_role;
grant usage, select on sequence public.raw_api_data_id_seq to service_role;

do $$
declare t text;
begin
    foreach t in array array['regions','naver_trend','tourism_demand','local_places','ai_region_analysis','collection_runs','raw_api_data'] loop
        execute format('alter table public.%I enable row level security', t);
        execute format('revoke all on public.%I from anon, authenticated', t);
        execute format('grant select, insert, update on public.%I to service_role', t);
        if t not in ('raw_api_data', 'collection_runs') then
            execute format('grant select on public.%I to anon, authenticated', t);
            execute format('drop policy if exists dashboard_read on public.%I', t);
            execute format('create policy dashboard_read on public.%I for select to anon, authenticated using (true)', t);
        end if;
    end loop;
end $$;
commit;
