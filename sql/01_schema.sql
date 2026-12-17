-- EV şarj talebi tahmini — şema (Şarj Mahal, Ocak–Kasım 2026, anonimleştirilmiş)
-- Birimler: kwh = kWh, duration_min = dakika. Zamanlar Türkiye saati (UTC kayması düzeltilmiş).

-- 1) Ham veri: CSV (data/sessions_clean.csv) buraya olduğu gibi yüklenir
CREATE TABLE raw_sessions (
    session_id   text, station_id text, connector_id text, site_name text,
    user_code    text, start_ts   text, end_ts text,
    kwh          text, duration_min text, soc_start text, soc_end text,
    quality_flag text
);

-- 2) Normalize tablolar (1 lokasyon -> N istasyon -> N oturum, 1 kullanıcı -> N oturum)
CREATE TABLE sites (
    site_id    serial PRIMARY KEY,
    site_name  text NOT NULL UNIQUE
);

CREATE TABLE stations (
    station_id text PRIMARY KEY,
    site_id    integer NOT NULL REFERENCES sites(site_id)
);

CREATE TABLE users (
    user_code  text PRIMARY KEY                   -- anonim kod (U00001 ...), gerçek ID yok
);

CREATE TABLE charging_sessions (
    session_id    bigint PRIMARY KEY,
    station_id    text    NOT NULL REFERENCES stations(station_id),
    connector_id  smallint NOT NULL,
    user_code     text    NOT NULL REFERENCES users(user_code),
    start_ts      timestamp NOT NULL,
    end_ts        timestamp NOT NULL,
    kwh           numeric NOT NULL,                -- hedef: talep (kWh)
    duration_min  numeric,
    soc_start     smallint,
    soc_end       smallint,
    quality_flag  text                             -- NULL = temiz; zero_kwh, bad_duration, over_24h, kwh_outlier
);
CREATE INDEX idx_sessions_start   ON charging_sessions (start_ts);
CREATE INDEX idx_sessions_station ON charging_sessions (station_id);
CREATE INDEX idx_sessions_user    ON charging_sessions (user_code);

-- 3) Model tarafı: çalıştırma kaydı ve tahminler (modelin çıktısı DB'ye geri yazılır)
CREATE TABLE model_runs (
    run_id       serial PRIMARY KEY,
    model_name   text NOT NULL,
    trained_at   timestamp NOT NULL DEFAULT now(),
    train_start  date, train_end date,
    test_start   date, test_end  date,
    mae          numeric, rmse numeric, mape numeric,
    notes        text
);

CREATE TABLE forecasts (
    forecast_id      serial PRIMARY KEY,
    run_id           integer NOT NULL REFERENCES model_runs(run_id),
    target_date      date NOT NULL,
    predicted_demand numeric NOT NULL,
    actual_demand    numeric,                      -- test döneminde gerçek değer
    created_at       timestamp NOT NULL DEFAULT now()
);
CREATE INDEX idx_forecasts_date ON forecasts (target_date);

-- Next 7 days after the data ends, from the best model refit on all days
-- (Verinin bittiği günden sonraki 7 gün; tüm veriyle yeniden eğitilen en iyi modelden)
CREATE TABLE IF NOT EXISTS next_forecasts (
    id               serial PRIMARY KEY,
    run_id           integer NOT NULL REFERENCES model_runs(run_id),
    target_date      date NOT NULL,
    predicted_demand numeric NOT NULL,
    created_at       timestamp NOT NULL DEFAULT now()
);

-- 4) Modelin okuyacağı özetler (yalnızca temiz oturumlar)
CREATE VIEW daily_demand AS
SELECT start_ts::date  AS day,
       COUNT(*)        AS sessions,
       SUM(kwh)        AS total_kwh
FROM charging_sessions
WHERE quality_flag IS NULL
GROUP BY 1
ORDER BY 1;

CREATE VIEW hourly_demand AS
SELECT date_trunc('hour', start_ts) AS hour,
       COUNT(*)                     AS sessions,
       SUM(kwh)                     AS total_kwh
FROM charging_sessions
WHERE quality_flag IS NULL
GROUP BY 1
ORDER BY 1;
