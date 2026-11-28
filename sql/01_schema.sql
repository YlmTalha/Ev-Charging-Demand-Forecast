-- EV şarj talebi tahmini — şema
-- NOT: Sütun adları/tipleri Nature Scientific Data makalesindeki 16 sütuna göre yazıldı.
--      CSV indirilince tipler (özellikle Duration, Demand birimi) kontrol edilip güncellenecek.

-- 1) Ham veri (CSV buraya olduğu gibi yüklenir)
CREATE TABLE raw_sessions (
    chargingsessionid text, userid text, chargerid text, chargercompany text,
    location text, chargertype text, chargercapacity text, chargerac_dc text,
    startday text, starttime text, endday text, endtime text,
    startdatetime text, enddatetime text, duration text, demand text
);

-- 2) Normalize tablolar
CREATE TABLE users (
    user_id        integer PRIMARY KEY            -- 0 = abone olmayan müşteri
);

CREATE TABLE chargers (
    charger_id       integer PRIMARY KEY,
    charger_company  text,
    location         text,
    charger_type     text,
    charger_capacity numeric,
    charger_ac_dc    text
);

CREATE TABLE charging_sessions (
    session_id      bigint PRIMARY KEY,
    user_id         integer NOT NULL REFERENCES users(user_id),
    charger_id      integer NOT NULL REFERENCES chargers(charger_id),
    start_datetime  timestamp NOT NULL,
    end_datetime    timestamp NOT NULL,
    duration        numeric,                       -- birim: CSV'den doğrulanacak
    demand          numeric                        -- birim: CSV'den doğrulanacak
);
CREATE INDEX idx_sessions_start ON charging_sessions (start_datetime);
CREATE INDEX idx_sessions_charger ON charging_sessions (charger_id);
CREATE INDEX idx_sessions_user ON charging_sessions (user_id);

-- 3) Model tarafı: çalıştırma kaydı, metrikler, tahminler (modelin çıktısı DB'ye geri yazılır)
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

-- 4) Modelin okuyacağı günlük özet
CREATE VIEW daily_demand AS
SELECT start_datetime::date AS day,
       COUNT(*)             AS sessions,
       SUM(demand)          AS total_demand
FROM charging_sessions
GROUP BY 1
ORDER BY 1;
