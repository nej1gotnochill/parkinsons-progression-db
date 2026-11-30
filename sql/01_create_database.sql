-- =====================================================================
-- 01_create_database.sql
-- Creates the project database and roles.
-- Run this ONCE, as a superuser, with psql:
--
--   psql -h localhost -p 5432 -U postgres -f sql/01_create_database.sql
--
-- When using docker/docker-compose.yml the database and user are created
-- by the container's POSTGRES_* environment variables, so this script is
-- only needed for a native PostgreSQL installation.
-- =====================================================================

-- Create a dedicated, least-privilege application role.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pd_user') THEN
        CREATE ROLE pd_user LOGIN PASSWORD 'change_me';
    END IF;
END
$$;

-- A database cannot be created inside a transaction block, so it is run as
-- a top-level statement. Re-running the file is safe: the error is expected
-- and harmless when the database already exists.
CREATE DATABASE parkinsons_progression
    WITH ENCODING 'UTF8'
    TEMPLATE template0;

-- psql meta-command: switch into the new database.
\connect parkinsons_progression

CREATE SCHEMA IF NOT EXISTS public AUTHORIZATION pd_user;

COMMENT ON DATABASE parkinsons_progression IS
    'Parkinson''s Disease Progression Analysis and Prediction - DBMS project';
