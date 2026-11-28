-- İlk açılışta CSV'yi ham tabloya alır, normalize tablolara dağıtır.
-- CSV, docker-compose ile /data altına bağlanır (./data/sessions_clean.csv).
COPY raw_sessions FROM '/data/sessions_clean.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

INSERT INTO sites (site_name)
SELECT DISTINCT site_name FROM raw_sessions;

INSERT INTO stations (station_id, site_id)
SELECT DISTINCT r.station_id, s.site_id
FROM raw_sessions r JOIN sites s ON s.site_name = r.site_name;

INSERT INTO users (user_code)
SELECT DISTINCT user_code FROM raw_sessions;

INSERT INTO charging_sessions
    (session_id, station_id, connector_id, user_code, start_ts, end_ts,
     kwh, duration_min, soc_start, soc_end, quality_flag)
SELECT session_id::bigint, station_id, connector_id::smallint, user_code,
       start_ts::timestamp, end_ts::timestamp,
       kwh::numeric, duration_min::numeric, soc_start::smallint, soc_end::smallint,
       NULLIF(quality_flag, '')
FROM raw_sessions;

-- Kontrol
SELECT COUNT(*) AS sessions, MIN(start_ts) AS first_ts, MAX(start_ts) AS last_ts FROM charging_sessions;
