CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
-- separate database for automated tests
SELECT 'CREATE DATABASE companion_test OWNER companion'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'companion_test')\gexec
\connect companion_test
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
