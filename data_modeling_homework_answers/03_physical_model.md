# Answer, Task 3: Physical Model (PostgreSQL 16)

Draw these tables in drawDB as a PostgreSQL diagram. Two features drawDB cannot draw were added to the exported DDL by hand:

- the `EXCLUDE` constraints,
- the cross-column `CHECK`s.

```sql
CREATE SCHEMA IF NOT EXISTS ev;
SET search_path TO ev;

-- btree_gist lets an EXCLUDE constraint combine "=" on an integer with "&&" (overlaps) on a time range
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE Network (
    NetworkID INT GENERATED ALWAYS AS IDENTITY,
    Name VARCHAR(100) NOT NULL,
    Website VARCHAR(255),
    CONSTRAINT Network_PK PRIMARY KEY (NetworkID),
    CONSTRAINT Network_Name_UNQ UNIQUE (Name)
);

CREATE TABLE Station (
    StationID INT GENERATED ALWAYS AS IDENTITY,
    NetworkID INT NOT NULL,
    Name VARCHAR(150) NOT NULL,
    AddressLine VARCHAR(255) NOT NULL,
    City VARCHAR(100) NOT NULL,
    Country VARCHAR(100) NOT NULL,
    Latitude NUMERIC(8, 6) NOT NULL,
    Longitude NUMERIC(9, 6) NOT NULL,
    OpeningHours VARCHAR(50) DEFAULT '24/7' NOT NULL,
    PricePerKwh NUMERIC(6, 3) NOT NULL,
    Phone VARCHAR(30),
    IsActive BOOLEAN DEFAULT TRUE NOT NULL,
    UpdatedAt TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,   -- set by the application on every change
    CONSTRAINT Station_PK PRIMARY KEY (StationID),
    CONSTRAINT Station_Network_FK FOREIGN KEY (NetworkID) REFERENCES Network (NetworkID) ON DELETE RESTRICT,
    CONSTRAINT Station_Lat_CHK CHECK (Latitude BETWEEN -90 AND 90),
    CONSTRAINT Station_Lon_CHK CHECK (Longitude BETWEEN -180 AND 180),
    CONSTRAINT Station_Price_CHK CHECK (PricePerKwh > 0)
);

CREATE TABLE Charger (
    ChargerID INT GENERATED ALWAYS AS IDENTITY,
    StationID INT NOT NULL,
    ConnectorType VARCHAR(20) NOT NULL,
    MaxPowerKw NUMERIC(5, 1) NOT NULL,
    Status VARCHAR(20) DEFAULT 'Available' NOT NULL,
    CONSTRAINT Charger_PK PRIMARY KEY (ChargerID),
    CONSTRAINT Charger_Station_FK FOREIGN KEY (StationID) REFERENCES Station (StationID) ON DELETE CASCADE,
    CONSTRAINT Charger_Connector_CHK CHECK (ConnectorType IN ('CCS', 'CHAdeMO', 'Type 2', 'NACS')),
    CONSTRAINT Charger_Power_CHK CHECK (MaxPowerKw > 0),
    CONSTRAINT Charger_Status_CHK CHECK (Status IN ('Available', 'Occupied', 'Out of Service'))
);

-- "User" is a reserved word
CREATE TABLE AppUser (
    UserID INT GENERATED ALWAYS AS IDENTITY,
    FullName VARCHAR(150) NOT NULL,
    Email VARCHAR(255) NOT NULL,
    Phone VARCHAR(30),
    PasswordHash VARCHAR(255) NOT NULL,
    CreatedAt TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT AppUser_PK PRIMARY KEY (UserID),
    CONSTRAINT AppUser_Email_UNQ UNIQUE (Email)
);

CREATE TABLE Vehicle (
    VehicleID INT GENERATED ALWAYS AS IDENTITY,
    UserID INT NOT NULL,
    Make VARCHAR(50) NOT NULL,
    Model VARCHAR(50) NOT NULL,
    ModelYear INT NOT NULL,
    ConnectorType VARCHAR(20) NOT NULL,
    BatteryKwh NUMERIC(5, 1) NOT NULL,
    CONSTRAINT Vehicle_PK PRIMARY KEY (VehicleID),
    CONSTRAINT Vehicle_User_FK FOREIGN KEY (UserID) REFERENCES AppUser (UserID) ON DELETE CASCADE,
    CONSTRAINT Vehicle_Year_CHK CHECK (ModelYear BETWEEN 2010 AND 2100),
    CONSTRAINT Vehicle_Connector_CHK CHECK (ConnectorType IN ('CCS', 'CHAdeMO', 'Type 2', 'NACS')),
    CONSTRAINT Vehicle_Battery_CHK CHECK (BatteryKwh > 0)
);

CREATE TABLE Reservation (
    ReservationID INT GENERATED ALWAYS AS IDENTITY,
    UserID INT NOT NULL,
    VehicleID INT NOT NULL,
    ChargerID INT NOT NULL,
    StartTime TIMESTAMPTZ NOT NULL,
    EndTime TIMESTAMPTZ NOT NULL,
    Status VARCHAR(20) DEFAULT 'Confirmed' NOT NULL,
    CreatedAt TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT Reservation_PK PRIMARY KEY (ReservationID),
    CONSTRAINT Reservation_User_FK FOREIGN KEY (UserID) REFERENCES AppUser (UserID) ON DELETE RESTRICT,
    CONSTRAINT Reservation_Vehicle_FK FOREIGN KEY (VehicleID) REFERENCES Vehicle (VehicleID) ON DELETE RESTRICT,
    CONSTRAINT Reservation_Charger_FK FOREIGN KEY (ChargerID) REFERENCES Charger (ChargerID) ON DELETE RESTRICT,
    CONSTRAINT Reservation_Time_CHK CHECK (EndTime > StartTime),
    CONSTRAINT Reservation_Status_CHK CHECK (Status IN ('Confirmed', 'Completed', 'Cancelled', 'No Show')),
    -- rule 5: active reservations of one charger must not overlap
    CONSTRAINT Reservation_No_Overlap EXCLUDE USING gist (
        ChargerID WITH =, tstzrange(StartTime, EndTime) WITH &&
    ) WHERE (Status IN ('Confirmed', 'Completed'))
);

CREATE TABLE ChargingSession (
    SessionID INT GENERATED ALWAYS AS IDENTITY,
    UserID INT NOT NULL,
    VehicleID INT NOT NULL,
    ChargerID INT NOT NULL,
    ReservationID INT,
    StartTime TIMESTAMPTZ NOT NULL,
    EndTime TIMESTAMPTZ,                     -- NULL while the session is in progress
    EnergyKwh NUMERIC(7, 3) DEFAULT 0 NOT NULL,
    PricePerKwh NUMERIC(6, 3) NOT NULL,      -- the station's price when the session started
    TotalCost NUMERIC(10, 2) DEFAULT 0 NOT NULL,
    Status VARCHAR(20) DEFAULT 'In Progress' NOT NULL,
    CONSTRAINT ChargingSession_PK PRIMARY KEY (SessionID),
    CONSTRAINT Session_User_FK FOREIGN KEY (UserID) REFERENCES AppUser (UserID) ON DELETE RESTRICT,
    CONSTRAINT Session_Vehicle_FK FOREIGN KEY (VehicleID) REFERENCES Vehicle (VehicleID) ON DELETE RESTRICT,
    CONSTRAINT Session_Charger_FK FOREIGN KEY (ChargerID) REFERENCES Charger (ChargerID) ON DELETE RESTRICT,
    CONSTRAINT Session_Reservation_FK FOREIGN KEY (ReservationID) REFERENCES Reservation (ReservationID) ON DELETE RESTRICT,
    CONSTRAINT Session_Reservation_UNQ UNIQUE (ReservationID),          -- a reservation leads to at most one session
    CONSTRAINT Session_Time_CHK CHECK (EndTime IS NULL OR EndTime > StartTime),
    CONSTRAINT Session_Energy_CHK CHECK (EnergyKwh >= 0),
    CONSTRAINT Session_Cost_CHK CHECK (TotalCost >= 0),
    CONSTRAINT Session_Status_CHK CHECK (Status IN ('In Progress', 'Completed', 'Interrupted')),
    CONSTRAINT Session_Open_CHK CHECK ((Status = 'In Progress') = (EndTime IS NULL)),
    -- rule 6: one session at a time per charger and per vehicle (an open session has an unbounded range)
    CONSTRAINT Session_Charger_No_Overlap EXCLUDE USING gist (
        ChargerID WITH =, tstzrange(StartTime, EndTime) WITH &&
    ),
    CONSTRAINT Session_Vehicle_No_Overlap EXCLUDE USING gist (
        VehicleID WITH =, tstzrange(StartTime, EndTime) WITH &&
    )
);

CREATE TABLE Payment (
    PaymentID INT GENERATED ALWAYS AS IDENTITY,
    SessionID INT NOT NULL,
    Method VARCHAR(20) NOT NULL,
    Amount NUMERIC(10, 2) NOT NULL,
    Status VARCHAR(20) DEFAULT 'Pending' NOT NULL,
    TransactionReference VARCHAR(100),
    PaidAt TIMESTAMPTZ,
    CONSTRAINT Payment_PK PRIMARY KEY (PaymentID),
    CONSTRAINT Payment_Session_FK FOREIGN KEY (SessionID) REFERENCES ChargingSession (SessionID) ON DELETE RESTRICT,
    CONSTRAINT Payment_Session_UNQ UNIQUE (SessionID),
    CONSTRAINT Payment_Method_CHK CHECK (Method IN ('Credit Card', 'Debit Card', 'Mobile Wallet')),
    CONSTRAINT Payment_Amount_CHK CHECK (Amount >= 0),
    CONSTRAINT Payment_Status_CHK CHECK (Status IN ('Pending', 'Paid', 'Failed', 'Refunded')),
    CONSTRAINT Payment_PaidAt_CHK CHECK ((Status = 'Paid') = (PaidAt IS NOT NULL))
);

CREATE TABLE StationReview (
    ReviewID INT GENERATED ALWAYS AS IDENTITY,
    UserID INT NOT NULL,
    StationID INT NOT NULL,
    Rating INT NOT NULL,
    Comment TEXT,
    ReviewDate TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT StationReview_PK PRIMARY KEY (ReviewID),
    CONSTRAINT Review_User_FK FOREIGN KEY (UserID) REFERENCES AppUser (UserID) ON DELETE CASCADE,
    CONSTRAINT Review_Station_FK FOREIGN KEY (StationID) REFERENCES Station (StationID) ON DELETE CASCADE,
    CONSTRAINT Review_User_Station_UNQ UNIQUE (UserID, StationID),
    CONSTRAINT Review_Rating_CHK CHECK (Rating BETWEEN 1 AND 5)
);

CREATE TABLE Trip (
    TripID INT GENERATED ALWAYS AS IDENTITY,
    UserID INT NOT NULL,
    VehicleID INT NOT NULL,
    Origin VARCHAR(150) NOT NULL,
    Destination VARCHAR(150) NOT NULL,
    DepartureTime TIMESTAMPTZ NOT NULL,
    CreatedAt TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT Trip_PK PRIMARY KEY (TripID),
    CONSTRAINT Trip_User_FK FOREIGN KEY (UserID) REFERENCES AppUser (UserID) ON DELETE CASCADE,
    CONSTRAINT Trip_Vehicle_FK FOREIGN KEY (VehicleID) REFERENCES Vehicle (VehicleID) ON DELETE CASCADE
);

-- Ordered junction table between Trip and Station: the stop number is part of the key
CREATE TABLE TripStop (
    TripID INT NOT NULL,
    StopNumber SMALLINT NOT NULL,
    StationID INT NOT NULL,
    PlannedArrival TIMESTAMPTZ NOT NULL,
    CONSTRAINT TripStop_PK PRIMARY KEY (TripID, StopNumber),
    CONSTRAINT TripStop_Trip_FK FOREIGN KEY (TripID) REFERENCES Trip (TripID) ON DELETE CASCADE,
    CONSTRAINT TripStop_Station_FK FOREIGN KEY (StationID) REFERENCES Station (StationID) ON DELETE RESTRICT,
    CONSTRAINT TripStop_Number_CHK CHECK (StopNumber > 0)
);

-- Indexes on FK columns (FKs that lead a PK/UNIQUE/EXCLUDE constraint are indexed already)
CREATE INDEX IX_Station_NetworkID ON Station (NetworkID);
CREATE INDEX IX_Charger_StationID ON Charger (StationID);
CREATE INDEX IX_Vehicle_UserID ON Vehicle (UserID);
CREATE INDEX IX_Reservation_UserID ON Reservation (UserID);
CREATE INDEX IX_Reservation_VehicleID ON Reservation (VehicleID);
CREATE INDEX IX_Reservation_ChargerID ON Reservation (ChargerID);   -- the EXCLUDE index is partial (WHERE), so it does not cover all rows
CREATE INDEX IX_Session_UserID ON ChargingSession (UserID);
CREATE INDEX IX_Review_StationID ON StationReview (StationID);
CREATE INDEX IX_Trip_UserID ON Trip (UserID);
CREATE INDEX IX_Trip_VehicleID ON Trip (VehicleID);
CREATE INDEX IX_TripStop_StationID ON TripStop (StationID);
```

## What the constraints cannot check

The connector rule ("the vehicle's connector must match the charger's") spans two other tables. A `CHECK` constraint can only see its own row.

It can be enforced with a trigger, or by the application, which is what most systems do. In this answer, the check queries in [04_sample_data.md](04_sample_data.md) verify it.
