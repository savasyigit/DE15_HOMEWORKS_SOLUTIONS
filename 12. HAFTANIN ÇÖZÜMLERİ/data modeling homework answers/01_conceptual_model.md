# Answer, Task 1: Conceptual Model

## Entities

| Entity | What it tracks |
|--------|----------------|
| **Network** | A charging operator that runs stations. |
| **Station** | A charging location with an address, opening hours and a price per kWh. |
| **Charger** | One charging point at a station, with one connector type and a maximum power. |
| **User** | A driver with an account in the app. |
| **Vehicle** | An electric car registered by a user. |
| **Reservation** | A time window on a charger booked by a user for a vehicle. |
| **ChargingSession** | One vehicle charging on one charger: energy, price, cost. |
| **Payment** | The payment of one charging session. |
| **StationReview** | A user's rating and comment about a station. |
| **Trip** | A planned journey of a user with one of their vehicles. |

## Relationships

* **Network - Station:** One-to-Many (a network runs many stations; a station belongs to one network)
* **Station - Charger:** One-to-Many
* **User - Vehicle:** One-to-Many
* **User - Reservation**, **Vehicle - Reservation**, **Charger - Reservation:** One-to-Many each
* **User - ChargingSession**, **Vehicle - ChargingSession**, **Charger - ChargingSession:** One-to-Many each
* **Reservation - ChargingSession:** One-to-Zero-or-One (a reservation leads to at most one session; a session may have no reservation)
* **ChargingSession - Payment:** One-to-One
* **User - Station (rates):** Many-to-Many. A user rates many stations and a station is rated by many users. The rating itself is the **StationReview** entity, which carries the attributes of the relationship (rating, comment, date).
* **User - Trip**, **Vehicle - Trip:** One-to-Many
* **Trip - Station (stops at):** Many-to-Many, **ordered**. A trip stops at several stations in a given order, and a station appears in many trips.

## Diagram

```mermaid
erDiagram
    Network ||--o{ Station : runs
    Station ||--|{ Charger : has
    User ||--o{ Vehicle : owns
    User ||--o{ Reservation : makes
    Vehicle ||--o{ Reservation : "is reserved for"
    Charger ||--o{ Reservation : "is booked by"
    User ||--o{ ChargingSession : starts
    Vehicle ||--o{ ChargingSession : "is charged in"
    Charger ||--o{ ChargingSession : delivers
    Reservation |o--o| ChargingSession : "leads to"
    ChargingSession ||--|| Payment : "is paid by"
    User ||--o{ StationReview : writes
    Station ||--o{ StationReview : receives
    User ||--o{ Trip : plans
    Vehicle ||--o{ Trip : "is used in"
    Trip }o--o{ Station : "stops at (ordered)"
```
