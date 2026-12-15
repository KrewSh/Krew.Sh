CREATE DATABASE fovea_test;
CREATE DATABASE fovea_eval;
\connect fovea_test
CREATE EXTENSION IF NOT EXISTS vector;
\connect fovea_eval
CREATE EXTENSION IF NOT EXISTS vector;
\connect fovea
CREATE EXTENSION IF NOT EXISTS vector;
