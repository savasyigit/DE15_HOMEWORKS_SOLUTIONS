# Answer, Task 6: ETL with SQL

Source: schema `ev`. Target: schema `ev_dwh`. Same database.

| Table | Load strategy |
|-------|---------------|
| `Dim_Date`, `Dim_Hour` | filled once (`ON CONFLICT DO NOTHING`) |
| `Dim_Charger`, `Dim_User`, `Dim_Vehicle`, `Dim_Session_Profile` | Type 1: emptied and reloaded |
| `Dim_Station` | **Type 2: incremental**, never emptied, because its rows hold the history |
| `Fact_Charging_Session` | emptied and reloaded; the station SK is looked up **as of the session start** |

Run sections 1 to 5 in order. Section 6 checks the result. Section 7 demonstrates SCD Type 2.

## 1. Empty the Type 1 dimensions and the fact

```sql
TRUNCATE ev_dwh.Fact_Charging_Session,
         ev_dwh.Dim_Charger, ev_dwh.Dim_User, ev_dwh.Dim_Vehicle, ev_dwh.Dim_Session_Profile
RESTART IDENTITY;
```

## 2. Static dimensions

```sql
INSERT INTO ev_dwh.Dim_Date (DateKey, FullDate, DayOfWeek, DayName, DayOfMonth, MonthNumber, MonthName, Quarter, Year, IsWeekend)
SELECT
    to_char(datum, 'YYYYMMDD')::INT,
    datum,
    extract(isodow FROM datum)::INT,
    to_char(datum, 'FMDay'),
    extract(day FROM datum)::INT,
    extract(month FROM datum)::INT,
    to_char(datum, 'FMMonth'),
    extract(quarter FROM datum)::INT,
    extract(year FROM datum)::INT,
    extract(isodow FROM datum) IN (6, 7)
FROM (
    SELECT d::DATE AS datum
    FROM generate_series('2020-01-01'::DATE, '2030-12-31'::DATE, INTERVAL '1 day') AS d
) AS days
ON CONFLICT (DateKey) DO NOTHING;

INSERT INTO ev_dwh.Dim_Hour (HourKey, HourLabel, DayPart)
SELECT
    h,
    lpad(h::text, 2, '0') || ':00',
    CASE WHEN h < 6 THEN 'Night' WHEN h < 12 THEN 'Morning' WHEN h < 18 THEN 'Afternoon' ELSE 'Evening' END
FROM generate_series(0, 23) AS h
ON CONFLICT (HourKey) DO NOTHING;
```

## 3. Type 1 dimensions

```sql
INSERT INTO ev_dwh.Dim_Charger (ChargerNK, ConnectorType, MaxPowerKw, PowerClass)
SELECT ChargerID, ConnectorType, MaxPowerKw,
       CASE WHEN ConnectorType = 'Type 2' THEN 'AC' ELSE 'DC Fast' END
FROM ev.Charger;

INSERT INTO ev_dwh.Dim_User (UserNK, FullName, Email, RegisteredDate)
SELECT UserID, FullName, Email, (CreatedAt AT TIME ZONE 'Europe/Istanbul')::DATE
FROM ev.AppUser;

INSERT INTO ev_dwh.Dim_Vehicle (VehicleNK, Make, Model, ModelYear, BatteryKwh)
SELECT VehicleID, Make, Model, ModelYear, BatteryKwh
FROM ev.Vehicle;

INSERT INTO ev_dwh.Dim_Session_Profile (SessionStatus, PaymentStatus, PaymentMethod, WasReserved)
SELECT DISTINCT cs.Status, p.Status, p.Method, cs.ReservationID IS NOT NULL
FROM ev.ChargingSession cs
JOIN ev.Payment p ON p.SessionID = cs.SessionID
WHERE cs.EndTime IS NOT NULL;
```

## 4. SCD Type 2: `Dim_Station`

Two steps.

1. **Close the current version** of every station whose attributes changed in the source.
2. **Insert a new current version** for every station that has no current version: new stations, and the stations closed in step 1.

The new version is valid from `Station.UpdatedAt`, the moment the source row changed. The very first version of a station is valid from `2000-01-01`, a date before any data, so the sessions from before the warehouse existed find it too.

```sql
-- 4a. close changed versions
UPDATE ev_dwh.Dim_Station d
SET ValidTo = s.UpdatedAt,
    IsCurrent = FALSE
FROM ev.Station s
JOIN ev.Network n ON n.NetworkID = s.NetworkID
WHERE d.StationNK = s.StationID
  AND d.IsCurrent
  AND (d.StationName, d.City, d.Country, d.NetworkName, d.OpeningHours, d.PricePerKwh)
      IS DISTINCT FROM (s.Name, s.City, s.Country, n.Name, s.OpeningHours, s.PricePerKwh);

-- 4b. insert new current versions
INSERT INTO ev_dwh.Dim_Station (StationNK, StationName, City, Country, NetworkName, OpeningHours, PricePerKwh,
                                ValidFrom, ValidTo, IsCurrent)
SELECT
    s.StationID, s.Name, s.City, s.Country, n.Name, s.OpeningHours, s.PricePerKwh,
    CASE WHEN EXISTS (SELECT 1 FROM ev_dwh.Dim_Station d WHERE d.StationNK = s.StationID)
         THEN s.UpdatedAt                       -- a new version of a known station
         ELSE TIMESTAMPTZ '2000-01-01'          -- the first version of a new station
    END,
    TIMESTAMPTZ '9999-12-31',
    TRUE
FROM ev.Station s
JOIN ev.Network n ON n.NetworkID = s.NetworkID
WHERE NOT EXISTS (
    SELECT 1 FROM ev_dwh.Dim_Station d
    WHERE d.StationNK = s.StationID AND d.IsCurrent
);
```

## 5. Fact

The station join is a **point-in-time lookup**. It picks the version whose validity period contains the session's start time. All other dimensions are joined on their natural key.

The date and the hour of a session are taken in **Turkey time** (`AT TIME ZONE 'Europe/Istanbul'`). Without it they would depend on the time zone setting of whoever runs the load, and the "busiest hours" report would differ from one computer to another.

```sql
INSERT INTO ev_dwh.Fact_Charging_Session (
    SessionID, StartDateKey, StartHourKey, StationSK, ChargerSK, UserSK, VehicleSK, SessionProfileSK,
    EnergyKwh, DurationMinutes, PricePerKwh, TotalCost
)
SELECT
    cs.SessionID,
    to_char(cs.StartTime AT TIME ZONE 'Europe/Istanbul', 'YYYYMMDD')::INT,
    extract(hour FROM cs.StartTime AT TIME ZONE 'Europe/Istanbul')::INT,
    ds.StationSK,
    dc.ChargerSK,
    du.UserSK,
    dv.VehicleSK,
    dsp.SessionProfileSK,
    cs.EnergyKwh,
    ROUND(extract(epoch FROM cs.EndTime - cs.StartTime) / 60, 1),
    cs.PricePerKwh,
    cs.TotalCost
FROM ev.ChargingSession cs
JOIN ev.Charger c ON c.ChargerID = cs.ChargerID
JOIN ev.Payment p ON p.SessionID = cs.SessionID
JOIN ev_dwh.Dim_Station ds
  ON ds.StationNK = c.StationID
 AND cs.StartTime >= ds.ValidFrom
 AND cs.StartTime <  ds.ValidTo
JOIN ev_dwh.Dim_Charger dc ON dc.ChargerNK = cs.ChargerID
JOIN ev_dwh.Dim_User du ON du.UserNK = cs.UserID
JOIN ev_dwh.Dim_Vehicle dv ON dv.VehicleNK = cs.VehicleID
JOIN ev_dwh.Dim_Session_Profile dsp
  ON dsp.SessionStatus = cs.Status
 AND dsp.PaymentStatus = p.Status
 AND dsp.PaymentMethod = p.Method
 AND dsp.WasReserved = (cs.ReservationID IS NOT NULL)
WHERE cs.EndTime IS NOT NULL;      -- grain: finished sessions only
```

## 6. Reconciliation

Every row must show `ok = true`:

```sql
WITH src AS (
    SELECT COUNT(*) AS sessions, SUM(EnergyKwh) AS energy, SUM(TotalCost) AS cost
    FROM ev.ChargingSession WHERE EndTime IS NOT NULL
),
dwh AS (
    SELECT COUNT(*) AS sessions, SUM(EnergyKwh) AS energy, SUM(TotalCost) AS cost
    FROM ev_dwh.Fact_Charging_Session
)
SELECT 'sessions' AS check_name, src.sessions::NUMERIC AS source, dwh.sessions::NUMERIC AS dwh, src.sessions = dwh.sessions AS ok FROM src, dwh
UNION ALL
SELECT 'energy kWh', src.energy, dwh.energy, src.energy = dwh.energy FROM src, dwh
UNION ALL
SELECT 'cost', src.cost, dwh.cost, src.cost = dwh.cost FROM src, dwh
UNION ALL
-- the price on each fact row must equal the price of the station version it points to
SELECT 'price matches station version',
       COUNT(*) FILTER (WHERE f.PricePerKwh <> ds.PricePerKwh), 0,
       COUNT(*) FILTER (WHERE f.PricePerKwh <> ds.PricePerKwh) = 0
FROM ev_dwh.Fact_Charging_Session f
JOIN ev_dwh.Dim_Station ds ON ds.StationSK = f.StationSK;
```
```text
          check_name           |  source   |    dwh    | ok
-------------------------------+-----------+-----------+----
 sessions                      |      2234 |      2234 | t
 energy kWh                    | 65728.992 | 65728.992 | t
 cost                          | 638720.35 | 638720.35 | t
 price matches station version |         0 |         0 | t
```

## 7. SCD Type 2 demonstration

**Step 1 and 2:** the change and the new session that the homework gives.

`UpdatedAt` is the moment of the change: 1 November 2026, 09:00. The new session starts one hour later, so it is billed with the new price.

```sql
UPDATE ev.Station
SET PricePerKwh = 11.400,
    UpdatedAt = TIMESTAMPTZ '2026-11-01 09:00+03'
WHERE StationID = 1;

WITH new_session AS (
    INSERT INTO ev.ChargingSession (UserID, VehicleID, ChargerID, StartTime, EndTime,
                                    EnergyKwh, PricePerKwh, TotalCost, Status)
    SELECT 1, 1, 2,
           TIMESTAMPTZ '2026-11-01 10:00+03', TIMESTAMPTZ '2026-11-01 10:30+03',
           20.000, s.PricePerKwh, ROUND(20.000 * s.PricePerKwh, 2), 'Completed'
    FROM ev.Station s
    WHERE s.StationID = 1
    RETURNING SessionID, TotalCost, EndTime
)
INSERT INTO ev.Payment (SessionID, Method, Amount, Status, TransactionReference, PaidAt)
SELECT SessionID, 'Credit Card', TotalCost, 'Paid', 'tx_scd2_demo', EndTime
FROM new_session;
```

**Step 3:** run sections 1 to 5 again.

```sql
TRUNCATE ev_dwh.Fact_Charging_Session,
         ev_dwh.Dim_Charger, ev_dwh.Dim_User, ev_dwh.Dim_Vehicle, ev_dwh.Dim_Session_Profile
RESTART IDENTITY;

INSERT INTO ev_dwh.Dim_Date (DateKey, FullDate, DayOfWeek, DayName, DayOfMonth, MonthNumber, MonthName, Quarter, Year, IsWeekend)
SELECT
    to_char(datum, 'YYYYMMDD')::INT,
    datum,
    extract(isodow FROM datum)::INT,
    to_char(datum, 'FMDay'),
    extract(day FROM datum)::INT,
    extract(month FROM datum)::INT,
    to_char(datum, 'FMMonth'),
    extract(quarter FROM datum)::INT,
    extract(year FROM datum)::INT,
    extract(isodow FROM datum) IN (6, 7)
FROM (
    SELECT d::DATE AS datum
    FROM generate_series('2020-01-01'::DATE, '2030-12-31'::DATE, INTERVAL '1 day') AS d
) AS days
ON CONFLICT (DateKey) DO NOTHING;

INSERT INTO ev_dwh.Dim_Hour (HourKey, HourLabel, DayPart)
SELECT
    h,
    lpad(h::text, 2, '0') || ':00',
    CASE WHEN h < 6 THEN 'Night' WHEN h < 12 THEN 'Morning' WHEN h < 18 THEN 'Afternoon' ELSE 'Evening' END
FROM generate_series(0, 23) AS h
ON CONFLICT (HourKey) DO NOTHING;

INSERT INTO ev_dwh.Dim_Charger (ChargerNK, ConnectorType, MaxPowerKw, PowerClass)
SELECT ChargerID, ConnectorType, MaxPowerKw,
       CASE WHEN ConnectorType = 'Type 2' THEN 'AC' ELSE 'DC Fast' END
FROM ev.Charger;

INSERT INTO ev_dwh.Dim_User (UserNK, FullName, Email, RegisteredDate)
SELECT UserID, FullName, Email, (CreatedAt AT TIME ZONE 'Europe/Istanbul')::DATE
FROM ev.AppUser;

INSERT INTO ev_dwh.Dim_Vehicle (VehicleNK, Make, Model, ModelYear, BatteryKwh)
SELECT VehicleID, Make, Model, ModelYear, BatteryKwh
FROM ev.Vehicle;

INSERT INTO ev_dwh.Dim_Session_Profile (SessionStatus, PaymentStatus, PaymentMethod, WasReserved)
SELECT DISTINCT cs.Status, p.Status, p.Method, cs.ReservationID IS NOT NULL
FROM ev.ChargingSession cs
JOIN ev.Payment p ON p.SessionID = cs.SessionID
WHERE cs.EndTime IS NOT NULL;

-- 4a. close changed versions
UPDATE ev_dwh.Dim_Station d
SET ValidTo = s.UpdatedAt,
    IsCurrent = FALSE
FROM ev.Station s
JOIN ev.Network n ON n.NetworkID = s.NetworkID
WHERE d.StationNK = s.StationID
  AND d.IsCurrent
  AND (d.StationName, d.City, d.Country, d.NetworkName, d.OpeningHours, d.PricePerKwh)
      IS DISTINCT FROM (s.Name, s.City, s.Country, n.Name, s.OpeningHours, s.PricePerKwh);

-- 4b. insert new current versions
INSERT INTO ev_dwh.Dim_Station (StationNK, StationName, City, Country, NetworkName, OpeningHours, PricePerKwh,
                                ValidFrom, ValidTo, IsCurrent)
SELECT
    s.StationID, s.Name, s.City, s.Country, n.Name, s.OpeningHours, s.PricePerKwh,
    CASE WHEN EXISTS (SELECT 1 FROM ev_dwh.Dim_Station d WHERE d.StationNK = s.StationID)
         THEN s.UpdatedAt                       -- a new version of a known station
         ELSE TIMESTAMPTZ '2000-01-01'          -- the first version of a new station
    END,
    TIMESTAMPTZ '9999-12-31',
    TRUE
FROM ev.Station s
JOIN ev.Network n ON n.NetworkID = s.NetworkID
WHERE NOT EXISTS (
    SELECT 1 FROM ev_dwh.Dim_Station d
    WHERE d.StationNK = s.StationID AND d.IsCurrent
);

INSERT INTO ev_dwh.Fact_Charging_Session (
    SessionID, StartDateKey, StartHourKey, StationSK, ChargerSK, UserSK, VehicleSK, SessionProfileSK,
    EnergyKwh, DurationMinutes, PricePerKwh, TotalCost
)
SELECT
    cs.SessionID,
    to_char(cs.StartTime AT TIME ZONE 'Europe/Istanbul', 'YYYYMMDD')::INT,
    extract(hour FROM cs.StartTime AT TIME ZONE 'Europe/Istanbul')::INT,
    ds.StationSK,
    dc.ChargerSK,
    du.UserSK,
    dv.VehicleSK,
    dsp.SessionProfileSK,
    cs.EnergyKwh,
    ROUND(extract(epoch FROM cs.EndTime - cs.StartTime) / 60, 1),
    cs.PricePerKwh,
    cs.TotalCost
FROM ev.ChargingSession cs
JOIN ev.Charger c ON c.ChargerID = cs.ChargerID
JOIN ev.Payment p ON p.SessionID = cs.SessionID
JOIN ev_dwh.Dim_Station ds
  ON ds.StationNK = c.StationID
 AND cs.StartTime >= ds.ValidFrom
 AND cs.StartTime <  ds.ValidTo
JOIN ev_dwh.Dim_Charger dc ON dc.ChargerNK = cs.ChargerID
JOIN ev_dwh.Dim_User du ON du.UserNK = cs.UserID
JOIN ev_dwh.Dim_Vehicle dv ON dv.VehicleNK = cs.VehicleID
JOIN ev_dwh.Dim_Session_Profile dsp
  ON dsp.SessionStatus = cs.Status
 AND dsp.PaymentStatus = p.Status
 AND dsp.PaymentMethod = p.Method
 AND dsp.WasReserved = (cs.ReservationID IS NOT NULL)
WHERE cs.EndTime IS NOT NULL;      -- grain: finished sessions only

```

**Step 4:** station 1 now has two versions. The old sessions point to the old version, and the new session points to the new version, with the new price:

```sql
SELECT
    ds.StationSK,
    ds.PricePerKwh,
    ds.ValidFrom,
    ds.ValidTo,
    ds.IsCurrent,
    COUNT(f.SessionID) AS Sessions,
    MIN(f.PricePerKwh) AS MinBilledPrice,
    MAX(f.PricePerKwh) AS MaxBilledPrice
FROM ev_dwh.Dim_Station ds
LEFT JOIN ev_dwh.Fact_Charging_Session f ON f.StationSK = ds.StationSK
WHERE ds.StationNK = 1
GROUP BY ds.StationSK, ds.PricePerKwh, ds.ValidFrom, ds.ValidTo, ds.IsCurrent
ORDER BY ds.ValidFrom;
```
```text
 stationsk | priceperkwh |       validfrom        |        validto         | iscurrent | sessions | minbilledprice | maxbilledprice
-----------+-------------+------------------------+------------------------+-----------+----------+----------------+----------------
         4 |       9.900 | 2000-01-01 02:00:00+02 | 2026-11-01 09:00:00+03 | f         |      204 |          9.900 |          9.900
        13 |      11.400 | 2026-11-01 09:00:00+03 | 9999-12-31 03:00:00+03 | t         |        1 |         11.400 |         11.400
```

The timestamps above are shown in Turkey time (`SET timezone TO 'Europe/Istanbul'`). The surrogate keys can differ on your side; the prices, the validity periods and the session counts cannot.

The reconciliation query of section 6 now returns:

```text
          check_name           |  source   |    dwh    | ok
-------------------------------+-----------+-----------+----
 sessions                      |      2235 |      2235 | t
 energy kWh                    | 65748.992 | 65748.992 | t
 cost                          | 638948.35 | 638948.35 | t
 price matches station version |         0 |         0 | t
```
