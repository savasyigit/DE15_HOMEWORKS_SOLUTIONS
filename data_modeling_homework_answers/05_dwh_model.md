# Answer, Task 5: Dimensional Model

## Grain

**One row in the fact table = one finished charging session** (status `Completed` or `Interrupted`).
Sessions still in progress are not loaded yet; they have no end time, energy or cost.

## Fact table: `Fact_Charging_Session`

| Measure | Additive? | Note |
|---------|-----------|------|
| `EnergyKwh` | yes | |
| `DurationMinutes` | yes | |
| `TotalCost` | yes | to get revenue, sum only paid sessions |
| `PricePerKwh` | **no** | average it or use it as a filter; never sum it |

`SessionID` is kept as a **degenerate dimension** for drill-through.

## Dimensions

| Dimension | SCD type | Content |
|-----------|----------|---------|
| `Dim_Date` | static | calendar, one row per day |
| `Dim_Hour` | static | 24 rows: hour of day and part of day (Night, Morning, Afternoon, Evening) |
| `Dim_Station` | **Type 2** | name, city, network, opening hours, price per kWh, valid from/to |
| `Dim_Charger` | Type 1 | connector type, max power, power class (AC / DC Fast) |
| `Dim_User` | Type 1 | name, email, registration date |
| `Dim_Vehicle` | Type 1 | make, model, year, battery |
| `Dim_Session_Profile` | junk | session status, payment status, payment method, reserved yes/no |

### Why the station must be SCD Type 2

The station's **price** and **network** change over time (business rules 1 and 2).

With **Type 1** (overwrite), changing station 1 from VoltWay to ChargeHub rewrites history: all old sessions of station 1 would suddenly count as ChargeHub revenue. The "revenue per network" report for last month would change even though nothing happened last month.

With **Type 2**, every change creates a new version of the station, with its own surrogate key and validity period (`ValidFrom`, `ValidTo`, `IsCurrent`).

The fact row points to the version that was valid **when the session started**. Old sessions keep their old network and price, and new sessions get the new ones.

The network is **denormalized** into the station dimension (`NetworkName`) instead of a separate `Dim_Network`. That keeps the star a star, not a snowflake. It is also what makes a network change a station change.

## Star schema

```mermaid
erDiagram
    Dim_Date            ||--o{ Fact_Charging_Session : "start date"
    Dim_Hour            ||--o{ Fact_Charging_Session : "start hour"
    Dim_Station         ||--o{ Fact_Charging_Session : "station version"
    Dim_Charger         ||--o{ Fact_Charging_Session : charger
    Dim_User            ||--o{ Fact_Charging_Session : user
    Dim_Vehicle         ||--o{ Fact_Charging_Session : vehicle
    Dim_Session_Profile ||--o{ Fact_Charging_Session : "statuses"
```

## DDL

```sql
CREATE SCHEMA IF NOT EXISTS ev_dwh;

CREATE TABLE ev_dwh.Dim_Date (
    DateKey INT NOT NULL,              -- YYYYMMDD
    FullDate DATE NOT NULL,
    DayOfWeek INT NOT NULL,            -- ISO: 1 = Monday
    DayName VARCHAR(10) NOT NULL,
    DayOfMonth INT NOT NULL,
    MonthNumber INT NOT NULL,
    MonthName VARCHAR(10) NOT NULL,
    Quarter INT NOT NULL,
    Year INT NOT NULL,
    IsWeekend BOOLEAN NOT NULL,
    CONSTRAINT Dim_Date_PK PRIMARY KEY (DateKey)
);

CREATE TABLE ev_dwh.Dim_Hour (
    HourKey INT NOT NULL,              -- 0..23
    HourLabel CHAR(5) NOT NULL,        -- '08:00'
    DayPart VARCHAR(10) NOT NULL,
    CONSTRAINT Dim_Hour_PK PRIMARY KEY (HourKey),
    CONSTRAINT Dim_Hour_CHK CHECK (HourKey BETWEEN 0 AND 23)
);

-- SCD Type 2: one row per version of a station
CREATE TABLE ev_dwh.Dim_Station (
    StationSK INT GENERATED ALWAYS AS IDENTITY,
    StationNK INT NOT NULL,
    StationName VARCHAR(150) NOT NULL,
    City VARCHAR(100) NOT NULL,
    Country VARCHAR(100) NOT NULL,
    NetworkName VARCHAR(100) NOT NULL,
    OpeningHours VARCHAR(50) NOT NULL,
    PricePerKwh NUMERIC(6, 3) NOT NULL,
    ValidFrom TIMESTAMPTZ NOT NULL,    -- inclusive
    ValidTo TIMESTAMPTZ NOT NULL,      -- exclusive; 9999-12-31 for the current version
    IsCurrent BOOLEAN NOT NULL,
    CONSTRAINT Dim_Station_PK PRIMARY KEY (StationSK),
    CONSTRAINT Dim_Station_Version_UNQ UNIQUE (StationNK, ValidFrom),
    CONSTRAINT Dim_Station_Validity_CHK CHECK (ValidTo > ValidFrom)
);
-- at most one current version per station
CREATE UNIQUE INDEX UX_Dim_Station_Current ON ev_dwh.Dim_Station (StationNK) WHERE IsCurrent;

CREATE TABLE ev_dwh.Dim_Charger (
    ChargerSK INT GENERATED ALWAYS AS IDENTITY,
    ChargerNK INT NOT NULL,
    ConnectorType VARCHAR(20) NOT NULL,
    MaxPowerKw NUMERIC(5, 1) NOT NULL,
    PowerClass VARCHAR(10) NOT NULL,   -- 'AC' or 'DC Fast'
    CONSTRAINT Dim_Charger_PK PRIMARY KEY (ChargerSK),
    CONSTRAINT Dim_Charger_NK_UNQ UNIQUE (ChargerNK)
);

CREATE TABLE ev_dwh.Dim_User (
    UserSK INT GENERATED ALWAYS AS IDENTITY,
    UserNK INT NOT NULL,
    FullName VARCHAR(150) NOT NULL,
    Email VARCHAR(255) NOT NULL,
    RegisteredDate DATE NOT NULL,
    CONSTRAINT Dim_User_PK PRIMARY KEY (UserSK),
    CONSTRAINT Dim_User_NK_UNQ UNIQUE (UserNK)
);

CREATE TABLE ev_dwh.Dim_Vehicle (
    VehicleSK INT GENERATED ALWAYS AS IDENTITY,
    VehicleNK INT NOT NULL,
    Make VARCHAR(50) NOT NULL,
    Model VARCHAR(50) NOT NULL,
    ModelYear INT NOT NULL,
    BatteryKwh NUMERIC(5, 1) NOT NULL,
    CONSTRAINT Dim_Vehicle_PK PRIMARY KEY (VehicleSK),
    CONSTRAINT Dim_Vehicle_NK_UNQ UNIQUE (VehicleNK)
);

-- Junk dimension: the combinations of low-cardinality flags that occur
CREATE TABLE ev_dwh.Dim_Session_Profile (
    SessionProfileSK INT GENERATED ALWAYS AS IDENTITY,
    SessionStatus VARCHAR(20) NOT NULL,
    PaymentStatus VARCHAR(20) NOT NULL,
    PaymentMethod VARCHAR(20) NOT NULL,
    WasReserved BOOLEAN NOT NULL,
    CONSTRAINT Dim_Session_Profile_PK PRIMARY KEY (SessionProfileSK),
    CONSTRAINT Dim_Session_Profile_UNQ UNIQUE (SessionStatus, PaymentStatus, PaymentMethod, WasReserved)
);

-- Grain: one finished charging session
CREATE TABLE ev_dwh.Fact_Charging_Session (
    ChargingSessionKey INT GENERATED ALWAYS AS IDENTITY,
    SessionID INT NOT NULL,                 -- degenerate dimension
    StartDateKey INT NOT NULL,
    StartHourKey INT NOT NULL,
    StationSK INT NOT NULL,                 -- the station version valid at session start
    ChargerSK INT NOT NULL,
    UserSK INT NOT NULL,
    VehicleSK INT NOT NULL,
    SessionProfileSK INT NOT NULL,
    EnergyKwh NUMERIC(7, 3) NOT NULL,
    DurationMinutes NUMERIC(7, 1) NOT NULL,
    PricePerKwh NUMERIC(6, 3) NOT NULL,     -- not additive
    TotalCost NUMERIC(10, 2) NOT NULL,
    CONSTRAINT Fact_Charging_Session_PK PRIMARY KEY (ChargingSessionKey),
    CONSTRAINT Fact_Charging_Session_UNQ UNIQUE (SessionID),
    CONSTRAINT FK_Fact_Date FOREIGN KEY (StartDateKey) REFERENCES ev_dwh.Dim_Date (DateKey),
    CONSTRAINT FK_Fact_Hour FOREIGN KEY (StartHourKey) REFERENCES ev_dwh.Dim_Hour (HourKey),
    CONSTRAINT FK_Fact_Station FOREIGN KEY (StationSK) REFERENCES ev_dwh.Dim_Station (StationSK),
    CONSTRAINT FK_Fact_Charger FOREIGN KEY (ChargerSK) REFERENCES ev_dwh.Dim_Charger (ChargerSK),
    CONSTRAINT FK_Fact_User FOREIGN KEY (UserSK) REFERENCES ev_dwh.Dim_User (UserSK),
    CONSTRAINT FK_Fact_Vehicle FOREIGN KEY (VehicleSK) REFERENCES ev_dwh.Dim_Vehicle (VehicleSK),
    CONSTRAINT FK_Fact_Profile FOREIGN KEY (SessionProfileSK) REFERENCES ev_dwh.Dim_Session_Profile (SessionProfileSK)
);

CREATE INDEX IX_Fact_StartDate ON ev_dwh.Fact_Charging_Session (StartDateKey);
CREATE INDEX IX_Fact_Station ON ev_dwh.Fact_Charging_Session (StationSK);
CREATE INDEX IX_Fact_Charger ON ev_dwh.Fact_Charging_Session (ChargerSK);
CREATE INDEX IX_Fact_User ON ev_dwh.Fact_Charging_Session (UserSK);
CREATE INDEX IX_Fact_Vehicle ON ev_dwh.Fact_Charging_Session (VehicleSK);
CREATE INDEX IX_Fact_Profile ON ev_dwh.Fact_Charging_Session (SessionProfileSK);
```
