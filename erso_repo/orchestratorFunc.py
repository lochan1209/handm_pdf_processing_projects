import os
import json
import azure.functions as func
import azure.durable_functions as df
import datetime
from azure.cosmos import CosmosClient
import pyodbc
import logging
import time
from datetime import date
from shared_code.utils import blob_download_from_container, blob_download_as_bytes, blob_download, does_blob_exists
import copy
import datetime as dt
 
 
def orchestrator_function(context: df.DurableOrchestrationContext):
    """
    Orchestrator function which is a part of the Durable Function and calls the activity functions in a fan out/fan in pattern. 
    Results are collated and then uploaded to cosmos and blob via the 'upload' activity function.
 
    Arguments:
    context {DurableOrchestrationContext}: Provided by the starter (client) function
    """
    # Pull file name of blob that triggered orchestration and pass to activity functions
    starter_input=context.get_input()
    orch_start_time = context.current_utc_datetime
    metadata = {}
    metadata_erso_json = {}
    metadata_rowid_s6_true = None
    evalidator_fk = None
    
    try:
        # orch_start_time = context.current_utc_datetime
        logging.info(f"ERSO phase started for {starter_input}")
        sql_query_update =  "UPDATE [h_m_load_balancer].[load_balancer_erso] set orch_start_time = ?, status = 'RUNNING', queue_waiting_time = DATEDIFF(second, staging_blob_arrival_time, ?) where filename = ? and error is null and status = 'TRIGGERED'"
        update_lb_running = yield context.call_activity('update_lb', {'sql_query': sql_query_update, 'query_params': ['time_param1', 'time_param2', starter_input], 'timestamp_query_params': {'time_param1': orch_start_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param2': orch_start_time.strftime("%Y-%m-%d %H:%M:%S")}, 'status': 'RUNNING', 'filename': starter_input})
        metadata=yield context.call_activity('pullMetadata',starter_input)
        logging.info(f"** ** ** pulled meta data {metadata} ** ** ** " )
        # eRSO json 
        # TODO ---- this set of conditions need refinement mainly on doc_type what constitutes a drawing vs a doc?
        # TODO ---- need to work for void documents
        is_hk8010 = 'HK8010' in metadata["nnbDoc_contractID"]
        if '.json' in starter_input and metadata['nnbDoc_docType'] != 'Drawing' and metadata['nnbDoc_LTQR'] == 'True' and not is_hk8010:
            today = date.today()
            metadata['execution_datetime'] = orch_start_time.strftime("%Y-%m-%d %H:%M:%S")
            metadata['execution_date'] = today.strftime('%d %B %Y')
            metadata['filename'] = starter_input
            metadata['time_measure'] = 'seconds'
            json_file_name = starter_input.rsplit('.', 1)[0] 
            metadata_rowid_s6_true = json_file_name.rsplit('_', 1)[-1]
            actual_pdf_file_name = json_file_name.rsplit('_', 1)[0]
            metadata['nnbDoc_title'] = '' if metadata['nnbDoc_title'] == None else metadata['nnbDoc_title']
            metadata['nnbDoc_desc'] = '' if metadata['nnbDoc_desc'] == None else metadata['nnbDoc_desc']
            metadata['nnbDoc_ECS'] = '' if metadata['nnbDoc_ECS'] == None else metadata['nnbDoc_ECS']
 
            metadata['blobName'] = actual_pdf_file_name+'.pdf'
 
            evalidator_sql_query="SELECT u.Pk, U.file_size_in_mb, U.total_pages FROM [h_m_monitor].[h_m_monitor_evalidator] u WHERE u.[RowID] = '" + metadata_rowid_s6_true + "'"
            evalidator_sql = yield context.call_activity('extract_sql_evalidator', {'sql_query': evalidator_sql_query, 'filename': starter_input})
            evalidator_fk = evalidator_sql['evalidator_fk']
            total_pages = evalidator_sql['total_pages']
 
 
            erso_json_name = f"{metadata['nnbDoc_id']}/{metadata['nnbDoc_revisionID']}/{actual_pdf_file_name}-erso_ocr.json"
            
            metadata_erso_json = yield context.call_activity('tesseractOCR', {'metadata': metadata, 'erso_json_name':erso_json_name})
            metadata_erso_json.update(metadata)
            scanned_pages = metadata_erso_json['scanned_pages_count']
            file_pdf_size_in_mb = metadata_erso_json['file_size_in_MB']
            total_pages = metadata_erso_json['page_count']
            insert_dict_temp = {}
            results_dict_temp = {}
                            
            nnbDoc_legiblePrintCheck = yield context.call_activity('printWriteLegibility',  metadata_erso_json)
            illegible_pages = nnbDoc_legiblePrintCheck['illegible_pages']
            metadata_erso_json['illegible_pages'] = illegible_pages
            nnbDoc_legiblePrintCheck.pop('illegible_pages', None)
            nnbDoc_scanQualityCheck = yield context.call_activity('scan_quality_drawing_non_drawing_check',  metadata_erso_json)
            nnbDoc_scanQualityCheck.pop('illegible_pages', None)
            
            insert_dict_temp = {
                'nnbDoc_legiblePrintCheck': (nnbDoc_legiblePrintCheck['comment'] + nnbDoc_legiblePrintCheck['documentReferenceValue'])[0:250], 'nnbDoc_legiblePrintCheck_time': nnbDoc_legiblePrintCheck['time'],
                'nnbDoc_scanQualityCheck': (nnbDoc_scanQualityCheck['comment'] + nnbDoc_scanQualityCheck['documentReferenceValue'])[0:250], 'nnbDoc_scanQualityCheck_time': nnbDoc_scanQualityCheck['time']
            }
            nnbDoc_legiblePrintCheck.pop('time', None)
            nnbDoc_scanQualityCheck.pop('time', None)
            results_dict_temp = {
                'nnbDoc_legiblePrintCheck': nnbDoc_legiblePrintCheck,
                'nnbDoc_scanQualityCheck': nnbDoc_scanQualityCheck
            }
            
            nnbDoc_languageDetectionChecks = yield context.call_activity('lang_detect_check',  metadata_erso_json)      
 
            nnbDoc_ecsCodesCheck = yield context.call_activity('erso_ecs_code_check',  metadata_erso_json)
            
            nnbDoc_sectionOrderCheck, nnbDoc_bookmarksCheck = yield context.call_activity('table_of_contents_bookmarks_check',  metadata_erso_json) 
 
            metadata_erso_json['toc_all_pages'] = nnbDoc_sectionOrderCheck['toc_all_pages']
            metadata_erso_json['toc_bad_pages'] = nnbDoc_sectionOrderCheck['toc_bad_pages']
            
            nnbDoc_sectionOrderCheck.pop('toc_all_pages', None)
            nnbDoc_sectionOrderCheck.pop('toc_bad_pages', None)
 
            
            nnbDoc_blankPagesCheck = yield context.call_activity('blank_page_check',  metadata_erso_json)
 
            nnbDoc_revisionIdCheck = yield context.call_activity('revisionOfReferenceCheck',  metadata_erso_json)
 
            nnbDoc_ltqrCheck = yield context.call_activity('LTQR_id_check',  metadata_erso_json)
 
            nnbDoc_missingSignaturesCheck,nnbDoc_missingDatesCheck, nnbDoc_missingNamesCheck  = yield context.call_activity('missing_signatures_names_dates',  metadata_erso_json)
            
            # Remove 'page_content' key from all pages in metadata
            for key in list(metadata_erso_json.keys()):
                if key.startswith('page') :
                    if(isinstance(metadata_erso_json[key],dict)):
                        metadata_erso_json[key].pop('page_content')
                        metadata_erso_json[key].pop('pytesseract_img_to_data')
 
            nnbDoc_correctionsCheck = yield context.call_activity('manual_correction', metadata_erso_json)
            
            nnbDoc_blankFieldsCheck = yield context.call_activity('blank_fields_check',  metadata_erso_json)
                        
            nnbDoc_imageBlockCheck = yield context.call_activity('signature_validation_check',  metadata_erso_json)
            
            nnbDoc_pageOrientationCheck = yield context.call_activity('page_orientation_check',  metadata_erso_json)
            
            insert_dict = {
                    #'nnbDoc_languageDetectionChecks': (nnbDoc_languageDetectionChecks['comment'] + nnbDoc_languageDetectionChecks['documentReferenceValue'])[0:250], 'nnbDoc_languageDetectionChecks_time': nnbDoc_languageDetectionChecks['time'],\ 
                    'nnbDoc_ltqrCheck': (nnbDoc_ltqrCheck['comment']+nnbDoc_ltqrCheck['documentReferenceValue'])[0:250], 'nnbDoc_ltqrCheck_time': nnbDoc_ltqrCheck['time'],\
                    'nnbDoc_languageDetectionChecks': (nnbDoc_languageDetectionChecks['comment'] + nnbDoc_languageDetectionChecks['documentReferenceValue'])[0:250], 'nnbDoc_languageDetectionChecks_time': nnbDoc_languageDetectionChecks['time'],\
                    'nnbDoc_ecsCodesCheck': (nnbDoc_ecsCodesCheck['comment'] + nnbDoc_ecsCodesCheck['documentReferenceValue'])[0:250], 'nnbDoc_ecsCodesCheck_time': nnbDoc_ecsCodesCheck['time'],\
                    # 'nnbDoc_documentNameCheck': nnbDoc_documentNameCheck['comment'][0:250], 'nnbDoc_documentNameCheck_time': nnbDoc_pageOrientationCheck['time'],\
                    'nnbDoc_pageOrientationCheck': (nnbDoc_pageOrientationCheck['comment'] + nnbDoc_pageOrientationCheck['documentReferenceValue'])[0:250], 'nnbDoc_pageOrientationCheck_time': nnbDoc_pageOrientationCheck['time'],\
                    'nnbDoc_revisionIdCheck': (nnbDoc_revisionIdCheck['comment']+ nnbDoc_revisionIdCheck['documentReferenceValue'])[0:250], 'nnbDoc_revisionIdCheck_time': nnbDoc_revisionIdCheck['time'],\
                    # 'nnbDoc_hpcNumberCheck': nnbDoc_hpcNumberCheck['comment'][0:250], 'nnbDoc_hpcNumberCheck_time': nnbDoc_hpcNumberCheck['time'],\
                    'nnbDoc_bookmarkCheck': (nnbDoc_bookmarksCheck['comment'] + nnbDoc_bookmarksCheck['documentReferenceValue'])[0:250], 'nnbDoc_bookmarkCheck_time': nnbDoc_bookmarksCheck['time'],\
                    'nnbDoc_sectionOrderCheck': (nnbDoc_sectionOrderCheck['comment'] + nnbDoc_sectionOrderCheck['documentReferenceValue'])[0:250], 'nnbDoc_sectionOrderCheck_time': nnbDoc_sectionOrderCheck['time'],\
                    'nnbDoc_blankFieldsCheck': (nnbDoc_blankFieldsCheck['comment']+nnbDoc_blankFieldsCheck['documentReferenceValue'])[0:250], 'nnbDoc_blankFieldsCheck_time': nnbDoc_blankFieldsCheck['time'],\
                    'nnbDoc_correctionsCheck': (nnbDoc_correctionsCheck['comment']+nnbDoc_correctionsCheck['documentReferenceValue'])[0:250], 'nnbDoc_correctionsCheck_time': nnbDoc_correctionsCheck['time'],\
                    'nnbDoc_imageBlockCheck': (nnbDoc_imageBlockCheck['comment'] + nnbDoc_imageBlockCheck['documentReferenceValue'])[0:250], 'nnbDoc_imageBlockCheck_time': nnbDoc_imageBlockCheck['time'],\
                    'nnbDoc_missingNamesCheck': (nnbDoc_missingNamesCheck['comment']+nnbDoc_missingNamesCheck['documentReferenceValue'])[0:250], 'nnbDoc_missingNamesCheck_time': nnbDoc_missingNamesCheck['time'],\
                    'nnbDoc_missingDatesCheck': (nnbDoc_missingDatesCheck['comment']+nnbDoc_missingDatesCheck['documentReferenceValue'])[0:250], 'nnbDoc_missingDatesCheck_time': nnbDoc_missingDatesCheck['time'],\
                    'nnbDoc_missingSignaturesCheck': (nnbDoc_missingSignaturesCheck['comment']+nnbDoc_missingSignaturesCheck['documentReferenceValue'])[0:250], 'nnbDoc_missingSignaturesCheck_time': nnbDoc_missingSignaturesCheck['time'],\
                    # 'nnbDoc_legibleSignaturesCheck': nnbDoc_legibleSignaturesCheck['comment'][0:250], 'nnbDoc_legibleSignaturesCheck_time': nnbDoc_legibleSignaturesCheck['time'],\
                    # 'nnbDoc_scanQualityCheck': nnbDoc_scanQualityCheck['comment'][0:250], 'nnbDoc_scanQualityCheck_time': nnbDoc_scanQualityCheck['time'],\
                    'nnbDoc_blankPagesCheck': (nnbDoc_blankPagesCheck['comment'] + nnbDoc_blankPagesCheck['documentReferenceValue'])[0:250], 'nnbDoc_blankPagesCheck_time': nnbDoc_blankPagesCheck['time'],\
                    #'nnbDoc_legiblePrintCheck': (nnbDoc_legiblePrintCheck['comment'] + nnbDoc_legiblePrintCheck['documentReferenceValue'])[0:250], 'nnbDoc_legiblePrintCheck_time': nnbDoc_legiblePrintCheck['time'],\
                    # 'nnbDoc_legibleDrawingsCheck': (nnbDoc_legibleDrawingsCheck['comment'] + nnbDoc_legibleDrawingsCheck['documentReferenceValue'])[0:250], 'nnbDoc_legibleDrawingsCheck_time': nnbDoc_legibleDrawingsCheck['time'],\
                    # 'nnbDoc_titledDrawingsCheck': nnbDoc_titledDrawingsCheck['comment'][0:250], 'nnbDoc_titledDrawingsCheck_time': nnbDoc_titledDrawingsCheck['time'],\
                    # 'nnbDoc_coloursScanCheck': nnbDoc_coloursScanCheck['comment'][0:250], 'nnbDoc_coloursScanCheck_time': nnbDoc_coloursScanCheck['time'],\
                    
                }
            
            insert_dict.update(metadata)
            insert_dict.update(insert_dict_temp)
            insert_dict['file_parsed'] = metadata_erso_json['file_parsed']
            insert_dict['original_page_count'] = metadata_erso_json["original_page_count"]
            insert_dict['filename'] = metadata['filename']
            insert_dict['pdf_filename'] = actual_pdf_file_name + '.pdf'
            insert_dict['fk_evalidator'] = evalidator_fk
            insert_dict['file_pdf_size_in_mb'] = float(file_pdf_size_in_mb)
            insert_dict['total_pages'] = total_pages
            insert_dict['scanned_pages'] = scanned_pages
            insert_dict['RowID_s6_true'] = metadata_rowid_s6_true
            insert_dict['nnbDoc_title'] = '' if insert_dict['nnbDoc_title'] == None else metadata['nnbDoc_title']
            insert_dict['nnbDoc_desc'] = '' if insert_dict['nnbDoc_desc'] == None else metadata['nnbDoc_desc']
            insert_dict['nnbDoc_ECS'] = '' if insert_dict['nnbDoc_ECS'] == None else metadata['nnbDoc_ECS']
            insert_dict['illegible_pages'] = len(illegible_pages)
            nnbDoc_languageDetectionChecks.pop('time', None)
            nnbDoc_ltqrCheck.pop('time', None)
            nnbDoc_ecsCodesCheck.pop('time', None)
            # nnbDoc_documentNameCheck.pop('time', None)
            nnbDoc_pageOrientationCheck.pop('time', None)
            nnbDoc_revisionIdCheck.pop('time', None)
            # nnbDoc_hpcNumberCheck.pop('time', None)
            # nnbDoc_documentTitleCheck.pop('time', None)
            nnbDoc_sectionOrderCheck.pop('time', None)
            nnbDoc_bookmarksCheck.pop('time', None)
            nnbDoc_correctionsCheck.pop('time', None)
            nnbDoc_imageBlockCheck.pop('time', None)
            nnbDoc_missingNamesCheck.pop('time', None)
            nnbDoc_missingDatesCheck.pop('time', None)
            nnbDoc_missingSignaturesCheck.pop('time', None)
            # nnbDoc_legibleSignaturesCheck.pop('time', None)
            # nnbDoc_scanQualityCheck.pop('time', None)
            nnbDoc_blankPagesCheck.pop('time', None)
            nnbDoc_blankFieldsCheck.pop('time',None)
            # nnbDoc_legiblePrintCheck.pop('time', None)
            # nnbDoc_legibleDrawingsCheck.pop('time', None)
            # nnbDoc_titledDrawingsCheck.pop('time', None)
            # nnbDoc_coloursScanCheck.pop('time', None)
            if metadata['nnbDoc_status'] == "S6Q - Reviewed: Quality Checked" and metadata["nnbDoc_LTQR"] == "True" and ".json" in starter_input:
                logging.info(f"Interface 6: eRSO JSON used as doctype is {metadata['nnbDoc_docType']} and status is {metadata['nnbDoc_status']}")
                results_dict={
                    "nnbDoc_numberOfChecks": "",
                    "nnbDoc_id": metadata["nnbDoc_id"],
                    "nnbDoc_contractorName": metadata["nnbContract_name"],
                    "nnbDoc_contractID": metadata["nnbDoc_contractID"],
                    "nnbDoc_revisionID": metadata["nnbDoc_revisionID"],
                    "nnbDoc_modifiedDate": metadata["nnbDoc_modifiedDate"],
                    "nnbDoc_checkDestination": "",
                    "nnbDoc_workstream": "",
                    "nnbDoc_ltqr": metadata["nnbDoc_LTQR"],
                    "nnbDoc_status": metadata["nnbDoc_status"],
                    "nnbDoc_docType": metadata["nnbDoc_docType"],
                    "nnbEpmTask_title": "",
                    "documentLTQRChecks": {
                        "nnbDoc_languageDetectionChecks": nnbDoc_languageDetectionChecks,
                        "nnbDoc_ltqrCheck" : nnbDoc_ltqrCheck,
                        "nnbDoc_ecsCodesCheck": nnbDoc_ecsCodesCheck,
                        # "nnbDoc_documentNameCheck": {
                        #     "name": "DocumentName",
                        #     "comment": "Test Comment - Document Name - nnbDoc_documentNameCheck",
                        #     "commentGrading": "Major",
                        #     "documentReference": "Page",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # },
                        "nnbDoc_pageOrientationCheck": nnbDoc_pageOrientationCheck,
                        "nnbDoc_revisionIdCheck": nnbDoc_revisionIdCheck,
                        # "nnbDoc_hpcNumberCheck": {
                        #     "name": "HPCNumber",
                        #     "comment": "Test Comment - HPC Number - nnbDoc_hpcNumberCheck",
                        #     "commentGrading": "Minor",
                        #     "documentReference": "Section",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # },
                        "nnbDoc_documentTitleCheck": nnbDoc_bookmarksCheck,
                        "nnbDoc_sectionOrderCheck": nnbDoc_sectionOrderCheck,
                        "nnbDoc_blankFieldsCheck" : nnbDoc_blankFieldsCheck,
                        "nnbDoc_correctionsCheck" : nnbDoc_correctionsCheck,
                        "nnbDoc_imageBlockCheck": nnbDoc_imageBlockCheck,
                        "nnbDoc_missingNamesCheck":nnbDoc_missingNamesCheck,                        
                        "nnbDoc_missingDatesCheck":nnbDoc_missingDatesCheck,
                        "nnbDoc_missingSignaturesCheck": nnbDoc_missingSignaturesCheck,
                        # "nnbDoc_legibleSignaturesCheck": {
                        #     "name": "LegibleSignatures",
                        #     "comment": "Test Comment - Legible Signatures - nnbDoc_legibleSignaturesCheck",
                        #     "commentGrading": "Minor",
                        #     "documentReference": "Section",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # },
                        # "nnbDoc_scanQualityCheck": nnbDoc_scanQualityCheck,
                        "nnbDoc_blankPagesCheck": nnbDoc_blankPagesCheck,
                        # "nnbDoc_legiblePrintCheck": nnbDoc_legiblePrintCheck,
                        # "nnbDoc_legibleDrawingsCheck": {
                        #     "name": "LegibleDrawings",
                        #     "comment": "Test Comment - Legible Drawings - nnbDoc_legibleDrawingsCheck",
                        #     "commentGrading": "Minor",
                        #     "documentReference": "Section",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # },
                        # "nnbDoc_titledDrawingsCheck": {
                        #     "name": "TitledDrawings",
                        #     "comment": "Test Comment - Titled Drawings - nnbDoc_titledDrawingsCheck",
                        #     "commentGrading": "Minor",
                        #     "documentReference": "Section",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # },
                        # "nnbDoc_coloursScanCheck": {
                        #     "name": "ColorScan",
                        #     "comment": "Test Comment - Color Scan - nnbDoc_coloursScanCheck",
                        #     "commentGrading": "Minor",
                        #     "documentReference": "Section",
                        #     "documentReferenceValue": "Test Value",
                        #     "commentVisibility": "Private",
                        #     "commentStatus": "Closed"
                        # }
                    }
                }
 
                results_dict['documentLTQRChecks'].update(results_dict_temp)
                ltqr_checks = copy.deepcopy(results_dict['documentLTQRChecks'])
                # remove ltqr checks which have blank comments
                for key, value in ltqr_checks.items():
                    if value['comment'].strip() == '':
                        results_dict['documentLTQRChecks'].pop(key, None)
                if len(results_dict['documentLTQRChecks']) == 0:
                    results_dict['documentLTQRChecks']['nnbDoc_titledDrawingsCheck'] = {
                        "name": "eRSO",
                        "comment": "Has No Comments",
                        "commentGrading": "Minor",
                        "documentReference": "",
                        "documentReferenceValue": "",
                        "commentVisibility": "Private",
                        "commentStatus": "Closed"
                        }
                # Call activity function to upload results to cosmos and blob
                logging.info(f"results dict to be sent to mulesoft from orch for file {starter_input}==>{results_dict}")
                # if is_legacy_drawing:
                #   results_dict.pop('nnbDoc_hpcNumberCheck', None) 
                metadata['id'] = metadata['nnbDoc_id'] +'_' +str(context.current_utc_datetime)[:-9] 
                result= yield context.call_activity('upload',{'starter_input': starter_input, 'results': results_dict, 'id': metadata['id']})
            
                insert_dict['nnbDoc_title']  = insert_dict['nnbDoc_title'] .replace("'", "")
                insert_dict['nnbDoc_title']  = insert_dict['nnbDoc_title'] .replace('"', '')
                insert_dict['nnbDoc_title'] = (insert_dict['nnbDoc_title']).replace('\n', ' ')
                insert_dict['nnbDoc_title'] = (insert_dict['nnbDoc_title']).replace('\xa0', ' ')
                insert_dict['nnbDoc_title'] = (str(insert_dict['nnbDoc_title']))[0:128]
                insert_dict['nnbDoc_desc'] = (insert_dict['nnbDoc_desc']).replace('\n', ' ')
                insert_dict['nnbDoc_desc']  = insert_dict['nnbDoc_desc'] .replace("'", "")
                insert_dict['nnbDoc_desc']  = insert_dict['nnbDoc_desc'] .replace('"', '')
                insert_dict['nnbDoc_desc'] = (str(insert_dict['nnbDoc_desc']))[0:300]
                insert_dict['filename'] = (str(insert_dict['filename']))[0:128]
                insert_dict['pdf_filename'] = (str(insert_dict['pdf_filename']))[0:128]
                insert_dict['nnbDoc_ECS'] = (str(insert_dict['nnbDoc_ECS']))[0:1000]
                insert_dict['nnbDoc_imageBlockCheck']  = insert_dict['nnbDoc_imageBlockCheck'] .replace("'", "")
                insert_dict.pop('blobName', None)
                insert_dict['id'] = metadata['id']
                orch_end_time = context.current_utc_datetime
                orch_tot_time = (orch_end_time - orch_start_time).total_seconds()
                insert_dict['total_time'] = orch_tot_time
                insert_dict['execution_datetime_end'] = orch_end_time.strftime("%Y-%m-%d %H:%M:%S")
                insert_dict['OpensrcOCR_time'] = metadata_erso_json['OpensrcOCR_time']
                logging.info(f'Time taken for {starter_input} orchestrator to complete {orch_tot_time} seconds')
                monitor_upload = yield context.call_activity('upload-monitor', insert_dict)
                sql_query_updt =  "UPDATE [h_m_load_balancer].[load_balancer_erso] set orch_end_time = ?, status = 'COMPLETED', function_app_time = ?, fk_metadata = ?, fk_metadata_s6_true = ?, fk_evalidator_monitor = ?, fk_erso_monitor = ?, total_time = DATEDIFF(second, staging_blob_arrival_time, ?), total_pages = ?, scanned_pages = ?, queue_waiting_time = DATEDIFF(second, staging_blob_arrival_time, ?) where filename = ? and error is null and status = 'RUNNING'"
                update_lb_completed = yield context.call_activity('update_lb', {'sql_query': sql_query_updt, 'query_params': ('time_param1', orch_tot_time, insert_dict.get('RowID', None), insert_dict.get('RowID_s6_true'), evalidator_fk, metadata.get('id', None), 'time_param2', insert_dict.get('original_page_count', None), insert_dict.get('scanned_pages', None), 'time_param3', starter_input), 'timestamp_query_params': {'time_param1': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param2': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param3': orch_start_time.strftime("%Y-%m-%d %H:%M:%S") },
'status': 'COMPLETED', 'filename': starter_input})
        else:
            logging.info(f"File {starter_input} with contract id {metadata['nnbDoc_contractID']} is excluded from eRSO processing")
            orch_end_time = context.current_utc_datetime
            orch_tot_time = (orch_end_time - orch_start_time).total_seconds()
            sql_query_updt =  "UPDATE [h_m_load_balancer].[load_balancer_erso] set orch_end_time = ?, status = 'COMPLETED', function_app_time = ?, total_time = DATEDIFF(second, staging_blob_arrival_time, ?), queue_waiting_time = DATEDIFF(second, staging_blob_arrival_time, ?) where filename = ? and error is null and status = 'RUNNING'"
            update_lb_completed = yield context.call_activity('update_lb', {'sql_query': sql_query_updt, 'query_params': ('time_param1', orch_tot_time,'time_param2', 'time_param3', starter_input), 'timestamp_query_params': {'time_param1': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param2': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param3': orch_start_time.strftime("%Y-%m-%d %H:%M:%S") },
'status': 'COMPLETED', 'filename': starter_input})
 
 
        
 
    except Exception as e:
        if '.json' in starter_input:   #### NEEED TO REMOVE LATER FOR ERSO
            error = str(e)
            error = error[0:300]
            error = error.replace("'", "")
            error = error.replace('"', '')
            logging.info(f"error occured {e} - in json file {starter_input}")
            if metadata:
                metadata['filename'] = starter_input
                metadata.pop('pages_for_fr', None)
                metadata.pop('blobName', None)
                metadata['error'] = error
                if 'nnbDoc_title' in metadata.keys():
                    metadata['nnbDoc_title']  = metadata['nnbDoc_title'] .replace("'", "")
                    metadata['nnbDoc_title']  = metadata['nnbDoc_title'] .replace('"', '')
                    metadata['nnbDoc_title'] = (metadata['nnbDoc_title']).replace('\n', ' ')                    
                    metadata['nnbDoc_title'] = (metadata['nnbDoc_title']).replace('\xa0', ' ')
                    metadata['nnbDoc_title'] = (str(metadata['nnbDoc_title']))[0:128]
                    metadata['nnbDoc_desc'] = (metadata['nnbDoc_desc']).replace('\n', ' ')
                    metadata['nnbDoc_desc']  = metadata['nnbDoc_desc'] .replace("'", "")
                    metadata['nnbDoc_desc']  = metadata['nnbDoc_desc'] .replace('"', '')
                    metadata['nnbDoc_desc'] = (str(metadata['nnbDoc_desc']))[0:300]
                    metadata['filename'] = (str(metadata['filename']))[0:128]
                    metadata['pdf_filename'] = (str(actual_pdf_file_name+'.pdf'))[0:128]
                    metadata['nnbDoc_ECS'] = (str(metadata['nnbDoc_ECS']))[0:1000]
                if 'file_parsed' in metadata_erso_json.keys():
                    metadata['file_parsed'] = metadata_erso_json['file_parsed']
                if 'original_page_count' in metadata_erso_json.keys():
                    metadata['original_page_count'] = metadata_erso_json["original_page_count"]
 
                orch_end_time = context.current_utc_datetime
                orch_tot_time = (orch_end_time - orch_start_time).total_seconds()
                metadata['total_time'] = orch_tot_time
                metadata['execution_datetime_end'] = orch_end_time.strftime("%Y-%m-%d %H:%M:%S")
                metadata['filename'] = starter_input
                total_pages = metadata.get('total_pages', None)
                logging.info(f'Time taken for {starter_input} orchestrator to complete {orch_tot_time} seconds')
                monitor_upload = yield context.call_activity('upload-monitor', metadata)
                sql_query_updt =  "UPDATE [h_m_load_balancer].[load_balancer_erso] set orch_end_time = ?, status = 'COMPLETED', function_app_time = ?, fk_metadata = ?, fk_metadata_s6_true = ?, fk_evalidator_monitor = ?, fk_erso_monitor = ?, total_time = DATEDIFF(second, staging_blob_arrival_time, ?), total_pages = ?, scanned_pages = ?, queue_waiting_time = DATEDIFF(second, staging_blob_arrival_time, ?) where filename = ? and error is null and status = 'RUNNING' "
                update_lb_completed = yield context.call_activity('update_lb', {'sql_query': sql_query_updt, 'query_params': ['time_param1', orch_tot_time, metadata.get('RowID', None), metadata_rowid_s6_true, evalidator_fk, metadata.get('id', None), 'time_param2', metadata.get('original_page_count', None), metadata.get('scanned_pages', None), 'time_param3', starter_input], 'timestamp_query_params': {'time_param1': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param2': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param3': orch_start_time.strftime("%Y-%m-%d %H:%M:%S")}, 'status': 'COMPLETED', 'filename': starter_input})
 
            
                
            else:
                metadata['filename'] = starter_input
                metadata['error'] = error
                orch_end_time = context.current_utc_datetime
                metadata['execution_datetime_end'] = orch_end_time.strftime("%Y-%m-%d %H:%M:%S")
                metadata['execution_datetime'] = orch_start_time.strftime("%Y-%m-%d %H:%M:%S")
                orch_tot_time = (orch_end_time - orch_start_time).total_seconds()
                logging.info(f'Time taken for {starter_input} orchestrator to complete {orch_tot_time} seconds')
                metadata['total_time'] = orch_tot_time
                metadata['filename'] = (str(metadata['filename']))[0:128]
                if 'file_parsed' in metadata_erso_json.keys():
                    metadata['file_parsed'] = metadata_erso_json['file_parsed']
                if 'original_page_count' in metadata_erso_json.keys():
                    metadata['original_page_count'] = metadata_erso_json["original_page_count"]
                monitor_upload = yield context.call_activity('upload-monitor', metadata)
                sql_query_updt =  "UPDATE [h_m_load_balancer].[load_balancer_erso] set orch_end_time = ?, status = 'COMPLETED', function_app_time = ?, fk_metadata = ?, fk_metadata_s6_true = ?, fk_evalidator_monitor = ?, fk_erso_monitor = ?, total_time = DATEDIFF(second, staging_blob_arrival_time, ?), total_pages = ?, scanned_pages = ?, queue_waiting_time = DATEDIFF(second, staging_blob_arrival_time, ?) where filename = ? and error is null and status = 'RUNNING' "
                update_lb_completed = yield context.call_activity('update_lb', {'sql_query': sql_query_updt, 'query_params': ['time_param1', orch_tot_time, metadata.get('RowID', None), metadata_rowid_s6_true, evalidator_fk, metadata.get('id', None), 'time_param2', metadata.get('original_page_count', None), metadata.get('scanned_pages', None), 'time_param3', starter_input], 'timestamp_query_params': {'time_param1': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param2': orch_end_time.strftime("%Y-%m-%d %H:%M:%S"), 'time_param3': orch_start_time.strftime("%Y-%m-%d %H:%M:%S")}, 'status': 'COMPLETED', 'filename': starter_input})
 
 
        logging.info(f"Exception occured {e} for file {starter_input}")
 
main = df.Orchestrator.create(orchestrator_function)
 
 