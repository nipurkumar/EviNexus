#!/bin/sh
# PostgreSQL image bootstrap for an empty, development-only data directory.
set -eu
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=ON_ERROR_STOP=1 <<'SQL'
\getenv owner_password EVINEXUS_OWNER_PASSWORD
\getenv runtime_password EVINEXUS_RUNTIME_PASSWORD
CREATE ROLE evi_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
CREATE ROLE evi_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'runtime_password';
ALTER DATABASE evinexus OWNER TO evi_owner;
REVOKE CONNECT, TEMPORARY ON DATABASE evinexus FROM PUBLIC;
GRANT CONNECT ON DATABASE evinexus TO evi_runtime;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO evi_runtime;
SQL
