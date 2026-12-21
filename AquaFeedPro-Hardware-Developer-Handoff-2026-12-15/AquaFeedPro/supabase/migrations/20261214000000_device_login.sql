-- Preserve existing phone memberships. New sign-ins require explicit provisioning.
drop function public.art38_create_pairing_challenge(uuid,uuid,uuid,text,text);
drop function public.art38_redeem_pairing_challenge(uuid,uuid,uuid,text);
create table private.device_logins (
  device_id uuid primary key references public.devices(device_id) on delete cascade,
  login_name text not null unique check (login_name ~ '^[a-z0-9][a-z0-9_-]{2,39}$'),
  verifier bytea not null check (octet_length(verifier) = 32)
);
alter table private.device_logins enable row level security;
revoke all on private.device_logins from public, anon, authenticated;
grant select,insert,update,delete on private.device_logins to service_role;

-- Keep the installed simulator capability and lock-order patches intact.
do $$
declare
  definition text := replace(pg_get_functiondef(
    'public.art38_provision_simulated_device(uuid,text,boolean)'::regprocedure), E'\r\n', E'\n');
  old_block constant text := $old$  update private.pairing_challenges
    set consumed_at = coalesce(consumed_at, now())
    where device_id = p_device_id and consumed_at is null;$old$;
begin
  if strpos(definition,old_block) = 0 then
    raise exception 'Unexpected simulator provisioning definition';
  end if;
  execute replace(definition,old_block,
    '  delete from private.device_logins where device_id = p_device_id;');
end;
$$;

drop table private.pairing_challenges;

create function public.set_device_login(p_device_id uuid, p_name text, p_verifier_hex text, p_rotate boolean)
returns boolean language plpgsql set search_path = '' as $$
begin
  perform 1 from private.device_credentials
    where device_id=p_device_id and revoked_at is null for update;
  if not found then return false; end if;
  if p_rotate then
    update private.device_logins set verifier=decode(p_verifier_hex,'hex')
      where device_id=p_device_id and login_name=lower(p_name);
    return found;
  end if;
  insert into private.device_logins values(p_device_id,lower(p_name),decode(p_verifier_hex,'hex'))
    on conflict do nothing;
  return exists(select from private.device_logins where device_id=p_device_id
    and login_name=lower(p_name) and verifier=decode(p_verifier_hex,'hex'));
end;
$$;

create function public.device_login(p_name text, p_installation_id uuid, p_verifier_hex text)
returns jsonb language plpgsql set search_path = '' set timezone = 'UTC' as $$
declare
  p_device_id uuid;
  v_device public.devices%rowtype;
  v_access public.device_access%rowtype;
begin
  select device_id into p_device_id from private.device_logins where login_name=lower(p_name);
  perform 1 from private.device_credentials where device_id=p_device_id and revoked_at is null for update;
  if not found or not exists(select from private.device_logins where device_id=p_device_id
    and login_name=lower(p_name) and verifier=decode(p_verifier_hex,'hex')) then
    return jsonb_build_object('status','invalid');
  end if;
  select * into strict v_device from public.devices where device_id=p_device_id;
  insert into public.device_access
    (device_id, installation_id, status, alias, location, granted_at, revoked_at)
  values (p_device_id, p_installation_id, 'active', null, null, now(), null)
  on conflict (device_id, installation_id) do update set
    status = 'active',
    granted_at = now(), revoked_at = null where device_access.status <> 'active';
  select * into v_access
  from public.device_access a
  where a.device_id = p_device_id
    and a.installation_id = p_installation_id
    and a.status = 'active';

  insert into private.security_audit_events (device_id, installation_id, event_type)
    values (p_device_id, p_installation_id, 'pair_granted');

  return jsonb_build_object(
    'status', 'paired',
    'device', jsonb_build_object(
      'device_id', v_device.device_id,
      'model', v_device.model,
      'firmware_version', v_device.firmware_version,
      'protocol_major', v_device.protocol_major,
      'is_simulated', v_device.is_simulated,
      'capabilities_revision', v_device.capabilities_revision,
      'capabilities', v_device.capabilities
    ),
    'access', jsonb_build_object(
      'device_id', v_access.device_id,
      'alias', v_access.alias,
      'location', v_access.location,
      'granted_at', v_access.granted_at
    )
  );
end;
$$;

revoke all on function public.device_login(text,uuid,text), public.set_device_login(uuid,text,text,boolean) from public, anon, authenticated;
grant execute on function public.device_login(text,uuid,text), public.set_device_login(uuid,text,text,boolean) to service_role;
