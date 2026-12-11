-- Rebuild the modelled layers from scratch on every run.
-- intermediate: helper tables used while building the marts (not for reporting)
-- marts:        the star schema the assistant queries (exported as a Parquet snapshot)
DROP SCHEMA IF EXISTS marts CASCADE;
DROP SCHEMA IF EXISTS intermediate CASCADE;
CREATE SCHEMA intermediate;
CREATE SCHEMA marts;
