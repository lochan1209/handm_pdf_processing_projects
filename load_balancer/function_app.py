import logging
import azure.functions as func
from azure.storage.blob import BlobServiceClient, ContainerClient
import os
import json
import pandas as pd
from datetime import date, datetime
from shared_code.pull_metadata_lb import pull_metadata
import pyodbc
import time
import datetime as dt
import copy
from rules_lb.rules  import *
from evalidator_lb.load_balancer_evalidator import *
from erso_lb.load_balancer_erso import *
from shared_code.utils import *
app = func.FunctionApp()
 
@app.timer_trigger(schedule="*/15 * * * * *", arg_name="myTimer", run_on_startup=False,
              use_monitor=True)
def load_balancer(myTimer: func.TimerRequest) -> None: 
    execution_datetime = datetime.now()
    run_id = int(execution_datetime.timestamp())
    logging.info(f"lb started for run_id {run_id} started at {dt.datetime.now()}")
    container_name_input = os.environ.get("SOURCE_CONTAINER")
    blob_connection_string = os.environ.get("STORAGE_CONN_STR")
    containerClientInput = ContainerClient.from_connection_string(conn_str=blob_connection_string, container_name= container_name_input)   
    input_obj = containerClientInput.list_blobs()
 
    file_nm = []
    tc_file_nm = []
    timestamp = []
    size = []
    file_type = []
 
    for blob in input_obj:
        if blob.name.endswith(('.pdf', '.PDF')):
            file_type.append('pdf')
            tc_file_nm.append(blob.name)
            file_nm.append(preprocess_file_nm(blob.name))
            timestamp.append((blob.last_modified).replace(tzinfo=None))
            size.append(blob.size/ (1024 * 1024))
        if blob.name.endswith('.json'):
            file_type.append('json')
            tc_file_nm.append(blob.name)
            file_nm.append(preprocess_file_nm(blob.name))
            timestamp.append((blob.last_modified).replace(tzinfo=None))
            size.append(blob.size/ (1024 * 1024))
            
    input_data_dic = {'file_nm': file_nm,
                    'tc_file_nm': tc_file_nm,
                    'datetime': timestamp,
                    'file_type': file_type,
                    'size': size}
    input_files_df = pd.DataFrame(input_data_dic)
    input_files_df.sort_values(by='datetime', inplace=True)
    evalidator_df = input_files_df.loc[input_files_df['file_type'] == 'pdf']
    logging.info(f"Load balancer with run_id '{run_id}': started for Evalidator")
    evalidator = Evalidator_LB("./config_lb/config_evalidator.json", run_id)
 
    try:
        evalidator.run(evalidator_df)
    except Exception as e:
        logging.info(f"Load balancer with run_id '{run_id}': failed for Evalidator with error {str(e)}")
 
    logging.info(f"Load balancer with run_id '{run_id}': completed for Evalidator")
 
    erso_df = input_files_df.loc[input_files_df['file_type'] == 'json']
    logging.info(f"Load balancer with run_id '{run_id}': started for Erso")
    erso = Erso_LB("./config_lb/config_erso.json", run_id)
    try:
        erso.run(erso_df)
    except Exception as e:
       logging.info(f"Load balancer with run_id '{run_id}': failed for Erso with error {str(e)}")
    logging.info(f"Load balancer with run_id '{run_id}': completed for Erso")