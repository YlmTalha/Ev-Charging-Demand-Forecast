# EV Şarj Talebi Tahmini (DBMS Projesi)

Senaryo: zaman serisi tahmini. Veri: Güney Kore EV şarj oturumları (72.856 oturum, CC BY 4.0).

## Akış
CSV → PostgreSQL (Docker) → Python SQL ile günlük talebi çeker → model → tahminler `forecasts` tablosuna geri yazılır → Flask sayfası gösterir

## Yapılacaklar
- [ ] 1. Hocadan senaryo onayı (EV şarj verisiyle talep tahmini)
- [ ] 2. CSV'yi indir, `data/` klasörüne koy
- [ ] 3. `cp .env.example .env`, parolayı değiştir, `docker compose up -d`
- [ ] 4. CSV'yi `raw_sessions`'a yükle, tipleri kontrol et, normalize tablolara aktar
- [ ] 5. `daily_demand` görünümünden SQL ile veri çek, ön işleme (eksik, aykırı, lag)
- [ ] 6. Baseline (ortalama) + Linear Regression / Random Forest, zamana göre train/test
- [ ] 7. MAE / RMSE hesapla, `model_runs` ve `forecasts` tablolarına yaz
- [ ] 8. Flask basit sayfa + Dockerfile
- [ ] 9. İndeksli / indeksiz sorgu süresi karşılaştırması (veri yapısı etkisi bölümü)
- [ ] 10. Mimari diyagram, rapor (Medium), GitHub, demo videosu
