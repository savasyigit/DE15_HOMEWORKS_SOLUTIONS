# Homework: Data Modeling for an EV Charging App

> **Data set:** the data set of this homework is on the Thinkific platform, together with the lecture notes. Download it from there before you start.

In this homework you repeat the whole flow of this module on a new scenario:

1. requirements → conceptual model → logical model → physical model (drawDB, PostgreSQL 16) → load the data,
2. dimensional model (star schema) → ETL → analytic queries.

The requirements are below, and the data is in the `data` folder of the data set. Everybody loads the same data, so everybody must get the same numbers.

---

## 1. Business Requirements Document

**Document Name:** Find Charging Mobile Application, Business Requirements Document
**Version:** 1.0

### 1.1 Introduction
"Find Charging" is a mobile application for electric vehicle (EV) drivers. Drivers use it to:

- find charging stations,
- reserve a charger,
- start and follow charging sessions,
- pay for them,
- rate the stations.

The company behind the app does not own the stations. It works with several **charging networks** (operators) and shows their stations in one app.

### 1.2 Business Objectives
* **Better charging experience:** drivers find a free, compatible charger quickly.
* **Revenue:** the app earns from every paid charging session.
* **Insight:** the business wants to know which stations, networks, hours and connector types are used most, and what prices drivers pay.

### 1.3 Functional Requirements
* **Station locator:** show stations on a map with address, opening hours, price and available chargers. Filter by connector type and charging power.
* **Reservations:** reserve a charger for a time window; modify or cancel the reservation.
* **Charging sessions:** start and stop a session, follow the energy delivered and the cost.
* **Payments:** pay every session by credit card, debit card or mobile wallet; show a receipt.
* **User profile:** account, registered vehicles, charging history.
* **Trip planning:** plan a trip with charging stops along the route.
* **Ratings:** rate and comment on stations.

### 1.4 Reporting Requirements
* Sessions, energy (kWh) and revenue per network and month.
* The busiest hours of the day.
* Average session duration and energy per connector type.
* Best stations by revenue.
* Weekend vs. weekday usage.
* Payment failure rate per payment method.

---

## 2. Business Rules for the Data Model

The BRD above is written for business people and leaves details open. The data team agreed on these rules with the business. Your model must support all of them:

1. A **network** (operator) runs many stations. Each station belongs to exactly one network. A network can take over a station from another network.
2. A **station** has a name, an address, coordinates, opening hours and **one price per kWh**.
   - The price changes from time to time.
   - A session is always billed with the price that was valid when the session **started**.
3. A station has several **chargers**. Each charger has:
   - exactly one connector type: `CCS`, `CHAdeMO`, `Type 2` or `NACS`,
   - a maximum power in kW,
   - a current status: `Available`, `Occupied` or `Out of Service`.
4. A **user** has an account (the email is unique) and can register several **vehicles**.
   - A vehicle has a make, model, model year, battery capacity (kWh) and **one** connector type. This is a simplification of the real world.
5. A user can **reserve** a charger for a time window for one of their vehicles.
   - Statuses: `Confirmed`, `Completed`, `Cancelled`, `No Show`.
   - Two `Confirmed`/`Completed` reservations of the same charger must not overlap in time.
6. A **charging session** is one vehicle charging on one charger, started by a user.
   - It may come from a reservation; a reservation leads to at most one session.
   - It records: start, end, energy (kWh), the price per kWh it was billed with, total cost, and status (`In Progress`, `Completed`, `Interrupted`).
   - The vehicle's connector type must match the charger's.
   - A charger, and also a vehicle, can be in only one session at a time.
7. Every session has exactly one **payment**: method, amount, status (`Pending`, `Paid`, `Failed`, `Refunded`).
8. A user can **rate** a station from 1 to 5 with a comment, once per station.
9. A user can plan a **trip** with one of their vehicles, from an origin to a destination. A trip has an **ordered** list of planned charging stops at stations.

Out of scope: loyalty points, notifications, smart-home and car telematics integration.

---

## 3. The Data

The [data](data) folder has one CSV file per entity. It is an export of the app's database, taken on **1 November 2026 at 00:00**. The charging sessions cover three full months: August, September and October 2026.

| File | Rows | Columns |
|:---|---:|:---|
| `networks.csv` | 3 | network_id, name, website |
| `stations.csv` | 12 | station_id, network_id, name, address_line, city, country, latitude, longitude, opening_hours, price_per_kwh, phone |
| `chargers.csv` | 36 | charger_id, station_id, connector_type, max_power_kw, status |
| `users.csv` | 30 | user_id, full_name, email, phone, password_hash, created_at |
| `vehicles.csv` | 40 | vehicle_id, user_id, make, model, model_year, connector_type, battery_kwh |
| `reservations.csv` | 698 | reservation_id, user_id, vehicle_id, charger_id, start_time, end_time, status, created_at |
| `charging_sessions.csv` | 2234 | session_id, user_id, vehicle_id, charger_id, reservation_id, start_time, end_time, energy_kwh, price_per_kwh, total_cost, status |
| `payments.csv` | 2234 | payment_id, session_id, method, amount, status, transaction_reference, paid_at |
| `station_reviews.csv` | 140 | review_id, user_id, station_id, rating, comment, review_date |
| `trips.csv` | 20 | trip_id, user_id, vehicle_id, origin, destination, departure_time, created_at |
| `trip_stops.csv` | 41 | trip_id, stop_number, station_id, planned_arrival |

* The first line of each file is the header. An empty value means NULL.
* Prices and amounts are in TRY.
* Every timestamp has its UTC offset, for example `2026-08-02 21:05:26+03`. **All reports are in Turkey time** (`Europe/Istanbul`): the day and the hour of a session are the day and the hour in Turkey.
* The reservations with status `Confirmed` and all the trips are after the export time. They are plans, not history.
* The files follow the business rules in section 2.

---

## 4. Tasks

### Part 1: Operational (OLTP) model

**Task 1: Conceptual model**
* List the entities and the relationships between them, with cardinality. Do not add keys or data types yet.
* Draw the diagram with [draw.io](https://app.diagrams.net/) or Mermaid.
* Output: the diagram and one sentence per entity.

**Task 2: Logical model**
* Turn the conceptual model into tables with generic data types (Integer, String, Decimal, Timestamp, Boolean).
* Mark the primary keys and foreign keys. Resolve every many-to-many relationship with a junction table. Bring the model to 3NF.
* Explain at least **two** design decisions in your own words, for example:
  * why a station's connector types are not stored as a comma-separated list,
  * how the ordered trip stops are stored,
  * where the price of a session comes from.

**Task 3: Physical model with drawDB**
* Draw the model in [drawDB](https://drawdb.app) as a **PostgreSQL** diagram and export the DDL. Put the tables in schema `ev`.
* Required:
  * identity primary keys,
  * `NUMERIC(p,s)` for money and energy, `TIMESTAMPTZ` for points in time,
  * `NOT NULL`, `UNIQUE` and `CHECK` constraints for the rules in section 2,
  * indexes on the foreign key columns.
* Bonus: make the database itself reject overlapping sessions on the same charger (rule 6). Hint: an exclusion constraint with the `btree_gist` extension.

**Task 4: Load the data**
* Load all the files of section 3 into your tables. Keep the IDs of the files.
  * Your tables do not have to look like the files. If they differ, load the files into staging tables first, then fill your own tables from them with SQL.
  * If you load explicit IDs into identity columns, move the identity sequences to the highest ID afterwards. Otherwise the next `INSERT` fails.
* Your constraints must accept every row. If a constraint rejects a row, the constraint is wrong: the files follow the rules.
* Add queries that **prove** the loaded data follows the rules in section 2: no overlapping sessions, matching connectors, end after start, cost = energy × price, and so on. Each check should return 0 problem rows.
* Compare your row counts with the table in section 3 and your totals with these:

| Charging sessions | Energy (kWh) | Total cost | Total of the `Paid` payments |
|---:|---:|---:|---:|
| 2234 | 65728.992 | 638720.35 | 600354.03 |

### Part 2: Data warehouse (star schema)

**Task 5: Dimensional model**
* Business process: **charging**. State the **grain** of your fact table in one sentence.
* Design the fact table (measures) and the dimensions.
* At least one dimension must be **SCD Type 2**: the station, whose price and network change over time (rules 1 and 2). Explain why Type 1 would give wrong reports here.
* Draw the star schema and write the DDL in schema `ev_dwh`.

**Task 6: ETL**
* Load the warehouse from schema `ev` with SQL (or Python).
* Type 1 dimensions may be fully reloaded. The SCD Type 2 station dimension must be loaded **incrementally**: close the old version, insert the new one.
* The fact load must pick the station version that was valid **when the session started**.
* Add a reconciliation query that compares row counts, energy and revenue with the source.
* **Demonstrate SCD Type 2** with these steps. Use exactly these values, so that everybody has the same result:
  1. On 1 November 2026 at 09:00 (Turkey time) station 1, VoltWay Kadikoy, raises its price from 9.900 to **11.400**.
  2. After the change a new session is charged there:
     - user 1 with vehicle 1 on charger 2,
     - from 1 November 2026 10:00 to 10:30 (Turkey time),
     - 20.000 kWh, status `Completed`,
     - paid by `Credit Card` at 10:30.
  3. Run the ETL again.
  4. Show that the 204 old sessions of station 1 point to the old station version (9.900) and the new session points to the new one (11.400).
* After the demonstration the totals are:

| Charging sessions | Energy (kWh) | Total cost | Total of the `Paid` payments |
|---:|---:|---:|---:|
| 2235 | 65748.992 | 638948.35 | 600582.03 |

**Task 7: Analytic queries**
* Write one query for each reporting requirement in section 1.4 and include its output.
* Run them after the SCD Type 2 demonstration of Task 6, so the warehouse has 2235 sessions.
* **Revenue** is the total cost of the sessions whose payment is `Paid`. Over all the data it is 600582.03.

---

## 5. Deliverables

A single Markdown file, `ev_charging_solution.md`, with one section per task. Include:

1. the conceptual diagram (image or Mermaid) and the entity descriptions,
2. the logical model and your design decisions,
3. the DDL exported from drawDB (adjusted by hand where needed) and a screenshot of the diagram,
4. the load script, the check queries and their output, the row counts and the totals,
5. the star schema diagram, the grain sentence, the SCD explanation and the DWH DDL,
6. the ETL script, the reconciliation output and the SCD Type 2 demonstration output,
7. the analytic queries and their output.

## 6. Grading Checklist

- [ ] Conceptual model: all entities from section 2, relationships with cardinality, no keys/types.
- [ ] Logical model: PK and FK for every table, M:N resolved, no multi-valued columns, 3NF.
- [ ] Physical DDL runs on an empty PostgreSQL 16 database without errors.
- [ ] Money and energy use `NUMERIC`; points in time use `TIMESTAMPTZ`.
- [ ] Business rules appear as constraints (unique email, rating 1-5, status values, end after start, one payment per session, one rating per user and station).
- [ ] All the files are loaded; the row counts and the totals match section 3 and Task 4; your check queries return 0 problem rows.
- [ ] Fact grain stated; the measures are additive or explained.
- [ ] Station dimension is SCD Type 2 and the fact uses the version valid at session start.
- [ ] Reconciliation matches the source, and the totals after the SCD Type 2 demonstration match Task 6.
- [ ] Every reporting requirement has a working query; the dates and hours are in Turkey time.
