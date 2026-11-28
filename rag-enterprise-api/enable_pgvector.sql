-- rag-enterprise-api/.env 기준: localhost:5432 / postgres
-- VS Code Database Client에서 RAG local PostgreSQL → postgres 연결을 선택합니다.
SELECT current_database() AS database_name;

CREATE EXTENSION IF NOT EXISTS vector;

SELECT extname, extversion
FROM pg_extension
WHERE extname = 'vector';
