-- Shows every table that is still open. The result must be empty.
select schemaname, tablename from pg_tables where schemaname = 'public' and not rowsecurity;
