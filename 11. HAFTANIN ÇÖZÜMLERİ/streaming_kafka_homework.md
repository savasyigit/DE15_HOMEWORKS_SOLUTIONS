# Week 9 Homework — Spark Structured Streaming: Kafka Source → Kafka Sink

## Objective
Build a Spark Structured Streaming application that continuously consumes IoT temperature messages from a Kafka topic, enriches each record with event-time columns derived from `noted_date`, and writes the enriched stream back to a second Kafka topic.

## Environment
- **Stack**: a Spark + Kafka environment (Kafka broker reachable at `kafka:9092`, a `spark` container with `spark-submit`).
- **Dataset**: [IOT-temp.csv.zip](https://github.com/erkansirin78/datasets/raw/master/IOT-temp.csv.zip)
- **Source**: Kafka topic `iot-temp-raw` (CSV-formatted values produced by `dataframe_to_kafka.py`).
- **Sink**: Kafka topic `iot-temp-enriched` (CSV-formatted values).

## Tasks

### 1. Create the Kafka topics
Create both topics on the broker before the producer or the streaming app starts:
- `iot-temp-raw` — partitions: 5, replication-factor: 1
- `iot-temp-enriched` — partitions: 5, replication-factor: 1

### 2. Produce raw data into `iot-temp-raw`
Use the **data-generator** (`dataframe_to_kafka.py`) to push the `IOT-temp.csv` rows row-by-row into the `iot-temp-raw` topic, so the stream has something to consume batch by batch.

### 3. Build the streaming application
Develop a Spark Structured Streaming app that:
- Reads from the **Kafka source** `iot-temp-raw` (`kafka.bootstrap.servers=kafka:9092`).
- Deserialises `key` and `value` as strings, and also exposes the Kafka metadata columns `topic`, `partition`, `offset`, `timestamp`.
- Parses the CSV `value` into the original columns: `id`, `room_id/id`, `noted_date`, `temp`, `out/in`.
- Sanitises the column names that contain `/`:
  - `room_id/id` → `room_id_id`
  - `out/in` → `out_in`
- Parses `noted_date` (format `dd-MM-yyyy HH:mm`) into a real timestamp column.
- Adds event-time columns derived from the parsed timestamp:
  - `event_year`
  - `event_month`
  - `event_day` (day of week)
- Packs the enriched record back into a single CSV string and writes it to the Kafka topic `iot-temp-enriched` as the `value`.
- Uses a `checkpointLocation` (the Kafka sink requires one).

### 4. Verify with a Kafka console consumer
While the producer and the streaming app are running, consume `iot-temp-enriched` from a console consumer to confirm the enriched records arrive.

## Sample input (`iot-temp-raw` values)
```text
id,room_id/id,noted_date,temp,out/in
__export__.temp_log_196134_bd201015,Room Admin,08-12-2018 09:30,29,In
__export__.temp_log_196131_7bca51bc,Room Admin,08-12-2018 09:30,29,In
__export__.temp_log_196127_522915e3,Room Admin,08-12-2018 09:29,41,Out
__export__.temp_log_196128_be0919cf,Room Admin,08-12-2018 09:29,41,Out
```

## Expected console-consumer output on `iot-temp-enriched`
The order may differ across partitions; the shape of each enriched value matters:
```text
0,iot-temp-raw,1,0,2024-02-15 18:53:30.023,__export__.temp_log_196134_bd201015,Room Admin,2018-12-08 09:30:00,29,In,2018,12,7
2,iot-temp-raw,3,0,2024-02-15 18:53:31.233,__export__.temp_log_196127_522915e3,Room Admin,2018-12-08 09:29:00,41,Out,2018,12,7
3,iot-temp-raw,3,1,2024-02-15 18:53:31.748,__export__.temp_log_196128_be0919cf,Room Admin,2018-12-08 09:29:00,41,Out,2018,12,7
1,iot-temp-raw,4,0,2024-02-15 18:53:30.565,__export__.temp_log_196131_7bca51bc,Room Admin,2018-12-08 09:30:00,29,In,2018,12,7
```
Each enriched value carries, in order: the Kafka metadata (`key`, `topic`, `partition`, `offset`, `timestamp`), the sanitised business columns (`id`, `room_id_id`, parsed `noted_date`, `temp`, `out_in`), and the derived event-time columns (`event_year`, `event_month`, `event_day`).

## Deliverables
Submit a single Markdown file `streaming_kafka_homework_solution.md` containing, in order:

1. The exact commands used to **create** the `iot-temp-raw` and `iot-temp-enriched` topics.
2. The exact `dataframe_to_kafka.py` command used to push `IOT-temp.csv` into `iot-temp-raw`.
3. The full source of your Spark Structured Streaming application.
4. The `spark-submit` command, including the `--packages org.apache.spark:spark-sql-kafka-0-10_<scala>:<spark>` coordinate matching your Spark version.
5. The `kafka-console-consumer.sh` command used to verify `iot-temp-enriched`, plus a copy of at least a few enriched messages it printed.
