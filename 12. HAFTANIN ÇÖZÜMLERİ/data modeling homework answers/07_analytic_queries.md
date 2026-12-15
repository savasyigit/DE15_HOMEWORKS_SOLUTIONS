# Answer, Task 7: Analytic Queries

One query per reporting requirement in section 1.4 of the homework.

The outputs below are taken after the SCD Type 2 demonstration of Task 6, so the warehouse has 2235 sessions.

**Revenue** means the cost of **paid** sessions only. A failed payment is no revenue, so the queries filter on `PaymentStatus = 'Paid'` from the junk dimension.

## a. Sessions, energy and revenue per network and month

The network comes from the **station version** of each session (SCD Type 2). If a station changes network, its earlier sessions stay with the old network.

```sql
SELECT
    d.Year,
    d.MonthName,
    s.NetworkName,
    COUNT(*) AS Sessions,
    SUM(f.EnergyKwh) AS EnergyKwh,
    SUM(f.TotalCost) FILTER (WHERE sp.PaymentStatus = 'Paid') AS Revenue
FROM ev_dwh.Fact_Charging_Session f
JOIN ev_dwh.Dim_Date d ON d.DateKey = f.StartDateKey
JOIN ev_dwh.Dim_Station s ON s.StationSK = f.StationSK
JOIN ev_dwh.Dim_Session_Profile sp ON sp.SessionProfileSK = f.SessionProfileSK
GROUP BY d.Year, d.MonthNumber, d.MonthName, s.NetworkName
ORDER BY d.Year, d.MonthNumber, s.NetworkName;
```
```text
 year | monthname | networkname | sessions | energykwh | revenue
------+-----------+-------------+----------+-----------+----------
 2026 | August    | ChargeHub   |      270 |  7659.974 | 72066.24
 2026 | August    | GreenPlug   |      207 |  5882.630 | 46012.94
 2026 | August    | VoltWay     |      249 |  7470.378 | 71770.87
 2026 | September | ChargeHub   |      258 |  7235.470 | 71071.50
 2026 | September | GreenPlug   |      224 |  6493.596 | 51912.69
 2026 | September | VoltWay     |      283 |  8811.700 | 84655.52
 2026 | October   | ChargeHub   |      255 |  7175.024 | 69110.01
 2026 | October   | GreenPlug   |      214 |  6682.030 | 52519.90
 2026 | October   | VoltWay     |      274 |  8318.190 | 81234.36
 2026 | November  | VoltWay     |        1 |    20.000 |   228.00
```

## b. Busiest hours of the day

```sql
SELECT
    h.HourLabel,
    h.DayPart,
    COUNT(f.SessionID) AS Sessions,
    ROUND(100.0 * COUNT(f.SessionID) / SUM(COUNT(f.SessionID)) OVER (), 1) AS SharePct
FROM ev_dwh.Dim_Hour h
LEFT JOIN ev_dwh.Fact_Charging_Session f ON f.StartHourKey = h.HourKey
GROUP BY h.HourKey, h.HourLabel, h.DayPart
ORDER BY Sessions DESC, h.HourKey      -- the hour breaks ties, so the top 5 is always the same
LIMIT 5;
```
```text
 hourlabel |  daypart  | sessions | sharepct
-----------+-----------+----------+----------
 12:00     | Afternoon |      108 |      4.8
 18:00     | Evening   |      105 |      4.7
 05:00     | Night     |      104 |      4.7
 13:00     | Afternoon |      104 |      4.7
 20:00     | Evening   |      104 |      4.7
```

## c. Average duration and energy per connector type

```sql
SELECT
    c.ConnectorType,
    c.PowerClass,
    COUNT(*) AS Sessions,
    ROUND(AVG(f.DurationMinutes), 1) AS AvgDurationMinutes,
    ROUND(AVG(f.EnergyKwh), 2) AS AvgEnergyKwh,
    ROUND(SUM(f.EnergyKwh) / (SUM(f.DurationMinutes) / 60), 1) AS AvgPowerKw
FROM ev_dwh.Fact_Charging_Session f
JOIN ev_dwh.Dim_Charger c ON c.ChargerSK = f.ChargerSK
GROUP BY c.ConnectorType, c.PowerClass
ORDER BY AvgDurationMinutes DESC;
```
```text
 connectortype | powerclass | sessions | avgdurationminutes | avgenergykwh | avgpowerkw
---------------+------------+----------+--------------------+--------------+------------
 Type 2        | AC         |      727 |              163.6 |        21.85 |        8.0
 CCS           | DC Fast    |     1234 |               38.0 |        36.16 |       57.1
 CHAdeMO       | DC Fast    |      274 |               34.2 |        19.12 |       33.5
```

## d. Top 5 stations by revenue

A station can have several versions. Group by the **natural key** so that all of its versions add up, then show the **current** name and network.

```sql
WITH StationRevenue AS (
    SELECT
        s.StationNK,
        COUNT(*) AS Sessions,
        SUM(f.TotalCost) FILTER (WHERE sp.PaymentStatus = 'Paid') AS Revenue
    FROM ev_dwh.Fact_Charging_Session f
    JOIN ev_dwh.Dim_Station s ON s.StationSK = f.StationSK
    JOIN ev_dwh.Dim_Session_Profile sp ON sp.SessionProfileSK = f.SessionProfileSK
    GROUP BY s.StationNK
)
SELECT
    cur.StationName,
    cur.City,
    cur.NetworkName,
    r.Sessions,
    r.Revenue
FROM StationRevenue r
JOIN ev_dwh.Dim_Station cur ON cur.StationNK = r.StationNK AND cur.IsCurrent
ORDER BY r.Revenue DESC
LIMIT 5;
```
```text
       stationname       |   city   | networkname | sessions | revenue
-------------------------+----------+-------------+----------+----------
 ChargeHub Esenboga      | Ankara   | ChargeHub   |      205 | 69697.58
 ChargeHub Afyon Highway | Afyon    | ChargeHub   |      254 | 69221.71
 VoltWay Bolu Highway    | Bolu     | VoltWay     |      194 | 65710.78
 VoltWay Kadikoy         | Istanbul | VoltWay     |      205 | 61796.20
 VoltWay Nilufer         | Bursa    | VoltWay     |      209 | 59238.78
```

## e. Weekend vs. weekday usage

There are more weekdays than weekend days, so total sessions are not comparable. Compare **sessions per day** instead.

```sql
SELECT
    CASE WHEN d.IsWeekend THEN 'Weekend' ELSE 'Weekday' END AS DayType,
    COUNT(*) AS Sessions,
    COUNT(DISTINCT d.DateKey) AS Days,
    ROUND(COUNT(*)::NUMERIC / COUNT(DISTINCT d.DateKey), 1) AS SessionsPerDay,
    ROUND(AVG(f.EnergyKwh), 2) AS AvgEnergyKwh
FROM ev_dwh.Fact_Charging_Session f
JOIN ev_dwh.Dim_Date d ON d.DateKey = f.StartDateKey
GROUP BY d.IsWeekend;
```
```text
 daytype | sessions | days | sessionsperday | avgenergykwh
---------+----------+------+----------------+--------------
 Weekday |     1580 |   65 |           24.3 |        29.13
 Weekend |      655 |   28 |           23.4 |        30.10
```

## f. Payment failure rate per payment method

```sql
SELECT
    sp.PaymentMethod,
    COUNT(*) AS Payments,
    COUNT(*) FILTER (WHERE sp.PaymentStatus = 'Failed') AS Failed,
    ROUND(100.0 * COUNT(*) FILTER (WHERE sp.PaymentStatus = 'Failed') / COUNT(*), 1) AS FailureRatePct
FROM ev_dwh.Fact_Charging_Session f
JOIN ev_dwh.Dim_Session_Profile sp ON sp.SessionProfileSK = f.SessionProfileSK
GROUP BY sp.PaymentMethod
ORDER BY FailureRatePct DESC;
```
```text
 paymentmethod | payments | failed | failureratepct
---------------+----------+--------+----------------
 Mobile Wallet |      738 |     72 |            9.8
 Debit Card    |      733 |     44 |            6.0
 Credit Card   |      764 |     10 |            1.3
```
