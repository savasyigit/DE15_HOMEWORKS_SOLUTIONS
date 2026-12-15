# Answer, Task 2: Logical Model

Generic types only (Integer, String, Decimal, Timestamp, Boolean, Text). PK = primary key, FK = foreign key.

1. **Network**: `NetworkID` (PK), `Name` (String, Unique), `Website` (String, Nullable)
2. **Station**: `StationID` (PK), `NetworkID` (FK → Network), `Name`, `AddressLine`, `City`, `Country` (String), `Latitude`, `Longitude` (Decimal), `OpeningHours` (String), `PricePerKwh` (Decimal), `Phone` (String, Nullable), `IsActive` (Boolean), `UpdatedAt` (Timestamp)
3. **Charger**: `ChargerID` (PK), `StationID` (FK → Station), `ConnectorType` (String), `MaxPowerKw` (Decimal), `Status` (String)
4. **AppUser**: `UserID` (PK), `FullName`, `Email` (String, Unique), `Phone` (String, Nullable), `PasswordHash` (String), `CreatedAt` (Timestamp)
5. **Vehicle**: `VehicleID` (PK), `UserID` (FK → AppUser), `Make`, `Model` (String), `ModelYear` (Integer), `ConnectorType` (String), `BatteryKwh` (Decimal)
6. **Reservation**: `ReservationID` (PK), `UserID` (FK → AppUser), `VehicleID` (FK → Vehicle), `ChargerID` (FK → Charger), `StartTime`, `EndTime` (Timestamp), `Status` (String), `CreatedAt` (Timestamp)
7. **ChargingSession**: `SessionID` (PK), `UserID` (FK → AppUser), `VehicleID` (FK → Vehicle), `ChargerID` (FK → Charger), `ReservationID` (FK → Reservation, Unique, Nullable), `StartTime` (Timestamp), `EndTime` (Timestamp, Nullable while in progress), `EnergyKwh` (Decimal), `PricePerKwh` (Decimal), `TotalCost` (Decimal), `Status` (String)
8. **Payment**: `PaymentID` (PK), `SessionID` (FK → ChargingSession, Unique), `Method` (String), `Amount` (Decimal), `Status` (String), `TransactionReference` (String, Nullable), `PaidAt` (Timestamp, Nullable)
9. **StationReview**: `ReviewID` (PK), `UserID` (FK → AppUser), `StationID` (FK → Station), `Rating` (Integer), `Comment` (Text), `ReviewDate` (Timestamp); Unique (`UserID`, `StationID`)
10. **Trip**: `TripID` (PK), `UserID` (FK → AppUser), `VehicleID` (FK → Vehicle), `Origin`, `Destination` (String), `DepartureTime`, `CreatedAt` (Timestamp)
11. **TripStop**: `TripID` (FK → Trip), `StopNumber` (Integer), `StationID` (FK → Station), `PlannedArrival` (Timestamp); PK (`TripID`, `StopNumber`)

## Design decisions

1. **Chargers are rows, not a list.**
   - A first idea is a `ConnectorTypes` column on the station holding `'CCS,Type 2'`. That breaks **1NF** (one cell, many values).
   - You cannot filter by connector with an index or count the chargers. And every charger has its own power and status, which a list cannot hold.
   - So `Charger` is its own table, one row per charging point.

2. **The trip's stops form a junction table with an order.**
   - `Trip - Station` is many-to-many, so it needs a junction table: `TripStop`.
   - The order of the stops is part of the key: (`TripID`, `StopNumber`). The same station may appear twice in one trip, but two stops cannot share a number.
   - Storing the stops as a JSON or text list would hide the FK to `Station` from the database.

3. **The session keeps its own price.**
   - `ChargingSession.PricePerKwh` looks like a copy of `Station.PricePerKwh`, but it is not redundant. The station's price changes, and a session must keep the price it was billed with (rule 2).
   - For the same reason, `TotalCost` is stored rather than recomputed.

4. **The rating is an entity.** "User rates Station" is many-to-many with attributes (rating, comment, date). It becomes `StationReview`. The unique key (`UserID`, `StationID`) enforces "once per station".

5. **`User` is a reserved word**, so the table is called `AppUser`.

6. **`Station.UpdatedAt`** records when the station row last changed. The data warehouse needs it to know *since when* a new price is valid (SCD Type 2, Task 6).
