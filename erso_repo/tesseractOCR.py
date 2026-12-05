from azure.storage.blob import BlobServiceClient
import logging
from azure.ai.ml import MLClient, Input
from azure.identity import DefaultAzureCredential
from shared_code.utils import *
import json
import time
import os
 
def main(metadata: dict):
    erso_json_name = metadata['erso_json_name']
    metadata = metadata['metadata']
    logging.info(f"ERSO: metadata erso json blob process start::  {erso_json_name}")
    # metadata_erso_json = blob_download_from_container(containername='h-m-ocr-results', blobname=blobname)
 
 
    actual_pdf_file_name = metadata['blobName'].rsplit('.pdf', 1)[0]
 
        
    logging.info(f"ERSO: *****************Creation of erso json started through tesseract for {erso_json_name}: started*****************")
 
    filename = metadata['blobName']
 
    start_time = time.time()
    doc_ocr_timeout = 1800 #seconds
    erso_ocr_response = {}
    file_size = blob_size(filename)
 
    if metadata['nnbDoc_contractID'] == 'UK2731-2':
        raise Exception(f"Contract id UK2731-2 cannot be processed!")
    
    if file_size is None:
        raise Exception(f"PDF file is not available in blob storage!")
    else:
        filesize = round(file_size/(1024*1024), 2)
    
    MEH_LRDC_list = ['LDRC-00021926/001 - ALL-END-09','LDRC-00022638/001 - IED-END-09','LDRC-00022176/001 - BNI-END-09','LDRC-00022369/001 - HVAC-END-09','LDRC-00022294/001 - CI_BOP-END-09']
    is_meh = True if metadata['nnbDoc_LDRCLineItem'] in MEH_LRDC_list and 'HK8010' in metadata['nnbDoc_contractID'] else False
 
    is_civils = True if 'HK2201' in metadata['nnbDoc_contractID'] else False
    # weld eye exemplars
    weldeye_contract_ids = ['HK8010-BNI-LTQR', 'HK8010-BOP-LTQR', 'HK8010-HVAC-LTQR', 'HK8010-IED-LTQR', 'HK8010-IEG-LTQR']
    is_weldeye =  metadata['nnbDoc_contractID'] in weldeye_contract_ids
    # default values
    ocr_req_body = {'file_name':filename,'is_meh':is_meh,'bounding_boxes':False,'start_page':1, 'nnbDoc_LTQR':metadata['nnbDoc_LTQR'], 'nnbDoc_docType': metadata['nnbDoc_docType'], 'time_out':120} 
 
 
    erso_ocr_response = {'last_scanned':-1,'page_count':0, 'file_size_in_MB':filesize}  
 
    max_pagination = 15
    error_pgs_limit = 50
    
    retry_flg = 0
    logging.info(f"-- Triggering ERSO tesseract ocr extraction for file: {filename}")
 
    while (erso_ocr_response['last_scanned'] < erso_ocr_response['page_count'] and max_pagination >0 and retry_flg ==0 and (time.time() -start_time <= doc_ocr_timeout)):
    
        endpoint_response = mlOnlineEndpointReq(os.environ['OCR_ONLINE_ENDPOINT_URL'], 
                                            ocr_req_body,
                                            os.environ['OCR_ONLINE_ENDPOINT_KEY'],
                                            deployment_name='tesseract-ocr-erso') 
        # if endpoint_response is None:
        #     # ocr_req_body['time_out'] = ocr_req_body['time_out'] - 20
        #     endpoint_response = mlOnlineEndpointReq(os.environ['OCR_ONLINE_ENDPOINT_URL'], 
        #                             ocr_req_body,
        #                             os.environ['OCR_ONLINE_ENDPOINT_KEY'],
        #                             deployment_name='tesseract-ocr-erso')
        if endpoint_response:
            # response = json.loads(endpoint_response)['ocr_result']
            erso_response = json.loads(endpoint_response)['erso_result']
            if erso_response['last_scanned'] < erso_response['page_count']:
                ocr_req_body['start_page'] = erso_response['last_scanned'] + 1
 
            # ocr_response.update(response)
            erso_ocr_response.update(erso_response)
            logging.info(f"ERSO Tesseract {filename} chunk: ({erso_response['last_scanned']},{erso_response['page_count']})")
            logging.info(f"Drawing pages on ERSO Tesseract {filename} chunk: ({erso_response['last_scanned']},{erso_response['page_count']}) : {erso_response['drawing_pages']}")
        else:
            retry_flg = 1
 
        max_pagination = max_pagination -1
 
    jsonname = filename.split('.pdf')[0]
 
 
    if metadata['nnbDoc_LTQR'] == 'True' and metadata['nnbDoc_docType'] != 'Drawing':
        erso_ocr_response.update(metadata)
        scanned_pages_count = 0
        for page in range(1,erso_ocr_response['page_count']+1):
            if f'page{page}' in erso_ocr_response:
                if erso_ocr_response[f'page{page}']['is_scanned_page']:
                    scanned_pages_count = scanned_pages_count +1
        erso_ocr_response['scanned_pages_count'] = scanned_pages_count
    
        
        pg_keys =  erso_ocr_response.keys()
        pg_keys = [key for key in pg_keys if 'page' in key]
        pg_keys = [key for key in pg_keys if key not in ['start_page', 'page_count', 'scanned_pages_count', 'meh_drawing_pages','drawing_pages']]
 
        # if total pages > error_pgs_limit and parsed_ocr_pages >error_pgs_limit, we process them and do ERSO checks
        if len(pg_keys) < erso_ocr_response['page_count'] and erso_ocr_response['page_count'] >error_pgs_limit and len(pg_keys) > error_pgs_limit:
            erso_ocr_response['original_page_count'] = erso_ocr_response['page_count']
            erso_ocr_response['page_count'] = len(pg_keys)
            erso_ocr_response['file_parsed'] = f'incomplete_greater_than_{error_pgs_limit}_pgs'
 
        # if total pages > error_pgs_limit and parsed_ocr_pages <error_pgs_limit, we do not do ERSO checks
        elif len(pg_keys) < erso_ocr_response['page_count'] and erso_ocr_response['page_count'] > error_pgs_limit and len(pg_keys) < error_pgs_limit:
            erso_ocr_response['original_page_count'] = erso_ocr_response['page_count']
            erso_ocr_response['page_count'] = len(pg_keys)
            erso_ocr_response['file_parsed'] = f'incomplete_less_than_{error_pgs_limit}_pgs'
        
        #if total pages == parsed pages, we do the ERSO checks
        elif len(pg_keys) == erso_ocr_response['page_count'] and erso_ocr_response['page_count'] >0:
            erso_ocr_response['file_parsed'] = 'complete'
            erso_ocr_response['original_page_count'] = erso_ocr_response['page_count']
 
        # if the endpoint did not respond for any chunk we won't do any ERSO check
        elif erso_ocr_response['page_count'] == 0:
            erso_ocr_response['file_parsed'] = 'incomplete'
            erso_ocr_response['original_page_count'] = erso_ocr_response['page_count']
 
        # for other cases where pg_count less than equal to error_pgs_limit we wont do any checks if parsed_pgs less than pg_count
        else:
            erso_ocr_response['original_page_count'] = erso_ocr_response['page_count']
            erso_ocr_response['file_parsed'] = f'incomplete_less_than_{error_pgs_limit}_pgs'
            erso_ocr_response['page_count'] = len(pg_keys)
    
        erso_ocr_response["processed_by"] = "erso"
        erso_ocr_response["is_civils"] = is_civils
        erso_ocr_response["is_weldeye"] = is_weldeye
        #blob_upload_to_folder(metadata=erso_ocr_response, blob_filename= metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + jsonname+'-erso_ocr.json')
        #logging.info(f'ERSO: Tesseract OCR Result for document "{filename}" uploaded to Blob Storage')
 
 
    # if ocr_req_body['start_page'] < ocr_response['page_count']:
    #     hashsums = {}
    #     for p in range(ocr_req_body['start_page'],ocr_response['page_count']+1):
    #         hashsums[f'page{p}'] = ocr_response[f'page{p}']['hashsum']
    
    #     blob_upload_to_folder(metadata=hashsums, blob_filename= metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + jsonname+'-hashsum.json')
 
 
    end_time = time.time()
    erso_ocr_response['OpensrcOCR_time'] = end_time - start_time
    logging.info(f"ERSO: *****************Creation of erso json started through tesseract for {erso_json_name}: completed*****************")
    if erso_ocr_response['page_count'] ==0:
        raise Exception(f"ERSO Tesseract: Tesseract OCR endpoint during ERSO stage did not send any response for file {actual_pdf_file_name}")
    
    if erso_ocr_response['file_parsed'] == f'incomplete_less_than_{error_pgs_limit}_pgs':
        raise Exception(f"ERSO Tesseract: Tesseract OCR endpoint for {actual_pdf_file_name} during ERSO stage incomplete_less_than_{error_pgs_limit}_pgs")
    return erso_ocr_response