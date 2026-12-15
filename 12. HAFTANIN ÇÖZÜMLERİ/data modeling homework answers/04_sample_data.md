# Answer, Task 4: Load the Data

The files are in the [data](../data) folder. Their columns match the tables of [03_physical_model.md](03_physical_model.md) one to one, so each file is loaded straight into its table. A model with other tables loads the files into staging tables first and fills its own tables with `INSERT ... SELECT`.

## 1. Copy the files into the database container

`COPY ... FROM 'file'` reads the file on the **database server**, so the files must be inside the container. Run this in the homework folder:

```commandline
docker run -d --name dm_postgresql \
  -e POSTGRES_PASSWORD=postgres \
  -p 5432:5432 \
  postgres:16
docker cp data dm_postgresql:/tmp/ev_data
```

## 2. Load

Run it once on the empty tables.

```sql
SET search_path TO ev;

-- Parents first, then the tables that reference them.
-- COPY writes the IDs of the files into the identity columns, so the foreign keys of the files stay valid.
COPY Network (NetworkID, Name, Website)
    FROM '/tmp/ev_data/networks.csv' WITH (FORMAT csv, HEADER);
COPY Station (StationID, NetworkID, Name, AddressLine, City, Country, Latitude, Longitude, OpeningHours, PricePerKwh, Phone)
    FROM '/tmp/ev_data/stations.csv' WITH (FORMAT csv, HEADER);
COPY Charger (ChargerID, StationID, ConnectorType, MaxPowerKw, Status)
    FROM '/tmp/ev_data/chargers.csv' WITH (FORMAT csv, HEADER);
COPY AppUser (UserID, FullName, Email, Phone, PasswordHash, CreatedAt)
    FROM '/tmp/ev_data/users.csv' WITH (FORMAT csv, HEADER);
COPY Vehicle (VehicleID, UserID, Make, Model, ModelYear, ConnectorType, BatteryKwh)
    FROM '/tmp/ev_data/vehicles.csv' WITH (FORMAT csv, HEADER);
COPY Reservation (ReservationID, UserID, VehicleID, ChargerID, StartTime, EndTime, Status, CreatedAt)
    FROM '/tmp/ev_data/reservations.csv' WITH (FORMAT csv, HEADER);
COPY ChargingSession (SessionID, UserID, VehicleID, ChargerID, ReservationID, StartTime, EndTime, EnergyKwh, PricePerKwh, TotalCost, Status)
    FROM '/tmp/ev_data/charging_sessions.csv' WITH (FORMAT csv, HEADER);
COPY Payment (PaymentID, SessionID, Method, Amount, Status, TransactionReference, PaidAt)
    FROM '/tmp/ev_data/payments.csv' WITH (FORMAT csv, HEADER);
COPY StationReview (ReviewID, UserID, StationID, Rating, Comment, ReviewDate)
    FROM '/tmp/ev_data/station_reviews.csv' WITH (FORMAT csv, HEADER);
COPY Trip (TripID, UserID, VehicleID, Origin, Destination, DepartureTime, CreatedAt)
    FROM '/tmp/ev_data/trips.csv' WITH (FORMAT csv, HEADER);
COPY TripStop (TripID, StopNumber, StationID, PlannedArrival)
    FROM '/tmp/ev_data/trip_stops.csv' WITH (FORMAT csv, HEADER);

-- COPY does not move the identity sequences. Without this step the next INSERT would try ID 1 again.
SELECT setval(pg_get_serial_sequence('ev.network', 'networkid'),             (SELECT MAX(NetworkID) FROM Network));
SELECT setval(pg_get_serial_sequence('ev.station', 'stationid'),             (SELECT MAX(StationID) FROM Station));
SELECT setval(pg_get_serial_sequence('ev.charger', 'chargerid'),             (SELECT MAX(ChargerID) FROM Charger));
SELECT setval(pg_get_serial_sequence('ev.appuser', 'userid'),                (SELECT MAX(UserID) FROM AppUser));
SELECT setval(pg_get_serial_sequence('ev.vehicle', 'vehicleid'),             (SELECT MAX(VehicleID) FROM Vehicle));
SELECT setval(pg_get_serial_sequence('ev.reservation', 'reservationid'),     (SELECT MAX(ReservationID) FROM Reservation));
SELECT setval(pg_get_serial_sequence('ev.chargingsession', 'sessionid'),     (SELECT MAX(SessionID) FROM ChargingSession));
SELECT setval(pg_get_serial_sequence('ev.payment', 'paymentid'),             (SELECT MAX(PaymentID) FROM Payment));
SELECT setval(pg_get_serial_sequence('ev.stationreview', 'reviewid'),        (SELECT MAX(ReviewID) FROM StationReview));
SELECT setval(pg_get_serial_sequence('ev.trip', 'tripid'),                   (SELECT MAX(TripID) FROM Trip));
```

## 3. Check queries

Every check must return `problems = 0`:

```sql
SET search_path TO ev;

SELECT 'connector of vehicle and charger differ' AS rule, COUNT(*) AS problems
FROM ChargingSession cs
JOIN Vehicle v ON v.VehicleID = cs.VehicleID
JOIN Charger c ON c.ChargerID = cs.ChargerID
WHERE v.ConnectorType <> c.ConnectorType
UNION ALL
SELECT 'cost is not energy x price', COUNT(*)
FROM ChargingSession
WHERE TotalCost <> ROUND(EnergyKwh * PricePerKwh, 2)
UNION ALL
SELECT 'payment amount differs from session cost', COUNT(*)
FROM Payment p JOIN ChargingSession cs ON cs.SessionID = p.SessionID
WHERE p.Amount <> cs.TotalCost
UNION ALL
SELECT 'paid before the session ended', COUNT(*)
FROM Payment p JOIN ChargingSession cs ON cs.SessionID = p.SessionID
WHERE p.PaidAt < cs.EndTime
UNION ALL
SELECT 'session belongs to another user/vehicle/charger than its reservation', COUNT(*)
FROM ChargingSession cs JOIN Reservation r ON r.ReservationID = cs.ReservationID
WHERE (cs.UserID, cs.VehicleID, cs.ChargerID) <> (r.UserID, r.VehicleID, r.ChargerID)
UNION ALL
SELECT 'vehicle not owned by the session user', COUNT(*)
FROM ChargingSession cs JOIN Vehicle v ON v.VehicleID = cs.VehicleID
WHERE v.UserID <> cs.UserID
UNION ALL
SELECT 'review without an earlier session at that station', COUNT(*)
FROM StationReview r
WHERE NOT EXISTS (
    SELECT 1 FROM ChargingSession cs JOIN Charger c ON c.ChargerID = cs.ChargerID
    WHERE cs.UserID = r.UserID AND c.StationID = r.StationID AND cs.EndTime <= r.ReviewDate
)
UNION ALL
SELECT 'session on a broken charger', COUNT(*)
FROM ChargingSession cs JOIN Charger c ON c.ChargerID = cs.ChargerID
WHERE c.Status = 'Out of Service'
UNION ALL
SELECT 'trip stops not in time order', COUNT(*)
FROM TripStop a JOIN TripStop b ON a.TripID = b.TripID AND b.StopNumber = a.StopNumber + 1
WHERE b.PlannedArrival <= a.PlannedArrival;

-- row counts
SELECT 'network' AS table_name, COUNT(*) FROM Network
UNION ALL SELECT 'station', COUNT(*) FROM Station
UNION ALL SELECT 'charger', COUNT(*) FROM Charger
UNION ALL SELECT 'appuser', COUNT(*) FROM AppUser
UNION ALL SELECT 'vehicle', COUNT(*) FROM Vehicle
UNION ALL SELECT 'reservation', COUNT(*) FROM Reservation
UNION ALL SELECT 'chargingsession', COUNT(*) FROM ChargingSession
UNION ALL SELECT 'payment', COUNT(*) FROM Payment
UNION ALL SELECT 'stationreview', COUNT(*) FROM StationReview
UNION ALL SELECT 'trip', COUNT(*) FROM Trip
UNION ALL SELECT 'tripstop', COUNT(*) FROM TripStop;
```

Output:

```text
                                 rule                                 | problems
----------------------------------------------------------------------+----------
 connector of vehicle and charger differ                              |        0
 cost is not energy x price                                           |        0
 payment amount differs from session cost                             |        0
 paid before the session ended                                        |        0
 session belongs to another user/vehicle/charger than its reservation |        0
 vehicle not owned by the session user                                |        0
 review without an earlier session at that station                    |        0
 session on a broken charger                                          |        0
 trip stops not in time order                                         |        0

   table_name    | count
-----------------+-------
 network         |     3
 station         |    12
 charger         |    36
 appuser         |    30
 vehicle         |    40
 reservation     |   698
 chargingsession |  2234
 payment         |  2234
 stationreview   |   140
 trip            |    20
 tripstop        |    41
```

Control totals, the same as in the homework:

```sql
SELECT COUNT(*) AS sessions, SUM(EnergyKwh) AS energy_kwh, SUM(TotalCost) AS total_cost,
       (SELECT SUM(Amount) FROM ev.Payment WHERE Status = 'Paid') AS paid_revenue
FROM ev.ChargingSession;
```
```text
 sessions | energy_kwh | total_cost | paid_revenue
----------+------------+------------+--------------
     2234 |  65728.992 |  638720.35 |    600354.03
```

## The database rejects overlapping sessions

Try to start a second session on a charger while another one is running there. The `EXCLUDE` constraint from Task 3 rejects it, so the application cannot create the overlap even by mistake:

```sql
SET search_path TO ev;

DO $$
DECLARE
    s ChargingSession%ROWTYPE;
BEGIN
    SELECT * INTO s FROM ChargingSession ORDER BY SessionID LIMIT 1;
    INSERT INTO ChargingSession (UserID, VehicleID, ChargerID, StartTime, EndTime, EnergyKwh, PricePerKwh, TotalCost, Status)
    VALUES (s.UserID, s.VehicleID, s.ChargerID,
            s.StartTime + INTERVAL '1 minute', s.EndTime + INTERVAL '1 minute',
            1, s.PricePerKwh, s.PricePerKwh, 'Completed');
    RAISE EXCEPTION 'overlapping session was accepted, the constraint is missing';
EXCEPTION
    WHEN exclusion_violation THEN
        RAISE NOTICE 'rejected as expected: %', SQLERRM;
END $$;
```
```text
NOTICE:  rejected as expected: conflicting key value violates exclusion constraint "session_charger_no_overlap"
```

## Appendix: how the files were produced

You do not need this to solve the homework. It is here so that the data set can be explained and produced again.

The script below filled the tables of [03_physical_model.md](03_physical_model.md) on PostgreSQL 16. Then each table was exported to a CSV file, with the timestamps cut to whole seconds.

How the script keeps the data consistent with the business rules:

* **Same data on every run:** `setseed` fixes the random numbers, and the script uses a fixed snapshot time (1 November 2026, 00:00 Turkey time) instead of `NOW()`.
* **Sessions:** they are generated **charger by charger, along a time line**. Each session starts after the previous one on that charger has ended, so sessions on one charger can never overlap.
* **Vehicles:** a vehicle is picked only if its connector matches the charger, and only if it is not charging somewhere else at that time.
* **Energy and cost:** energy depends on the battery size, duration depends on the charger's power, and cost = energy × the station's price.
* **Reservations:** about 30% of the sessions come from a reservation. There are also cancelled, no-show and future reservations that never became sessions.
* **Reviews:** only users who charged at a station rate it, after their first session there.

```sql
SET search_path TO ev;
SET timezone TO 'Europe/Istanbul';
SELECT setseed(0.42);          -- the same seed gives the same "random" data on PostgreSQL 16

-- 1. Networks and stations (prices in TRY per kWh)
INSERT INTO Network (Name, Website) VALUES
    ('VoltWay',   'https://voltway.example'),
    ('ChargeHub', 'https://chargehub.example'),
    ('GreenPlug', 'https://greenplug.example');

INSERT INTO Station (NetworkID, Name, AddressLine, City, Country, Latitude, Longitude, OpeningHours, PricePerKwh, Phone) VALUES
    (1, 'VoltWay Kadikoy',        'Bagdat Cd. 120',         'Istanbul',  'Turkey', 40.976500, 29.064000, '24/7',          9.900, '+902160000001'),
    (1, 'VoltWay Levent',         'Buyukdere Cd. 185',      'Istanbul',  'Turkey', 41.081000, 29.011000, '24/7',         10.400, '+902120000002'),
    (2, 'ChargeHub Cankaya',      'Ataturk Blv. 90',        'Ankara',    'Turkey', 39.910000, 32.854000, '07:00 - 23:00', 8.750, '+903120000003'),
    (2, 'ChargeHub Esenboga',     'Airport Rd. 1',          'Ankara',    'Turkey', 40.124000, 32.995000, '24/7',         11.200, NULL),
    (3, 'GreenPlug Alsancak',     'Kibris Sehitleri Cd. 4', 'Izmir',     'Turkey', 38.437000, 27.143000, '08:00 - 22:00', 8.200, '+902320000005'),
    (3, 'GreenPlug Bornova',      'Ankara Cd. 55',          'Izmir',     'Turkey', 38.462000, 27.216000, '24/7',          8.900, NULL),
    (1, 'VoltWay Nilufer',        'FSM Blv. 300',           'Bursa',     'Turkey', 40.215000, 28.983000, '24/7',          9.300, '+902240000007'),
    (2, 'ChargeHub Lara',         'Lara Cd. 12',            'Antalya',   'Turkey', 36.856000, 30.780000, '24/7',          9.600, NULL),
    (3, 'GreenPlug Odunpazari',   'Ismet Inonu Cd. 77',     'Eskisehir', 'Turkey', 39.766000, 30.525000, '07:00 - 23:00', 7.900, '+902220000009'),
    (1, 'VoltWay Bolu Highway',   'TEM Rest Area 2',        'Bolu',      'Turkey', 40.735000, 31.606000, '24/7',         11.500, '+903740000010'),
    (2, 'ChargeHub Afyon Highway','D-300 km 14',            'Afyon',     'Turkey', 38.756000, 30.538000, '24/7',         10.900, NULL),
    (3, 'GreenPlug Konak',        'Cumhuriyet Blv. 8',      'Izmir',     'Turkey', 38.419000, 27.128000, '08:00 - 22:00', 8.400, NULL);

-- 2. Chargers: 2 to 4 per station (one row per charging point, not a list)
INSERT INTO Charger (StationID, ConnectorType, MaxPowerKw)
SELECT s.StationID, c.ConnectorType, c.MaxPowerKw
FROM Station s
CROSS JOIN LATERAL (
    SELECT *
    FROM (VALUES (1, 'Type 2', 22.0), (2, 'CCS', 120.0), (3, 'CCS', 60.0), (4, 'CHAdeMO', 50.0)) AS v(Slot, ConnectorType, MaxPowerKw)
    WHERE v.Slot <= 2 + mod(s.StationID, 3)
) AS c;

-- two chargers are broken for the whole period
UPDATE Charger SET Status = 'Out of Service' WHERE ChargerID IN (5, 23);

-- 3. 30 users, registered in July, before the first session
INSERT INTO AppUser (FullName, Email, Phone, PasswordHash, CreatedAt)
SELECT
    (ARRAY['Ayse', 'Mehmet', 'Zeynep', 'Can', 'Elif', 'Burak', 'Deniz', 'Selin', 'Emre', 'Ece'])[mod(i, 10) + 1]
        || ' ' || (ARRAY['Yilmaz', 'Kaya', 'Demir', 'Sahin', 'Celik', 'Arslan'])[mod(i, 6) + 1],
    'driver' || i || '@example.com',
    '+90555' || lpad(i::text, 7, '0'),
    '$2b$12$mockhashmockhashmockha',          -- never store plain passwords
    TIMESTAMPTZ '2026-11-01 00:00+03' - INTERVAL '125 days' + i * INTERVAL '1 day'
FROM generate_series(1, 30) AS g(i);

-- 4. Vehicles: every user has one, every third user has two
INSERT INTO Vehicle (UserID, Make, Model, ModelYear, ConnectorType, BatteryKwh)
SELECT u.UserID, m.Make, m.Model, 2019 + mod(u.UserID + n, 6), m.ConnectorType, m.BatteryKwh
FROM AppUser u
CROSS JOIN generate_series(1, 2) AS n
JOIN (VALUES
        (0, 'Togg',    'T10X',          'CCS',     88.5),
        (1, 'Tesla',   'Model Y',       'CCS',     75.0),
        (2, 'Renault', 'Zoe',           'Type 2',  52.0),
        (3, 'Nissan',  'Leaf',          'CHAdeMO', 40.0),
        (4, 'Hyundai', 'Kona Electric', 'CCS',     64.0),
        (5, 'Fiat',    '500e',          'Type 2',  42.0),
        (6, 'BMW',     'iX3',           'CCS',     80.0)
     ) AS m(K, Make, Model, ConnectorType, BatteryKwh)
  ON m.K = mod(u.UserID * 3 + n, 7)
WHERE n = 1 OR mod(u.UserID, 3) = 0;

-- 5. Sessions, their reservations and payments: charger by charger, from 1 August to the snapshot time
DO $$
DECLARE
    ch           RECORD;
    v_t          TIMESTAMPTZ;
    v_start      TIMESTAMPTZ;
    v_end        TIMESTAMPTZ;
    v_vehicle_id INT;
    v_user_id    INT;
    v_battery    NUMERIC;
    v_energy     NUMERIC(7, 3);
    v_power      NUMERIC;
    v_status     TEXT;
    v_res_id     INT;
    v_session_id INT;
    v_cost       NUMERIC(10, 2);
    v_method     TEXT;
    v_paid       BOOLEAN;
BEGIN
    FOR ch IN
        SELECT c.ChargerID, c.ConnectorType, c.MaxPowerKw, s.PricePerKwh
        FROM Charger c
        JOIN Station s ON s.StationID = c.StationID
        WHERE c.Status <> 'Out of Service'
        ORDER BY c.ChargerID
    LOOP
        v_t := TIMESTAMPTZ '2026-08-01 00:00+03';
        LOOP
            -- the charger is idle for 2 to 60 hours
            v_start := v_t + (2 + random() * 58) * INTERVAL '1 hour';
            -- a vehicle with the same connector type
            SELECT VehicleID, UserID, BatteryKwh INTO v_vehicle_id, v_user_id, v_battery
            FROM Vehicle
            WHERE ConnectorType = ch.ConnectorType
            ORDER BY random()
            LIMIT 1;
            EXIT WHEN v_vehicle_id IS NULL;            -- nobody can use this charger
            -- energy: 20-80% of the battery; power: AC is limited to 11 kW by the car
            v_energy := ROUND((v_battery * (0.2 + random() * 0.6))::NUMERIC, 3);
            v_power := CASE WHEN ch.ConnectorType = 'Type 2' THEN LEAST(ch.MaxPowerKw, 11) ELSE ch.MaxPowerKw END
                       * (0.6 + random() * 0.3);
            v_status := CASE WHEN random() < 0.08 THEN 'Interrupted' ELSE 'Completed' END;
            IF v_status = 'Interrupted' THEN
                v_energy := ROUND(v_energy * 0.3, 3);
            END IF;
            v_end := v_start + (v_energy / v_power * 60 + 3) * INTERVAL '1 minute';
            EXIT WHEN v_end > TIMESTAMPTZ '2026-11-01 00:00+03';                     -- stop at the snapshot time
            v_t := v_end;
            -- skip this slot if the vehicle is already charging somewhere else
            CONTINUE WHEN EXISTS (
                SELECT 1 FROM ChargingSession
                WHERE VehicleID = v_vehicle_id
                  AND tstzrange(StartTime, EndTime) && tstzrange(v_start, v_end)
            );
            -- about 30% of sessions were reserved in advance
            v_res_id := NULL;
            IF random() < 0.30 THEN
                INSERT INTO Reservation (UserID, VehicleID, ChargerID, StartTime, EndTime, Status, CreatedAt)
                VALUES (
                    v_user_id, v_vehicle_id, ch.ChargerID,
                    v_start - random() * INTERVAL '10 minutes',
                    v_start + ceil(extract(epoch FROM v_end - v_start) / 1800) * INTERVAL '30 minutes',
                    'Completed',
                    v_start - (1 + random() * 47) * INTERVAL '1 hour'
                )
                RETURNING ReservationID INTO v_res_id;
            END IF;
            v_cost := ROUND(v_energy * ch.PricePerKwh, 2);
            INSERT INTO ChargingSession (UserID, VehicleID, ChargerID, ReservationID, StartTime, EndTime,
                                         EnergyKwh, PricePerKwh, TotalCost, Status)
            VALUES (v_user_id, v_vehicle_id, ch.ChargerID, v_res_id, v_start, v_end,
                    v_energy, ch.PricePerKwh, v_cost, v_status)
            RETURNING SessionID INTO v_session_id;
            -- mobile wallet payments fail more often than cards
            v_method := (ARRAY['Credit Card', 'Debit Card', 'Mobile Wallet'])[1 + floor(random() * 3)::int];
            v_paid := random() < CASE v_method WHEN 'Mobile Wallet' THEN 0.90 WHEN 'Debit Card' THEN 0.95 ELSE 0.98 END;
            INSERT INTO Payment (SessionID, Method, Amount, Status, TransactionReference, PaidAt)
            VALUES (
                v_session_id, v_method, v_cost,
                CASE WHEN v_paid THEN 'Paid' ELSE 'Failed' END,
                CASE WHEN v_paid THEN 'tx_' || md5(random()::text) END,
                CASE WHEN v_paid THEN v_end + random() * INTERVAL '5 minutes' END
            );
        END LOOP;
    END LOOP;
END $$;

-- 6. Reservations that never became sessions
DO $$
DECLARE
    c RECORD;
    v RECORD;
    v_start TIMESTAMPTZ;
BEGIN
    -- 40 cancelled or no-show reservations in the past
    FOR i IN 1..40 LOOP
        SELECT ChargerID, ConnectorType INTO c
        FROM Charger WHERE Status <> 'Out of Service' ORDER BY random() LIMIT 1;
        SELECT UserID, VehicleID INTO v
        FROM Vehicle WHERE ConnectorType = c.ConnectorType ORDER BY random() LIMIT 1;
        CONTINUE WHEN v.VehicleID IS NULL;
        v_start := date_trunc('hour', TIMESTAMPTZ '2026-11-01 00:00+03' - (2 + random() * 85) * INTERVAL '1 day');
        INSERT INTO Reservation (UserID, VehicleID, ChargerID, StartTime, EndTime, Status, CreatedAt)
        VALUES (v.UserID, v.VehicleID, c.ChargerID, v_start, v_start + INTERVAL '1 hour',
                CASE WHEN random() < 0.6 THEN 'Cancelled' ELSE 'No Show' END,
                v_start - INTERVAL '1 day');
    END LOOP;
    -- one confirmed reservation in the days after the snapshot on 8 different chargers
    FOR c IN
        SELECT ChargerID, ConnectorType FROM Charger
        WHERE Status <> 'Out of Service' ORDER BY random() LIMIT 8
    LOOP
        SELECT UserID, VehicleID INTO v
        FROM Vehicle WHERE ConnectorType = c.ConnectorType ORDER BY random() LIMIT 1;
        CONTINUE WHEN v.VehicleID IS NULL;
        v_start := date_trunc('hour', TIMESTAMPTZ '2026-11-01 00:00+03') + (1 + floor(random() * 72)) * INTERVAL '1 hour';
        INSERT INTO Reservation (UserID, VehicleID, ChargerID, StartTime, EndTime, Status, CreatedAt)
        VALUES (v.UserID, v.VehicleID, c.ChargerID, v_start, v_start + INTERVAL '1 hour', 'Confirmed',
                TIMESTAMPTZ '2026-11-01 00:00+03' - (1 + random() * 47) * INTERVAL '1 hour');
    END LOOP;
END $$;

-- 7. Reviews: ~40% of the (user, station) pairs with a session, written after the first session there
INSERT INTO StationReview (UserID, StationID, Rating, Comment, ReviewDate)
SELECT
    UserID,
    StationID,
    Rating,
    (ARRAY['Broken chargers, avoid.', 'Slow and often busy.', 'OK, nothing special.',
           'Good location, fast charging.', 'Excellent, always works!'])[Rating],
    ReviewDate
FROM (
    SELECT
        cs.UserID,
        ch.StationID,
        1 + floor(random() * 5)::int AS Rating,
        LEAST(TIMESTAMPTZ '2026-11-01 00:00+03', MIN(cs.EndTime) + random() * INTERVAL '3 days') AS ReviewDate
    FROM ChargingSession cs
    JOIN Charger ch ON ch.ChargerID = cs.ChargerID
    GROUP BY cs.UserID, ch.StationID
) AS used_pairs
WHERE random() < 0.4;

-- 8. 20 planned trips with 1-3 ordered stops (stations picked at random; a real app picks them along the route)
DO $$
DECLARE
    v       RECORD;
    v_trip  INT;
    v_dep   TIMESTAMPTZ;
BEGIN
    FOR i IN 1..20 LOOP
        SELECT VehicleID, UserID INTO v FROM Vehicle ORDER BY random() LIMIT 1;
        v_dep := date_trunc('hour', TIMESTAMPTZ '2026-11-01 00:00+03') + (1 + floor(random() * 14)) * INTERVAL '1 day';
        INSERT INTO Trip (UserID, VehicleID, Origin, Destination, DepartureTime, CreatedAt)
        SELECT v.UserID, v.VehicleID, r.Origin, r.Destination, v_dep, TIMESTAMPTZ '2026-11-01 00:00+03' - (1 + random() * 71) * INTERVAL '1 hour'
        FROM (VALUES ('Istanbul', 'Ankara'), ('Istanbul', 'Izmir'), ('Ankara', 'Antalya'),
                     ('Izmir', 'Bursa'), ('Eskisehir', 'Istanbul')) AS r(Origin, Destination)
        ORDER BY random()
        LIMIT 1
        RETURNING TripID INTO v_trip;
        INSERT INTO TripStop (TripID, StopNumber, StationID, PlannedArrival)
        SELECT v_trip, n, StationID, v_dep + n * INTERVAL '2 hours'
        FROM (
            SELECT StationID, row_number() OVER () AS n
            FROM (SELECT StationID FROM Station ORDER BY random() LIMIT 1 + floor(random() * 3)::int) AS picked
        ) AS stops;
    END LOOP;
END $$;
```
