import os
 
import logging
from shared_code.utils import update_sql
from datetime import datetime as dte
 
def main(inputs: dict) -> str:
    """
    Uploads results of other activity functions that conducted H+M/LC6 checks to cosmosdb and blob.
 
    Arguments:
    resultsDict {dict}: dictionary containing results of all H+M/LC6 checks conducted.
 
    """
    logging.info(f"Erso Function App: Update Load balancer for file {inputs['filename']} with status {inputs['status']} started")
    time_stamp_values = {}
    updated_insert_values = []
    if 'timestamp_query_params' in inputs.keys():
        for i, item in enumerate(inputs['query_params']):
            for key, value in inputs['timestamp_query_params'].items():
                if item == key:
                    inputs['query_params'][i] = dte.strptime(value, "%Y-%m-%d %H:%M:%S")         
            
    out = update_sql(inputs['sql_query'], (*inputs['query_params'],))
    logging.info(f"Erso Function App: Update Load balancer for file {inputs['filename']} with status {inputs['status']} completed")
    return {}