with rel as (
 select n.nspname as schema_name, c.relname as relation, c.oid, c.relkind, c.relrowsecurity as rls
 from pg_class c join pg_namespace n on n.oid=c.relnamespace
 where c.relkind in ('r','p','v','m','f') and n.nspname not in ('pg_catalog','information_schema') and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%'
)
select schema_name, relation, relkind, rls,
 case when schema_name in ('public','private') then
 (select string_agg(a.attname || ':' || format_type(a.atttypid,a.atttypmod), ', ' order by a.attnum) from pg_attribute a where a.attrelid=rel.oid and a.attnum>0 and not a.attisdropped)
 end as columns,
 case when schema_name in ('public','private') then
 (select string_agg(pg_get_constraintdef(k.oid), ' | ' order by k.contype,k.conname) from pg_constraint k where k.conrelid=rel.oid and k.contype in ('p','f','u'))
 end as keys,
 case when schema_name in ('public','private') then has_table_privilege('authenticated',oid,'select') end as auth_select
from rel order by schema_name,relation
