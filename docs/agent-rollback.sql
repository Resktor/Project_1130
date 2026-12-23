-- Offline only, after backup. Removes v1 history and snapshots.
BEGIN IMMEDIATE;
DROP TABLE IF EXISTS agent_trace;
DROP TABLE IF EXISTS agent_job;
DROP TABLE IF EXISTS agent_memory;
DROP TABLE IF EXISTS agent_session;
COMMIT;
