from datetime import datetime, timedelta
from airflow import DAG
from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.operators.python import PythonOperator
import pandas as pd
from sqlalchemy import create_engine
import logging

start_date = datetime(2025, 3, 11)

engine = create_engine('postgresql://train:Ankara06@postgres:5432/traindb')

default_args = {
    'owner': 'airflow',
    'start_date': start_date,
    'retries': 1,
    'retry_delay': timedelta(seconds=5)
}

def from_github_to_postgresql_staging(**kwargs):    
    base_url = kwargs['base_url']
    schema = kwargs['schema']
    table_name = kwargs['table_name']
    engine = kwargs['engine']

    df = pd.read_csv(f"{base_url}")

    df.to_sql(name=table_name, con=engine, if_exists='append', index=False, schema=schema)


with DAG('airflow_hw1_dag', default_args=default_args, schedule='@hourly', catchup=False) as dag:
    
    t1 = SQLExecuteQueryOperator(task_id='create_staging_schema', conn_id='postgresql_conn',
                          sql="CREATE SCHEMA IF NOT EXISTS staging AUTHORIZATION train;")
     
    t2 = PythonOperator(task_id='from_github_to_postgresql_staging_orders', python_callable=from_github_to_postgresql_staging, 
                        op_kwargs={'base_url': "https://raw.githubusercontent.com/erkansirin78/datasets/master/retail_db/orders.csv", 
                                   'table_name': 'orders', 'schema': 'staging', 'engine': engine })
    
    t3 = PythonOperator(task_id='from_github_to_postgresql_staging_order_items', python_callable=from_github_to_postgresql_staging, 
                        op_kwargs={'base_url': "https://raw.githubusercontent.com/erkansirin78/datasets/master/retail_db/order_items.csv", 
                                   'table_name': 'order_items', 'schema': 'staging', 'engine': engine })
    
    t4 = PythonOperator(task_id='from_github_to_postgresql_staging_products', python_callable=from_github_to_postgresql_staging, 
                        op_kwargs={'base_url': "https://raw.githubusercontent.com/erkansirin78/datasets/master/retail_db/products.csv", 
                                   'table_name': 'products' , 'schema': 'staging', 'engine': engine})
    
    t5 = SQLExecuteQueryOperator(task_id='create_serving_schema', conn_id='postgresql_conn',
                          sql="CREATE SCHEMA IF NOT EXISTS serving AUTHORIZATION train;")
    
    t6 = SQLExecuteQueryOperator(task_id='create_v_product_status_track', conn_id='postgresql_conn',
                          sql="""
                                create or replace view serving.v_product_status_track as 
                                select * from staging.order_items oi 
                                join staging.orders o on oi."orderItemOrderId" = o."orderId" 
                                join staging.products p on oi."orderItemProductId" = p."productId" 
                            """)

    t1 >> t2 >> t3 >> t4 >> t5 >> t6