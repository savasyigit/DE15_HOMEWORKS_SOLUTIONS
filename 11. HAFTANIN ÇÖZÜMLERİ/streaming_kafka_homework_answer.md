# Answer: Spark Structured Streaming, Kafka Source → Kafka Sink

```
data-generator (host) ──> kafka: iot-temp-raw ──> spark (enrich) ──> kafka: iot-temp-enriched ──> console consumer
```

## Environment

This answer runs on the `03_pyspark/docker/00_spark_compose` stack (`docker compose up -d` in that folder):

| Service | Used for | Address |
|---------|----------|---------|
| `kafka` (Apache Kafka 4.1.2) | both topics | from other containers: `kafka:29092`; from your machine: `localhost:9092` |
| `spark` (Spark 4.1.4, Scala 2.13) | the streaming app | `docker exec -it spark ...` |
| `rustfs` (S3 compatible) | the checkpoint | `http://rustfs:9000`, user `dataops`, password `Ankara06` |

Kafka has two listeners. The Spark app runs **inside** the `spark` container, so it connects to `kafka:29092`. The data-generator runs on **your machine**, so it connects to `localhost:9092`.

The checkpoint goes to the `datasets` bucket in RustFS. If the bucket does not exist yet, create it in the RustFS UI (<http://localhost:9001>, `dataops` / `Ankara06`).

## 1. Create the topics (terminal-1)

```bash
docker exec -it kafka /opt/kafka/bin/kafka-topics.sh \
--bootstrap-server localhost:9092 \
--create --topic iot-temp-raw \
--partitions 5 --replication-factor 1

docker exec -it kafka /opt/kafka/bin/kafka-topics.sh \
--bootstrap-server localhost:9092 \
--create --topic iot-temp-enriched \
--partitions 5 --replication-factor 1
```

These commands run inside the `kafka` container, where `localhost:9092` is the broker itself.

## 2. Streaming application

Save it as `00_spark_compose/spark/examples/streaming_kafka_hw/streaming_kafka_homework_answer.py`. That folder is mounted into the `spark` container as `/opt/examples`.

```python
from pyspark.sql import SparkSession, functions as F

# RustFS (S3) settings for the checkpoint
spark = (SparkSession.builder
         .appName("Streaming IOT-temp Kafka to Kafka")
         .config("spark.hadoop.fs.s3a.access.key", "dataops")
         .config("spark.hadoop.fs.s3a.secret.key", "Ankara06")
         .config("spark.hadoop.fs.s3a.path.style.access", True)
         .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
         .config("spark.hadoop.fs.s3a.endpoint", "http://rustfs:9000")
         .getOrCreate())

spark.sparkContext.setLogLevel("ERROR")
print("spark.version", spark.version)

# 1. Source: Kafka topic iot-temp-raw (Spark runs inside docker, so it uses the INTERNAL listener)
raw = (spark.readStream
       .format("kafka")
       .option("kafka.bootstrap.servers", "kafka:29092")
       .option("subscribe", "iot-temp-raw")
       .load())

# 2. Deserialize: Kafka key and value are bytes; keep the Kafka metadata columns too
messages = raw.selectExpr("CAST(key AS STRING) AS key", "CAST(value AS STRING) AS value",
                          "topic", "partition", "offset", "timestamp")

# 3. Parse the CSV value into the original columns; "/" in a column name is replaced by "_"
#    value example: __export__.temp_log_196134_bd201015,Room Admin,08-12-2018 09:30,29,In
fields = F.split(F.col("value"), ",")
parsed = (messages
          .withColumn("id", fields[0])
          .withColumn("room_id_id", fields[1])      # room_id/id
          .withColumn("noted_date", fields[2])
          .withColumn("temp", fields[3])
          .withColumn("out_in", fields[4])          # out/in
          .drop("value"))

# 4. Event time: noted_date is "dd-MM-yyyy HH:mm" (HH = 24-hour clock)
enriched = (parsed
            .withColumn("noted_date", F.to_timestamp("noted_date", "dd-MM-yyyy HH:mm"))
            .withColumn("event_year", F.year("noted_date"))
            .withColumn("event_month", F.month("noted_date"))
            .withColumn("event_day", F.dayofweek("noted_date")))   # 1 = Sunday ... 7 = Saturday

# 5. Serialize: the Kafka sink needs a string "value" (and optionally "key")
output = enriched.select(
    "key",
    F.concat_ws(",", *[F.col(c).cast("string") for c in enriched.columns]).alias("value"))

# 6. Sink: Kafka topic iot-temp-enriched; the Kafka sink requires a checkpoint
query = (output.writeStream
         .format("kafka")
         .option("kafka.bootstrap.servers", "kafka:29092")
         .option("topic", "iot-temp-enriched")
         .option("checkpointLocation", "s3a://datasets/checkpoints/streaming_kafka_hw")
         .start())

query.awaitTermination()
```

## 3. Start the application (terminal-2)

Spark 4.1.4 is built with Scala 2.13, so the Kafka connector is `spark-sql-kafka-0-10_2.13:4.1.4`. The S3 jars are already in the image.

```bash
docker exec -it spark spark-submit \
--master "local[*]" \
--packages org.apache.spark:spark-sql-kafka-0-10_2.13:4.1.4 \
/opt/examples/streaming_kafka_hw/streaming_kafka_homework_answer.py
```

Wait until `spark.version 4.1.4` is printed and the app keeps running.

## 4. Produce raw data (terminal-3, on your machine)

In the data-generator folder, with its virtual environment active:

```bash
wget https://github.com/erkansirin78/datasets/raw/master/IOT-temp.csv.zip
unzip IOT-temp.csv.zip

python dataframe_to_kafka.py -b localhost:9092 -t iot-temp-raw -i IOT-temp.csv -rst 0.5
```

Each row becomes one message: the key is the row number, the value is the CSV line. `-rst 0.5` sends one row every half second.

## 5. Watch the enriched topic (terminal-4)

```bash
docker exec -it kafka /opt/kafka/bin/kafka-console-consumer.sh \
--bootstrap-server localhost:9092 \
--topic iot-temp-enriched
```

Expected output (the order differs across partitions):

```text
0,iot-temp-raw,1,0,2024-02-15 18:53:30.023,__export__.temp_log_196134_bd201015,Room Admin,2018-12-08 09:30:00,29,In,2018,12,7
2,iot-temp-raw,3,0,2024-02-15 18:53:31.233,__export__.temp_log_196127_522915e3,Room Admin,2018-12-08 09:29:00,41,Out,2018,12,7
3,iot-temp-raw,3,1,2024-02-15 18:53:31.748,__export__.temp_log_196128_be0919cf,Room Admin,2018-12-08 09:29:00,41,Out,2018,12,7
4,iot-temp-raw,3,2,2024-02-15 18:53:32.254,__export__.temp_log_196126_d30b72fb,Room Admin,2018-12-08 09:29:00,31,In,2018,12,7
1,iot-temp-raw,4,0,2024-02-15 18:53:30.565,__export__.temp_log_196131_7bca51bc,Room Admin,2018-12-08 09:30:00,29,In,2018,12,7
```

Each value is: Kafka metadata (`key`, `topic`, `partition`, `offset`, `timestamp`), the business columns (`id`, `room_id_id`, `noted_date`, `temp`, `out_in`) and the event-time columns (`event_year`, `event_month`, `event_day`). 8 December 2018 was a Saturday, so `event_day` is 7.

## Start over

Stop the app and the producer with Ctrl+C, then delete the checkpoint and the topics. Without deleting the checkpoint, a restarted app continues from the offsets it already processed.

```bash
docker exec -it kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic iot-temp-raw
docker exec -it kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic iot-temp-enriched
```

The checkpoint is the folder `checkpoints/streaming_kafka_hw` in the `datasets` bucket; delete it in the RustFS UI.
