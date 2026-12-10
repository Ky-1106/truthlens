-- One-time local database setup. Run as the PostgreSQL superuser (you will be prompted for ITS password):
--   & "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -v pw="CHOOSE_A_PASSWORD" -f scripts\db-setup.sql
-- Then put the same value in the repo-root .env as DB_PASSWORD (the .env file is git-ignored).
CREATE ROLE truthlens LOGIN PASSWORD :'pw';
CREATE DATABASE truthlens OWNER truthlens;
