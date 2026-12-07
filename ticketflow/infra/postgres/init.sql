CREATE DATABASE dagster OWNER ticketflow;
CREATE ROLE grafana_reader LOGIN PASSWORD 'grafana_readonly';
GRANT CONNECT ON DATABASE ticketflow TO grafana_reader;
GRANT USAGE ON SCHEMA public TO grafana_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE ticketflow IN SCHEMA public GRANT SELECT ON TABLES TO grafana_reader;
