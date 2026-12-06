-- Bound dissolved-oxygen graph reads by the device and requested time range
-- before constructing the JSON readings used for plot buckets.
begin;
set local lock_timeout = '5s';
set local statement_timeout = '60s';

create index device_metric_observations_do_observed_at_idx
  on public.device_metric_observations (device_id, observed_at)
  where metric = 'do' and observed_at is not null;
create index device_metric_observations_do_unknown_received_at_idx
  on public.device_metric_observations (device_id, received_at)
  where metric = 'do' and observed_at is null;

create or replace function public.backend_metric_do_graph(
  p_device_id uuid, p_installation_id uuid, p_request_id uuid, p_window text, p_count integer
) returns jsonb language plpgsql security definer set search_path='' as $$
declare
  end_at timestamptz := clock_timestamp();
  start_at timestamptz;
  span interval;
  result jsonb;
begin
  perform 1 from public.device_access
    where device_id = p_device_id and installation_id = p_installation_id and status = 'active'
    for share;
  if not found then return jsonb_build_object('status','not_active'); end if;
  if p_request_id is null or p_window is null or p_window not in ('1h','6h','24h')
    or p_count is null or p_count < 1 or p_count > 100 then
    return jsonb_build_object('status','invalid');
  end if;
  start_at := end_at - case p_window
    when '1h' then interval '1 hour'
    when '6h' then interval '6 hours'
    else interval '24 hours' end;
  span := (end_at-start_at)/p_count;

  with observations as materialized (
    select o.observed_at, identity.stable_identity,
      jsonb_build_object(
        'observation', o.input_observation || jsonb_build_object(
          'quality',o.quality,'do_mg_l',o.do_mg_l,'feed_remaining_g',o.feed_remaining_g,
          'feed_percent',o.feed_percent,'calibration_revision',o.calibration_revision
        ),
        'stable_identity',identity.stable_identity,'observed_at',o.observed_at,
        'time_basis',o.time_basis,'received_at',o.received_at
      ) as reading
    from public.device_metric_observations o
    cross join lateral (select 'metric:do:'||o.boot_id||':'||o.sample_sequence as stable_identity) identity
    where o.device_id = p_device_id and o.metric = 'do'
      and ((o.observed_at >= start_at and o.observed_at < end_at)
        or (o.observed_at is null and o.received_at >= start_at and o.received_at < end_at))
    union all
    select legacy.observed_at, legacy.stable_identity,
      jsonb_build_object(
        'observation', jsonb_build_object(
          'metric','do','boot_id',t.boot_id,'sequence',t.sample_sequence,'measured_at',t.measured_at,
          'captured_at',null,'time_quality',t.time_quality,'quality',t.do_quality,'do_mg_l',t.do_mg_l,
          'feed_remaining_g',null,'feed_percent',null,'calibration_revision',null
        ),
        'stable_identity',legacy.stable_identity,'observed_at',legacy.observed_at,
        'time_basis',case when legacy.observed_at is null then 'unknown' else 'measured' end,
        'received_at',t.received_at
      )
    from public.device_telemetry t
    cross join lateral (
      select 'legacy:do:'||t.boot_id||':'||t.sample_sequence as stable_identity,
        case when t.time_quality in ('synced','rtc') and t.measured_at <= t.received_at then t.measured_at end as observed_at
    ) legacy
    where t.device_id = p_device_id
      and ((legacy.observed_at >= start_at and legacy.observed_at < end_at)
        or (legacy.observed_at is null and t.received_at >= start_at and t.received_at < end_at))
  ), buckets as (
    select n, start_at+n*span as lo, start_at+(n+1)*span as hi
    from generate_series(0,p_count-1) n
  ), points as (
    select b.*, coalesce(picked.sample_count,0) as sample_count, picked.reading
    from buckets b
    left join lateral (
      select count(*) over () as sample_count, o.reading
      from observations o
      where o.observed_at >= b.lo and o.observed_at < b.hi
      order by o.observed_at desc, o.stable_identity collate "C" desc
      limit 1
    ) picked on true
  )
  select jsonb_build_object(
    'status','ok','request_id',p_request_id,'device_id',p_device_id,'server_time',end_at,'window',p_window,
    'window_start',start_at,'window_end',end_at,'requested_count',p_count,'returned_count',p_count,
    'invalid_time_sample_count',(select count(*) from observations where observed_at is null),
    'samples',(select jsonb_agg(jsonb_build_object(
      'bucket_start',lo,'bucket_end',hi,'observation',reading,'sample_count',sample_count
    ) order by n) from points)
  ) into result;
  return result;
end $$;

commit;
