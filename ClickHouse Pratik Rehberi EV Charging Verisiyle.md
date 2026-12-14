# ClickHouse Pratik Rehberi: EV Charging Verisiyle

Bu pratikte ödevdeki EV charging verisini ClickHouse'a yükleyip ödevin altı raporunu yazacağız. 

## Hazırlık

| Gereken | Neden |
| --- | --- |
| Docker (Desktop veya Engine) | ClickHouse server'ı container olarak çalıştırmak için |
| En az 4 GB boş RAM | Adım 6'daki 10 milyon satırlık test için |
| Ödevin `data/` klasörü | `networks.csv`, `stations.csv`, `chargers.csv`, `charging_sessions.csv`, `payments.csv` |
| Bonus B için: ödevdeki PostgreSQL container'ı (`dm_postgresql`) | ClickHouse'tan PostgreSQL'i canlı okumak için |

Komutları ödevin kök klasöründe, yani `data/` klasörünü gören yerde çalıştır:

```
ev-charging-homework/
├── data/
│   ├── networks.csv
│   ├── stations.csv
│   ├── chargers.csv
│   ├── charging_sessions.csv
│   └── payments.csv
└── ...
```

## Adım 1: ClickHouse'u Docker ile başlat ve bağlan

ClickHouse 26.8 LTS sürümünü tek bir container olarak başlatıyoruz. LTS (Long Term Support) sürümü bir yıl destek alır; derste sürüm farkı yüzünden sürpriz yaşamamak için sürümü sabitliyoruz.

```bash
docker run -d --name ch \
  --ulimit nofile=262144:262144 \
  -e CLICKHOUSE_PASSWORD=clickhouse \
  -p 8123:8123 -p 9000:9000 \
  clickhouse/clickhouse-server:26.8
```

| Parametre | Ne yapar |
| --- | --- |
| `--ulimit nofile=262144:262144` | ClickHouse çok sayıda dosya açar (her kolon ayrı dosya); bu limit olmadan uyarı verir |
| `CLICKHOUSE_PASSWORD` | `default` kullanıcısının şifresi |
| `8123` | HTTP portu: Play UI, DBeaver, JDBC |
| `9000` | Native TCP portu: `clickhouse-client` |

CSV'leri container'ın içine kopyala. `FROM INFILE` dosyayı client'ın çalıştığı makineden okur; client'ı container içinde çalıştıracağımız için dosyalar da orada olmalı:

```bash
docker cp data ch:/tmp/ev_data
```

Client ile bağlan:

```bash
docker exec -it ch clickhouse-client --password clickhouse
```

İçeride önce sürümü kontrol et:

```sql
SELECT version();
```

İki alternatif bağlantı yolu:

- Tarayıcıda `http://localhost:8123/play` adresi: kullanıcı `default`, şifre `clickhouse`. Kurulum gerektirmez, en kolay yol.
- DBeaver: New Connection → ClickHouse, host `localhost`, port `8123`, kullanıcı `default`, şifre `clickhouse`.

CSV yüklemeyi (Adım 3) `clickhouse-client` içinde yap; Play UI ve DBeaver `FROM INFILE` komutunu çalıştıramaz. Geri kalan sorgular her üçünde de çalışır.

## Adım 2: Veritabanı ve MergeTree tabloları

Ödevin 11 tablosundan raporlar için gereken 5 tanesini kuruyoruz. Kolon adları CSV başlıklarıyla birebir aynı olmalı; `CSVWithNames` formatı kolonları başlık adına göre eşler.

```sql
CREATE DATABASE IF NOT EXISTS ev;

CREATE TABLE ev.networks
(
    network_id UInt16,
    name       LowCardinality(String),
    website    String
)
ENGINE = MergeTree
ORDER BY network_id;

CREATE TABLE ev.stations
(
    station_id    UInt16,
    network_id    UInt16,
    name          String,
    address_line  String,
    city          LowCardinality(String),
    country       LowCardinality(String),
    latitude      Decimal(9, 6),
    longitude     Decimal(9, 6),
    opening_hours String,
    price_per_kwh Decimal(6, 3),
    phone         Nullable(String)
)
ENGINE = MergeTree
ORDER BY station_id;

CREATE TABLE ev.chargers
(
    charger_id     UInt16,
    station_id     UInt16,
    connector_type LowCardinality(String),
    max_power_kw   Decimal(5, 1),
    status         LowCardinality(String)
)
ENGINE = MergeTree
ORDER BY charger_id;

CREATE TABLE ev.charging_sessions
(
    session_id     UInt32,
    user_id        UInt32,
    vehicle_id     UInt32,
    charger_id     UInt32,
    reservation_id Nullable(UInt32),
    start_time     DateTime('Europe/Istanbul'),
    end_time       DateTime('Europe/Istanbul'),
    energy_kwh     Decimal(7, 3),
    price_per_kwh  Decimal(6, 3),
    total_cost     Decimal(10, 2),
    status         LowCardinality(String)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(start_time)
ORDER BY (charger_id, start_time);

CREATE TABLE ev.payments
(
    payment_id            UInt32,
    session_id            UInt32,
    method                LowCardinality(String),
    amount                Decimal(10, 2),
    status                LowCardinality(String),
    transaction_reference Nullable(String),
    paid_at               Nullable(DateTime('Europe/Istanbul'))
)
ENGINE = MergeTree
ORDER BY session_id;
```

PostgreSQL DDL'iyle karşılaştırınca üç fark göze çarpar:

| PostgreSQL'de | ClickHouse'ta | Neden |
| --- | --- | --- |
| `PRIMARY KEY`, `UNIQUE`, `FOREIGN KEY`, `CHECK`, `EXCLUDE` | Yok (tekillik ve FK kontrolü yapılmaz) | ClickHouse veriyi kontrol etmez, hızlı yazar. Veri kalitesi yükleme öncesinde, yani ETL'de sağlanır |
| `INT GENERATED ALWAYS AS IDENTITY` | `UInt32`, ID CSV'den gelir | Otomatik artan ID yok; ID'ler kaynak sistemden gelir |
| Kolon varsayılan olarak NULL olabilir | NULL ancak `Nullable(...)` ile | NULL ek bir gizli kolon demek; sadece gerçekten gereken yerde kullanılır |

`charging_sessions` tablosunda iki karar var. `ORDER BY (charger_id, start_time)` diskteki sıralamayı ve sparse index'i belirler: “bu şarj cihazının geçmişi” sorguları sadece ilgili granule'leri okur. `PARTITION BY toYYYYMM(start_time)` her ayı ayrı bir bölümde tutar; ay filtresi olan sorgular diğer aylara hiç bakmaz.

Tabloları kontrol et:

```sql
SHOW TABLES FROM ev;
```

## Adım 3: CSV'leri yükle ve toplamları doğrula

CSV'deki zamanlar `2026-08-02 21:05:26+03` biçiminde, sonunda saat dilimi ofseti var. ClickHouse'un varsayılan ayrıştırıcısı bu ofseti okuyamaz; o yüzden önce esnek ayrıştırıcıyı açıyoruz. Bu ayar sadece o client oturumu için geçerli:

```sql
SET date_time_input_format = 'best_effort';
```

Sonra beş dosyayı yükle:

```sql
INSERT INTO ev.networks          FROM INFILE '/tmp/ev_data/networks.csv'          FORMAT CSVWithNames;
INSERT INTO ev.stations          FROM INFILE '/tmp/ev_data/stations.csv'          FORMAT CSVWithNames;
INSERT INTO ev.chargers          FROM INFILE '/tmp/ev_data/chargers.csv'          FORMAT CSVWithNames;
INSERT INTO ev.charging_sessions FROM INFILE '/tmp/ev_data/charging_sessions.csv' FORMAT CSVWithNames;
INSERT INTO ev.payments          FROM INFILE '/tmp/ev_data/payments.csv'          FORMAT CSVWithNames;
```

CSV'deki boş alanlar (örneğin başarısız ödemenin `paid_at` değeri) `Nullable` kolonlarda NULL olarak gelir.

Satır sayılarını kontrol et:

```sql
SELECT 'networks' AS t, count() FROM ev.networks
UNION ALL SELECT 'stations', count() FROM ev.stations
UNION ALL SELECT 'chargers', count() FROM ev.chargers
UNION ALL SELECT 'charging_sessions', count() FROM ev.charging_sessions
UNION ALL SELECT 'payments', count() FROM ev.payments;
```

| Tablo | Beklenen satır |
| --- | --- |
| networks | 3 |
| stations | 12 |
| chargers | 36 |
| charging\_sessions | 2234 |
| payments | 2234 |

Aslı bu: Task 4'teki toplamların aynısı çıkmalı.

```sql
SELECT
    count()                                     AS sessions,
    sum(s.energy_kwh)                           AS energy_kwh,
    sum(s.total_cost)                           AS total_cost,
    sumIf(p.amount, p.status = 'Paid')          AS paid_amount
FROM ev.charging_sessions AS s
INNER JOIN ev.payments AS p ON p.session_id = s.session_id;
```

| sessions | energy\_kwh | total\_cost | paid\_amount |
| --- | --- | --- | --- |
| 2234 | 65728.992 | 638720.35 | 600354.03 |

Tek bir sayı bile farklıysa bir sonraki adıma geçme; genellikle sebep yanlış tip ya da yüklenmemiş bir dosyadır.

`sumIf` ClickHouse'un “koşullu toplamıdır”; PostgreSQL'deki `SUM(...) FILTER (WHERE ...)` ile aynı işi yapar. `countIf`, `avgIf` gibi kardeşleri de var.

Son olarak partition'ları ve diskteki parçaları (part) gör:

```sql
SELECT partition, name, rows
FROM system.parts
WHERE database = 'ev' AND table = 'charging_sessions' AND active
ORDER BY partition;
```

Üç partition beklenir: `202608` (726 satır), `202609` (765), `202610` (743). Tek bir INSERT üç aya dağıldığı için her ay kendi part'ını aldı. Bu, slayttaki “her INSERT yeni bir part yazar” cümlesinin canlı hali.

## Adım 4: Geniş (denormalize) tablo

Ödevde raporlar için star schema kurduk: bir fact tablosu ve etrafında dimension'lar. ClickHouse'ta yaygın tercih bir adım daha ileri gitmektir: her şarjı ihtiyaç duyulan bütün bilgilerle tek bir geniş satırda tutmak. Raporlar JOIN yapmadan tek tablo tarar.

Neden? ClickHouse JOIN yapabilir, ama sağ taraftaki tabloyu belleğe alır ve her sorguda bu işi tekrarlar. Kolon tabanlı depolamada fazladan kolon neredeyse bedavadır: `network_name` gibi tekrarlayan bir metin `LowCardinality` ile sözlükle saklanır ve çok iyi sıkışır.

```sql
CREATE TABLE ev.sessions_wide
(
    session_id       UInt32,
    start_time       DateTime('Europe/Istanbul'),
    end_time         DateTime('Europe/Istanbul'),
    session_status   LowCardinality(String),
    was_reserved     UInt8,
    energy_kwh       Decimal(7, 3),
    price_per_kwh    Decimal(6, 3),
    total_cost       Decimal(10, 2),
    duration_minutes Float64,
    connector_type   LowCardinality(String),
    max_power_kw     Decimal(5, 1),
    station_id       UInt16,
    station_name     LowCardinality(String),
    city             LowCardinality(String),
    network_name     LowCardinality(String),
    payment_method   LowCardinality(String),
    payment_status   LowCardinality(String)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(start_time)
ORDER BY (network_name, station_id, start_time);
```

Tabloyu beş tablonun JOIN'iyle doldur:

```sql
INSERT INTO ev.sessions_wide
(
    session_id, start_time, end_time, session_status, was_reserved,
    energy_kwh, price_per_kwh, total_cost, duration_minutes,
    connector_type, max_power_kw,
    station_id, station_name, city, network_name,
    payment_method, payment_status
)
SELECT
    s.session_id,
    s.start_time,
    s.end_time,
    s.status,
    s.reservation_id IS NOT NULL,
    s.energy_kwh,
    s.price_per_kwh,
    s.total_cost,
    dateDiff('second', s.start_time, s.end_time) / 60,
    c.connector_type,
    c.max_power_kw,
    st.station_id,
    st.name,
    st.city,
    n.name,
    p.method,
    p.status
FROM ev.charging_sessions AS s
INNER JOIN ev.chargers AS c  ON c.charger_id  = s.charger_id
INNER JOIN ev.stations AS st ON st.station_id = c.station_id
INNER JOIN ev.networks AS n  ON n.network_id  = st.network_id
LEFT JOIN  ev.payments AS p  ON p.session_id  = s.session_id;
```

Dikkat edilecek üç nokta:

- `INSERT ... SELECT` kolonları ada göre değil **sıraya göre** eşler. Bu yüzden INSERT'te kolon listesini açıkça yazıyoruz.
- `duration_minutes` saniye farkından hesaplanıyor ve yuvarlanmıyor. Ödevin DWH'ı süreyi önce dakikaya yuvarladığı için Adım 5'te CHAdeMO ortalaması 0.1 dakika farklı çıkar; bu beklenen bir fark.
- ClickHouse'ta `LEFT JOIN` eşleşme bulamazsa NULL değil, kolonun varsayılan değerini (boş metin, 0) yazar. Bu veride her şarjın bir ödemesi var, o yüzden sorun çıkmaz.

Kontrol et:

```sql
SELECT count(), sum(energy_kwh), sumIf(total_cost, payment_status = 'Paid')
FROM ev.sessions_wide;
```

Beklenen: `2234`, `65728.992`, `600354.03`.

Bu tablo SCD Type 2 değildir: istasyon adını yükleme anındaki haliyle kopyalar. Bu veride istasyon değişikliği olmadığı için sonuç aynıdır. Gerçek bir sistemde ise satır INSERT anında yazılır ve o andaki istasyon bilgisini taşır; bu da point-in-time doğruluğunu kendiliğinden sağlar.

## Adım 5: Ödevin 6 raporu ve beklenen sonuçlar

Ödevin Task 7'deki altı analitik sorusunu bu kez tek tabloda, JOIN olmadan yazıyoruz. Her sorgunun altında PostgreSQL'den hesaplanmış beklenen sonuç var. 

PostgreSQL'den ClickHouse'a geçerken kullanacağımız karşılıklar:

| PostgreSQL | ClickHouse |
| --- | --- |
| `COUNT(*)` | `count()` |
| `SUM(x) FILTER (WHERE c)` | `sumIf(x, c)` |
| `COUNT(*) FILTER (WHERE c)` | `countIf(c)` |
| `COUNT(DISTINCT x)` | `uniqExact(x)` (tam), `uniq(x)` (yaklaşık, daha hızlı) |
| `EXTRACT(HOUR FROM t AT TIME ZONE 'Europe/Istanbul')` | `toHour(t)` (saat dilimi kolonun tipinde) |
| `date_trunc('month', t)` | `toStartOfMonth(t)` |
| SELECT'teki alias aynı SELECT'te kullanılamaz | Kullanılabilir: `round(sessions / days, 1)` |

### a) Network ve ay bazında şarj, enerji ve gelir

```sql
SELECT
    toStartOfMonth(start_time)              AS month,
    network_name,
    count()                                 AS sessions,
    sum(energy_kwh)                         AS energy_kwh,
    sumIf(total_cost, payment_status = 'Paid') AS revenue
FROM ev.sessions_wide
GROUP BY month, network_name
ORDER BY month, network_name;
```

| month | network\_name | sessions | energy\_kwh | revenue |
| --- | --- | --- | --- | --- |
| 2026-08-01 | ChargeHub | 270 | 7659.974 | 72066.24 |
| 2026-08-01 | GreenPlug | 207 | 5882.630 | 46012.94 |
| 2026-08-01 | VoltWay | 249 | 7470.378 | 71770.87 |
| 2026-09-01 | ChargeHub | 258 | 7235.470 | 71071.50 |
| 2026-09-01 | GreenPlug | 224 | 6493.596 | 51912.69 |
| 2026-09-01 | VoltWay | 283 | 8811.700 | 84655.52 |
| 2026-10-01 | ChargeHub | 255 | 7175.024 | 69110.01 |
| 2026-10-01 | GreenPlug | 214 | 6682.030 | 52519.90 |
| 2026-10-01 | VoltWay | 274 | 8318.190 | 81234.36 |

### b) En yoğun 5 saat

```sql
SELECT
    toHour(start_time)                              AS hour,
    count()                                         AS sessions,
    round(100 * count() / sum(count()) OVER (), 1)  AS share_pct
FROM ev.sessions_wide
GROUP BY hour
ORDER BY sessions DESC, hour
LIMIT 5;
```

| hour | sessions | share\_pct |
| --- | --- | --- |
| 12 | 108 | 4.8 |
| 18 | 105 | 4.7 |
| 5 | 104 | 4.7 |
| 13 | 104 | 4.7 |
| 20 | 104 | 4.7 |

`start_time` kolonu `DateTime('Europe/Istanbul')` olduğu için `toHour` doğrudan Türkiye saatini verir; ödevdeki `AT TIME ZONE` dönüşümüne gerek kalmaz. ClickHouse'ta `/` her zaman ondalıklı bölme yapar, PostgreSQL'deki gibi `100.0` yazmaya gerek yok.

### c) Konnektör tipine göre süre, enerji ve ortalama güç

```sql
SELECT
    connector_type,
    count()                                   AS sessions,
    round(avg(duration_minutes), 1)           AS avg_duration_min,
    round(avg(energy_kwh), 2)                 AS avg_energy_kwh,
    round(toFloat64(sum(energy_kwh)) / (sum(duration_minutes) / 60), 1) AS avg_power_kw
FROM ev.sessions_wide
GROUP BY connector_type
ORDER BY avg_duration_min DESC;
```

| connector\_type | sessions | avg\_duration\_min | avg\_energy\_kwh | avg\_power\_kw |
| --- | --- | --- | --- | --- |
| Type 2 | 727 | 163.6 | 21.85 | 8.0 |
| CCS | 1233 | 38.0 | 36.18 | 57.1 |
| CHAdeMO | 274 | 34.2 | 19.12 | 33.6 |

`toFloat64(...)` şart: `Decimal` bir toplamı `Float64` bir değere bölmek ClickHouse'ta hata verir. Ödevin DWH sonucunda CHAdeMO süresi 33.5 çıkar, çünkü orada süre önce tam dakikaya yuvarlanır. Biz yuvarlamadık; 34.2 doğru.

### d) Gelire göre ilk 5 istasyon

```sql
SELECT
    station_name,
    city,
    network_name,
    count()                                    AS sessions,
    sumIf(total_cost, payment_status = 'Paid') AS revenue
FROM ev.sessions_wide
GROUP BY station_id, station_name, city, network_name
ORDER BY revenue DESC
LIMIT 5;
```

| station\_name | sessions | revenue |
| --- | --- | --- |
| ChargeHub Esenboga | 205 | 69697.58 |
| ChargeHub Afyon Highway | 254 | 69221.71 |
| VoltWay Bolu Highway | 194 | 65710.78 |
| VoltWay Kadikoy | 204 | 61568.20 |
| VoltWay Nilufer | 209 | 59238.78 |

Afyon'da daha çok şarj var ama Esenboga daha çok kazanıyor: sıralama satır sayısına değil gelire göre.

### e) Hafta içi ve hafta sonu

```sql
SELECT
    if(toDayOfWeek(start_time) IN (6, 7), 'Weekend', 'Weekday') AS day_type,
    count()                          AS sessions,
    uniqExact(toDate(start_time))    AS days,
    round(sessions / days, 1)        AS sessions_per_day,
    round(avg(energy_kwh), 2)        AS avg_energy_kwh
FROM ev.sessions_wide
GROUP BY day_type
ORDER BY day_type;
```

| day\_type | sessions | days | sessions\_per\_day | avg\_energy\_kwh |
| --- | --- | --- | --- | --- |
| Weekday | 1580 | 65 | 24.3 | 29.13 |
| Weekend | 654 | 27 | 24.2 | 30.12 |

`toDayOfWeek` Pazartesi = 1, Pazar = 7 döndürür. Günlük ortalama neredeyse aynı; ham şarj sayısına bakıp “hafta içi çok daha yoğun” demek yanıltıcı olurdu.

### f) Ödeme yöntemine göre başarısızlık oranı

```sql
SELECT
    payment_method,
    count()                              AS payments,
    countIf(payment_status = 'Failed')   AS failed,
    round(100 * failed / payments, 1)    AS failure_rate_pct
FROM ev.sessions_wide
GROUP BY payment_method
ORDER BY failure_rate_pct DESC;
```

| payment\_method | payments | failed | failure\_rate\_pct |
| --- | --- | --- | --- |
| Mobile Wallet | 738 | 72 | 9.8 |
| Debit Card | 733 | 44 | 6.0 |
| Credit Card | 763 | 10 | 1.3 |

## Adım 6: 10 milyon satırla hız ve sıkıştırma testi

2234 satırda her veritabanı hızlıdır. ClickHouse'un farkı ancak büyük veride görünür; bu yüzden `numbers()` table function'ı ile 10 milyon sentetik şarj üretiyoruz. Gerçek veri değil, ama dağılımı makul.

```sql
CREATE TABLE ev.sessions_big
(
    session_id     UInt32,
    start_time     DateTime('Europe/Istanbul'),
    station_id     UInt16,
    network_name   LowCardinality(String),
    connector_type LowCardinality(String),
    energy_kwh     Float64,
    total_cost     Float64,
    payment_status LowCardinality(String)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(start_time)
ORDER BY (network_name, station_id, start_time);

INSERT INTO ev.sessions_big
SELECT
    number + 1                                                           AS session_id,
    toDateTime('2026-01-01 00:00:00', 'Europe/Istanbul') + rand(1) % (365 * 86400) AS start_time,
    1 + rand(2) % 12                                                     AS station_id,
    ['VoltWay', 'ChargeHub', 'GreenPlug'][1 + rand(3) % 3]               AS network_name,
    ['Type 2', 'CCS', 'CHAdeMO'][1 + rand(4) % 3]                        AS connector_type,
    round(5 + (rand(5) % 6000) / 100, 3)                                 AS energy_kwh,
    round(energy_kwh * 10, 2)                                            AS total_cost,
    if(rand(6) % 100 < 6, 'Failed', 'Paid')                              AS payment_status
FROM numbers(10000000);
```

Kod hakkında üç not:

- `numbers(10000000)` 0'dan 9.999.999'a kadar sayı üreten bir table function. Tablo oluşturmadan veri üretmenin en hızlı yolu.
- `rand(1)`, `rand(2)` gibi farklı argümanlar her kolonun ayrı rastgele sayı almasını sağlar. Aynı argümanı kullanırsan ClickHouse ifadeyi bir kez hesaplar ve kolonlar birbirine bağlı çıkar.
- Para kolonlarını burada hız için `Float64` yaptık. Gerçek tabloda para her zaman `Decimal` olmalı; ödevdeki FLOAT tartışmasını hatırla.

### Hız

Raporu 10 milyon satırda çalıştır ve client'ın en alttaki satırına bak:

```sql
SELECT
    toStartOfMonth(start_time)                        AS month,
    network_name,
    count()                                           AS sessions,
    round(sum(energy_kwh))                            AS energy_kwh,
    round(sumIf(total_cost, payment_status = 'Paid')) AS revenue
FROM ev.sessions_big
GROUP BY month, network_name
ORDER BY month, network_name;
```

Client şuna benzer bir satır yazar: `36 rows in set. Elapsed: 0.0xx sec. Processed 10.00 million rows, ...`. Süre makineye göre değişir; dizüstü bir bilgisayarda bile genellikle saniyenin altındadır. 

### Az okuma

Sadece bir kolon isteyen sorguyla bütün kolonları isteyen sorguyu karşılaştır:

```sql
SELECT sum(energy_kwh) FROM ev.sessions_big;

SELECT * FROM ev.sessions_big FORMAT Null;
```

İlkinde `Processed` satırı yaklaşık 80 MB okunduğunu gösterir (10 milyon × 8 bayt, tek kolon). İkincisinde okunan bayt birkaç katına çıkar. `FORMAT Null` sonucu ekrana basmaz, sadece okuma maliyetini ölçmeye yarar.

### Sparse index

ORDER BY'ın ilk iki kolonuyla filtrele ve ClickHouse'un kaç granule atladığını gör:

```sql
EXPLAIN indexes = 1
SELECT count()
FROM ev.sessions_big
WHERE network_name = 'VoltWay' AND station_id = 1;
```

Çıktıdaki `PrimaryKey` bölümünde `Granules: X/Y` satırına bak. Y toplam granule sayısı, X okunacak olan. X, Y'nin çok küçük bir kısmıdır; slayt 8'deki sarı blok budur. Aynı filtreyi ORDER BY'da olmayan bir kolonla, örneğin `connector_type = 'CCS'` ile dene: hiçbir granule atlanmaz.

### Sıkıştırma

```sql
SELECT
    name,
    type,
    formatReadableSize(data_compressed_bytes)   AS compressed,
    formatReadableSize(data_uncompressed_bytes) AS uncompressed,
    round(data_uncompressed_bytes / data_compressed_bytes, 1) AS ratio
FROM system.columns
WHERE database = 'ev' AND table = 'sessions_big'
ORDER BY data_compressed_bytes DESC;
```

Beklenen tablo: `network_name`, `connector_type` ve `payment_status` çok yüksek oranla sıkışır, çünkü `LowCardinality` ve sıralı dururlar. `energy_kwh` ve `start_time` gibi rastgele dağılmış sayılar daha az sıkışır. Kesin oranlar makineye ve arka plandaki merge'lerin durumuna göre değişir.

Tablonun diskteki toplam boyutu:

```sql
SELECT formatReadableSize(sum(bytes_on_disk)) AS on_disk
FROM system.parts
WHERE database = 'ev' AND table = 'sessions_big' AND active;
```

İstersen aynı 10 milyon satırı PostgreSQL'de `generate_series` ile üretip aynı raporu çalıştırmayı ödev olarak verebilirsin; süre ve disk farkı tartışmayı kendiliğinden başlatır.

## Bonus A: Materialized view ile INSERT anında özet

Dashboard her açıldığında milyonlarca satırı yeniden toplamak yerine, özeti veri gelirken hazırlayacağız. ClickHouse'ta materialized view bir trigger gibi çalışır: kaynak tabloya her INSERT'te sadece yeni gelen satırları alır, dönüştürür ve hedef tabloya yazar. PostgreSQL'deki `REFRESH MATERIALIZED VIEW` gibi baştan hesaplamaz.

Önce hedef tablo. `SummingMergeTree`, ORDER BY anahtarı aynı olan satırların sayısal kolonlarını merge sırasında toplar:

```sql
CREATE TABLE ev.daily_network_stats
(
    day          Date,
    network_name LowCardinality(String),
    sessions     UInt64,
    energy_kwh   Decimal(38, 3),
    paid_revenue Decimal(38, 2)
)
ENGINE = SummingMergeTree
ORDER BY (day, network_name);
```

`Decimal(38, ...)` seçmemizin sebebi: `sum()` bir Decimal kolonu topladığında sonucu 38 basamaklı Decimal olarak döndürür. Tipler eşleşince dönüşüm gerekmez.

Sonra materialized view. `TO` ile sonucun nereye yazılacağını söylüyoruz:

```sql
CREATE MATERIALIZED VIEW ev.daily_network_stats_mv
TO ev.daily_network_stats
AS
SELECT
    toDate(start_time)                          AS day,
    network_name,
    count()                                     AS sessions,
    sum(energy_kwh)                             AS energy_kwh,
    sumIf(total_cost, payment_status = 'Paid')  AS paid_revenue
FROM ev.sessions_wide
GROUP BY day, network_name;
```

Materialized view sadece oluşturulduktan **sonra** gelen satırları görür. `sessions_wide` içindeki 2234 satır için hedef tabloyu bir kez elle dolduruyoruz (backfill):

```sql
INSERT INTO ev.daily_network_stats
SELECT
    toDate(start_time)                          AS day,
    network_name,
    count()                                     AS sessions,
    sum(energy_kwh)                             AS energy_kwh,
    sumIf(total_cost, payment_status = 'Paid')  AS paid_revenue
FROM ev.sessions_wide
GROUP BY day, network_name;
```

Backfill'i view'ı oluşturduktan sonra ve araya başka INSERT girmeden yap. Aksi halde bazı satırlar iki kez sayılır ya da hiç sayılmaz.

Kontrol: ödevin son günü

```sql
SELECT network_name, sum(sessions) AS sessions, sum(energy_kwh) AS energy_kwh, sum(paid_revenue) AS paid_revenue
FROM ev.daily_network_stats
WHERE day = '2026-10-31'
GROUP BY network_name
ORDER BY network_name;
```

| network\_name | sessions | energy\_kwh | paid\_revenue |
| --- | --- | --- | --- |
| ChargeHub | 6 | 134.165 | 813.77 |
| GreenPlug | 7 | 226.844 | 1865.61 |
| VoltWay | 10 | 240.327 | 2091.32 |

### Trigger'ı canlı gör

Ödevin Task 6 demosundaki şarjı (VoltWay Kadikoy, yeni fiyat 11.400) `sessions_wide` tablosuna ekle:

```sql
INSERT INTO ev.sessions_wide
(
    session_id, start_time, end_time, session_status, was_reserved,
    energy_kwh, price_per_kwh, total_cost, duration_minutes,
    connector_type, max_power_kw,
    station_id, station_name, city, network_name,
    payment_method, payment_status
)
VALUES
(2235, '2026-11-01 10:00:00', '2026-11-01 10:30:00', 'Completed', 0,
 20.000, 11.400, 228.00, 30,
 'CCS', 120.0,
 1, 'VoltWay Kadikoy', 'Istanbul', 'VoltWay',
 'Credit Card', 'Paid');
```

Özet tabloya hiç dokunmadık ama yeni gün orada:

```sql
SELECT * FROM ev.daily_network_stats WHERE day = '2026-11-01';
```

Beklenen: `2026-11-01 | VoltWay | 1 | 20.000 | 228.00`.

### SummingMergeTree'nin asıl davranışı

Aynı gün ve network için ikinci bir şarj ekle:

```sql
INSERT INTO ev.sessions_wide
(
    session_id, start_time, end_time, session_status, was_reserved,
    energy_kwh, price_per_kwh, total_cost, duration_minutes,
    connector_type, max_power_kw,
    station_id, station_name, city, network_name,
    payment_method, payment_status
)
VALUES
(2236, '2026-11-01 14:00:00', '2026-11-01 14:25:00', 'Completed', 0,
 15.000, 11.400, 171.00, 25,
 'CCS', 120.0,
 1, 'VoltWay Kadikoy', 'Istanbul', 'VoltWay',
 'Mobile Wallet', 'Paid');

SELECT * FROM ev.daily_network_stats WHERE day = '2026-11-01';
```

Bu kez **iki** satır görürsün: her INSERT kendi part'ını yazdı ve henüz birleşmediler. Birleştirmeyi elle tetikle:

```sql
OPTIMIZE TABLE ev.daily_network_stats FINAL;

SELECT * FROM ev.daily_network_stats WHERE day = '2026-11-01';
```

Şimdi tek satır: `2026-11-01 | VoltWay | 2 | 35.000 | 399.00`.

Dersin ana fikri bu: merge'in ne zaman olacağını bilemezsin, o yüzden özet tablodan okurken her zaman `sum()` ve `GROUP BY` kullan. Yukarıdaki 31 Ekim sorgusu bu yüzden `sum(sessions)` yazıyor. `OPTIMIZE ... FINAL` derste göstermek için var; üretimde rutin olarak çalıştırılmaz.

Bu iki demo satırından sonra Adım 5'teki sorguları tekrar çalıştırırsan Kasım satırları da görünür ve toplamlar beklenen tablolardan sapar.

## Bonus B: postgresql() ile ödevdeki PostgreSQL'i okumak

ClickHouse, PostgreSQL tablolarını kopyalamadan, sorgu anında okuyabilir. Bu bölüm için ödevdeki PostgreSQL container'ı (`dm_postgresql`) çalışıyor olmalı.

İki container birbirini adıyla görebilsin diye ortak bir Docker network kur:

```bash
docker network create ev-net
docker network connect ev-net dm_postgresql
docker network connect ev-net ch
```

ClickHouse client'ında:

```sql
SELECT count() AS sessions, sum(energykwh) AS energy_kwh
FROM postgresql('dm_postgresql:5432', 'postgres', 'chargingsession', 'postgres', 'postgres', 'ev');
```

Parametre sırası: `host:port`, veritabanı, tablo, kullanıcı, şifre, şema. Tablo ve kolon adları küçük harf: ödevin DDL'inde `ChargingSession` ve `EnergyKwh` tırnaksız yazıldığı için PostgreSQL bunları `chargingsession` ve `energykwh` olarak saklar.

| PostgreSQL'de Task 6 demosunu çalıştırdın mı? | Beklenen `sessions` | Beklenen `energy_kwh` |
| --- | --- | --- |
| Hayır | 2234 | 65728.992 |
| Evet (20 kWh'lik demo şarjı eklendi) | 2235 | 65748.992 |

Aynı sorguda iki veritabanını yan yana koyabilirsin; bu, ETL sonrası bir reconciliation kontrolüdür:

```sql
SELECT
    (SELECT count() FROM ev.charging_sessions) AS clickhouse_sessions,
    (SELECT count() FROM postgresql('dm_postgresql:5432', 'postgres', 'chargingsession',
                                    'postgres', 'postgres', 'ev'))   AS postgres_sessions;
```

Veriyi CSV yerine doğrudan PostgreSQL'den yüklemek de mümkün: `INSERT INTO ev.charging_sessions SELECT ... FROM postgresql(...)`. Kolon adları farklı olduğu için SELECT'te her kolonu `AS` ile adlandırmak yetmez; Adım 4'teki gibi INSERT ... SELECT kolonları sıraya göre eşler, o yüzden SELECT'teki kolonları hedef tablonun sırasıyla yazman gerekir.

`postgresql()` her sorguda PostgreSQL'e gider; sürekli senkronizasyon için uygun değildir. Üretimde bunun yerine CDC (Change Data Capture) kullanılır; slayt 14'teki PeerDB bu işi yapar.

PostgreSQL container'da değil de doğrudan bilgisayarında çalışıyorsa network adımlarını atla ve host olarak `host.docker.internal:5432` yaz (Docker Desktop'ta çalışır; Linux'ta container'ı `--add-host=host.docker.internal:host-gateway` ile başlatman gerekir).

## Sık hatalar ve temizlik

Derste en sık karşılaşılacak hatalar ve çözümleri:

| Hata mesajı veya belirti | Sebep | Çözüm |
| --- | --- | --- |
| `Cannot parse input` / `Cannot parse datetime` (CSV yüklerken) | `+03` ofsetli zaman varsayılan ayrıştırıcıyla okunamaz | Aynı client oturumunda `SET date_time_input_format = 'best_effort';` çalıştır, sonra INSERT'i tekrarla |
| `No such column` / CSV kolonları eşleşmiyor | Tablodaki kolon adı CSV başlığından farklı | Kolon adlarını CSV'nin ilk satırıyla birebir aynı yap |
| `FROM INFILE` Play UI veya DBeaver'da çalışmıyor | `FROM INFILE` sadece `clickhouse-client` özelliği | Yüklemeyi `docker exec -it ch clickhouse-client ...` içinde yap |
| `File not found` (INFILE) | CSV'ler container'a kopyalanmamış | `docker cp data ch:/tmp/ev_data` |
| `Illegal types Decimal... and Float64 of arguments of function divide` | Decimal ile Float arasında aritmetik tanımlı değil | Decimal tarafı `toFloat64(...)` ile çevir |
| `Authentication failed` | Şifre verilmemiş | `--password clickhouse` ekle; Play UI'da kullanıcı `default` |
| Materialized view eski veriyi göstermiyor | View sadece oluşturulduktan sonraki INSERT'leri görür | Backfill INSERT'ini çalıştır |
| Özet tabloda aynı anahtar için birden fazla satır | Arka plan merge'ü henüz olmadı | Okurken her zaman `sum()` ve `GROUP BY` kullan |
| `postgresql()`: `Connection refused` veya host bulunamadı | Container'lar aynı Docker network'te değil | Bonus B'deki `docker network connect` komutları |
| Adım 5 sonuçlarında Kasım satırı var | Bonus A'daki demo şarjları eklendi | Beklenen; Adım 5'i Bonus A'dan önce çalıştır |

### Temizlik

Ders bitince ClickHouse tarafını tamamen kaldır. PostgreSQL container'ına dokunulmaz:

```sql
DROP DATABASE IF EXISTS ev;
```

```bash
docker network disconnect ev-net dm_postgresql
docker network disconnect ev-net ch
docker network rm ev-net
docker stop ch && docker rm ch
```

Volume tanımlamadığımız için `docker rm ch` ile ClickHouse'un bütün verisi de silinir. Dersi tekrar yapacaksan Adım 1'den başlaman yeterli.
