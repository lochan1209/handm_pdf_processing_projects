import json
import logging
from azure.storage.blob import BlobServiceClient, ContainerClient
import os
import json
import pandas as pd
from datetime import date, datetime
from shared_code.pull_metadata_lb import *
import pyodbc
import time
import datetime as dt
import copy
from rules_lb.rules import *
from shared_code.utils import *
import time
 
class Erso_LB:
    def __init__(self, config_file_pth, run_id):
        with open(config_file_pth, 'r') as file:
            self.config = json.load(file)
            self.run_id = run_id
            
    def run(self, input_files_df):
        config = self.config
        run_id =self.run_id
        execution_date = date.today()
        execution_datetime = datetime.now()
        # execution_datetime1 = execution_datetime.strftime("%Y-%m-%d %H:%M:%S")
        
        
        weekday = execution_date.weekday()
 
        if weekday == 5 or weekday == 6:
            weekday = 'weekends'
        else:
            weekday = 'weekdays'
        
        current_time = execution_datetime.time()
        scale_out_concurrency = 1
        metadata_enabled = config['metadata_enabled']
        config_weekdays = config['scale-out'][weekday]
        for conf in config_weekdays:
            start_time = datetime.strptime(conf.get('start-time', '00:00:00'), "%H:%M:%S").time()
            end_time = datetime.strptime(conf['end-time'], "%H:%M:%S").time()
            if current_time >=start_time and current_time <end_time:
                scale_out_concurrency = conf['concurrency']
                # print('scale_out_concurrency', scale_out_concurrency)
 
        files_scan_master_orch = config["files_scan_master_orch"]
 
        select_qry = "SELECT [filename], [file_size_in_mb], [nnbContract_name], [nnbDoc_contractID], [nnbDoc_docType], [nnbDoc_docSubType], [execution_datetime], [run_id] FROM [h_m_load_balancer].[load_balancer_erso]  where status != 'COMPLETED' and error is null"
 
        sql_conn_str=os.environ.get("SQL_CONNECTION_STRING")
        cnxn = pyodbc.connect(sql_conn_str)
        cursor = cnxn.cursor()          
        cursor.execute(select_qry)
        rows = cursor.fetchall()
        running_files = len(rows)
        logging.info(f"Erso running_files for run_id {run_id}:: {running_files}")
        cursor.close()
        logging.info(f"Erso for run_id {run_id} scale_out_concurrency:: {scale_out_concurrency}")
        if running_files >0:
            file_timeout_in_seconds = config["file_timeout_in_seconds"]
            for rr in rows:
                if (execution_datetime- rr[6]).total_seconds() > file_timeout_in_seconds:
                    file_timeout_in_hrs = file_timeout_in_seconds/3600
                    query = f"UPDATE [h_m_load_balancer].[load_balancer_erso] set status = 'COMPLETED', error = 'file stuck for greater than {file_timeout_in_hrs} hrs' WHERE filename = ? and status !='COMPLETED' and run_id = ?"
                    parameters = (rr[0], rr[7])
                    _ = update_sql(query, parameters)
                    running_files = running_files - 1
        if running_files >= scale_out_concurrency:
            # print(f"Load Balancer with run_id '{run_id}': Function app is running on full capacity and no config rules applied")
            logging.info(f"Load Balancer with run_id '{run_id}': ERSO Function app is running on full capacity and no config rules applied")
            return
        else:
            scale_out_concurrency = scale_out_concurrency - running_files
 
        # running_files_lst = []
        temp_doc_type = {}
        temp_subdoc_type = {}
        temp_file_size_priority_mb = {}
        if config["file-size-priority-mb"]["is_enabled"] == "True":
            file_size_priority_mb = config["file-size-priority-mb"]['values']
            
        for row in rows:
            if config["file-size-priority-mb"]["is_enabled"] == "True":
                mb_cat = priority_size_category(row[1], file_size_priority_mb)
                temp_file_size_priority_mb.update({mb_cat: temp_file_size_priority_mb.get(mb_cat, 0) + 1})
            if config['metadata_enabled'] == 'True':   
                if row[2] != None:
                    temp_doc_type.update({row[4]: temp_doc_type.get(row[4], 0) + 1}) 
                    temp_subdoc_type.update({row[5]: temp_subdoc_type.get(row[5], 0) + 1})
                else:
                    temp_metadata = pull_metadata(row[0])
                    temp_doc_type.update({temp_metadata['nnbDoc_docType']: temp_doc_type.get(temp_metadata['nnbDoc_docType'], 0) + 1}) 
                    temp_subdoc_type.update({temp_metadata['nnbDoc_docSubType']: temp_subdoc_type.get(temp_metadata['nnbDoc_docSubType'], 0) + 1})
 
        if config["file-size-priority-mb"]["is_enabled"] == "True":
            file_size_priority_mb = calc_queue_file_size_priority_mb(file_size_priority_mb, temp_file_size_priority_mb)
 
        if config["max_concurrency_document-type"]["is_enabled"] == "True":
            max_concurrency_document_type_conf = calculate_queue_max_concurrency_document_type_subtype_conf(config, "max_concurrency_document-type", temp_doc_type)
 
        if config["max_concurrency_document-subtype"]["is_enabled"] == "True":
            max_concurrency_document_subtype_conf = calculate_queue_max_concurrency_document_type_subtype_conf(config, "max_concurrency_document-subtype", temp_subdoc_type)
                
        blob_connection_string = os.environ["STORAGE_CONN_STR"]
        input_files_df = input_files_df.iloc[:files_scan_master_orch]
        
        overide_flg = 0
        if config['override_rules']['is_enabled'] == "True":
            overide_flg, input_files_df, overide_df = rule_override(config, input_files_df, overide_flg, scale_out_concurrency)
        
        disable_flg = 0
        if overide_flg ==0:   
            input_files_df['rank'] = range(1, len(input_files_df) + 1)      
            if execution_datetime.time() >= datetime.strptime(config['disable_rules']['start_time'], "%H:%M:%S").time() and config['disable_rules']['is_enabled'] == 'True':
                input_files_df = input_files_df.iloc[:scale_out_concurrency] 
                disable_flg = 1
                # return input_files_df
            metadata_cols = ['fk_metadata',"nnbDoc_id","nnbDoc_revisionID", "nnbDoc_contractID","nnbContract_name","nnbDoc_docType","nnbDoc_docSubType", "nnbDoc_modifiedDate"]
            if metadata_enabled == "True" and len(input_files_df) !=0:
                # input_files_df[metadata_cols] = input_files_df.apply(lambda row: pull_metadata(row['file_nm']), axis='columns', result_type='expand')
                input_files_df[metadata_cols] = input_files_df['file_nm'].apply(lambda x: pd.Series(pull_metadata(x)))
            else:
                for col in metadata_cols:
                    input_files_df[col] = None
            
            # logging.info(f'input_data_dic: {input_data_dic}')
            
            
 
            source_container = os.environ.get('SOURCE_CONTAINER')
            destination_container = os.environ.get('DESTINATION_CONTAINER')
            if disable_flg == 1:    
                if config["document-type-priority"]["is_enabled"] == "True":
                    doc_type_sorter_conf = config["document-type-priority"]['values']
                    input_files_df = rule_doc_sub_doc_priority(input_files_df, doc_type_sorter_conf, 'nnbDoc_docType')
                
                if config["document-subtype-priority"]["is_enabled"] == "True":
                    doc_subtype_sorter_conf = config["document-subtype-priority"]['values']
                    input_files_df = rule_doc_sub_doc_priority(input_files_df, doc_subtype_sorter_conf, 'nnbDoc_docSubType')
                    
                
                if config["file-size-priority-mb"]["is_enabled"] == "True":
                    # file_size_priority_mb = config["file-size-priority-mb"]['values']
                    # print('file_size_priority_mb', file_size_priority_mb)
                    input_files_df = rule_file_size_priority_mb(input_files_df, file_size_priority_mb)
                
                if config["max_concurrency_document-type"]["is_enabled"] == "True":
                    # max_concurrency_document_type_conf = config["max_concurrency_document-type"]['values']   
                    input_files_df = rule_max_concurrency_doc_sub_doc_type(input_files_df, max_concurrency_document_type_conf, 'nnbDoc_docType')
                
                if config["max_concurrency_document-subtype"]["is_enabled"] == "True":
                    # max_concurrency_document_subtype_conf = config["max_concurrency_document-subtype"]['values']   
                    input_files_df = rule_max_concurrency_doc_sub_doc_type(input_files_df, max_concurrency_document_subtype_conf, 'nnbDoc_docSubType')
                    
            if config['override_rules']['is_enabled'] == "True" and overide_flg == 0:
                input_files_df = overide_df.append(input_files_df, ignore_index=True)
            
        lb_df = input_files_df.iloc[:scale_out_concurrency]
        # print(lb_df.head(100))
        insert_rows = 0
        sql_conn_str=os.environ["SQL_CONNECTION_STRING"] 
        cnxn = pyodbc.connect(sql_conn_str)
        cursor = cnxn.cursor()
        for index, row in lb_df.iterrows():
            blob_service_client = BlobServiceClient.from_connection_string(blob_connection_string)
            # time.sleep(60)
            mv, copy_time_in_seconds, copy_completion_time = move_blob(blob_service_client, source_container, destination_container, row['tc_file_nm'], row['file_nm'])
 
            if mv != 'completed':
                error = mv
            else:
                error = None
            lb_tot_time = (datetime.now() - execution_datetime).total_seconds()
            lb_tot_time = convert_float_error(lb_tot_time)
            copy_time_in_seconds = convert_float_error(copy_time_in_seconds)
            insert_row = (row['tc_file_nm'], row['file_nm'], row['fk_metadata'], row['nnbDoc_id'], row['nnbDoc_revisionID'], row['nnbDoc_contractID'], row['nnbContract_name'], row['nnbDoc_docType'], row['nnbDoc_docSubType'], row['nnbDoc_modifiedDate'], row['size'], row['datetime'], 'OPEN', copy_time_in_seconds, copy_completion_time, error, execution_datetime, run_id, execution_date, 'seconds' )
            # print((row['file_nm'], row['fk_metadata'], row['nnbDoc_id'], row['nnbDoc_revisionID'], row['nnbDoc_contractID'], row['nnbContract_name'], row['nnbDoc_docType'], row['nnbDoc_docSubType'], row['nnbDoc_modifiedDate'], row['size'], row['datetime'], 'OPEN', copy_time_in_seconds, copy_completion_time, error, execution_datetime, run_id, execution_date, 'seconds' ))
            logging.info(f"Load Balancer with run_id for Erso: {run_id}  insert_row= {insert_row}")
            insert_qry = f"INSERT INTO h_m_load_balancer.load_balancer_erso (tc_filename, filename, fk_metadata, nnbDoc_id, nnbDoc_revisionID, nnbDoc_contractID, nnbContract_name, nnbDoc_docType, nnbDoc_docSubType, nnbDoc_modifiedDate, file_size_in_mb, staging_blob_arrival_time, status, blob_copy_time, actual_blob_arrival_time, error, execution_datetime, run_id, execution_date, time_measure, load_balancer_time) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {lb_tot_time})"
            logging.info(f"Load Balancer with run_id for Erso: {run_id}  insert_query= {insert_qry}")
            cursor.execute(insert_qry, insert_row)
            cursor.commit()
            insert_rows = insert_rows + 1
        cursor.close()
 
            
        if insert_rows >=1 :   
            logging.info(f"Load Balancer with run_id '{run_id}': pushed {insert_rows} files for processing through ERSO Function app")
        else: 
            logging.info(f"Load Balancer with run_id '{run_id}': ERSO Function app is running on full capacity determined after config rules applied")