import re
import pyodbc
import pandas as pd
import time
import logging
import os
import fitz
from shared_code.utils import blob_download_as_bytes, get_drawing_pages
 
 
 
def get_dbResult(cursor, table,condition,value):
 
    query = "SELECT * FROM {}.{} WHERE {} = ?".format("metadata_schema",table,condition)
    cursor.execute(query,value)
    rows = cursor.fetchall() 
    return rows
 
    
def main(metadata:dict):
    start_time = time.time()    
    nnbDoc_id = metadata["nnbDoc_id"]
    nnbDoc_contractorNumber = metadata["nnbDoc_contractorNumber"]
    flagged_pages =[]    
    filename = metadata["blobName"] #starter_input
    logging.info(f"Starting  'Refrence ID Check' for file: {filename}")
    #logging.info(f"received metadata: {metadata}")
    tc_id_list = set()  
    contractor_num_list = set()
    conn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
    cursor = conn.cursor()
    ignore_pages =  metadata['illegible_pages'] 
    electricContractId = ['HK8010-IEG-ITR','HK8010-HVAC-ITR','HK8010-ALL','HK8010-BNI-LTQR','HK8010-CI-BOP','HK8010-BNI','HK8010-PIPE-TRA','HK8010-HVAC','HK8010-IEG','HK8010-ELEC-TRA','HK8010-PIPE-TEM','HK8010-IED','HK8010-BNI-ITR','HK8010-BOP-LTQR','HK8010-ALL-LTQR','HK8010-HVAC-LTQR','HK8010-ELEC-TEM','HK8010-MISC-TEM','HK8010-HVAC-TEM','HK8010-IEG-LTQR','HK8010-I&C','HK8010-IED-LTQR','HK8010-BOP-ITR','HK8010-IED-ITR']
 
    # skip drawing pages for weld eye contracts
    file_bytes = blob_download_as_bytes(filename)
    pdf_file = fitz.open(stream=file_bytes, filetype='pdf')
    if metadata['is_weldeye']:
        drawing_pages = get_drawing_pages(metadata=metadata, pdf_file=pdf_file, blob_filename=filename)
        if drawing_pages:
            ignore_pages.extend(drawing_pages)
            ignore_pages = list(dict.fromkeys(ignore_pages))
    logging.info(f"list of pages to be ignored in ltqr id check for file {filename} : {ignore_pages}")
 
    if(not metadata['is_meh']):
        
        for page_number in range(1,metadata['page_count'] + 1):
            if (metadata['nnbDoc_contractID'] in electricContractId) and page_number == 1:
                continue ## dont do this check if page number is 1 
            if page_number not in ignore_pages:
                page_key = "page" + str(page_number)                   
                text = metadata[page_key].get("page_content","")
                regex_tcid = "^1\d{8}\s*$"
                regex_con_num = "[A-Z]{3}(?: ?[-–] ?)[A-Z0-9]{6}(?: ?[-–] ?)[A-Z0-9]{2}(?: ?[-–] ?)[A-Z0-9]{3}(?: ?[-–] ?)[A-Z]{3}(?: ?[-–] ?){0,1}\d+"
        
                # Split the text into lines and yield non-empty lines
                for line in text.split('\n'):
                    result = ""
                    if line.strip():
                        tc_id = re.findall(regex_tcid,line.strip())
                        if tc_id :
                            if ( tc_id[0] not in nnbDoc_id and tc_id[0] not in tc_id_list):
                                tc_id_list.add(tc_id[0])
                                result  = get_dbResult(cursor, "document_metadata","nnbDoc_id", tc_id[0]) or get_dbResult(cursor, "document_metadata_history","nnbDoc_id", tc_id[0])
                                #print(result)
                                if not result:                            
                                    #logging.info(tc_id[0])
                                    flagged_pages.append(page_number)
                                    break
                        else:
                            contractor_num = re.findall(regex_con_num,line.strip())
                            if contractor_num:
                                if (contractor_num[0] not in nnbDoc_contractorNumber and not contractor_num[0] in contractor_num_list):
                                    contractor_num_list.add(contractor_num[0])
                                    result = get_dbResult(cursor,"document_metadata","[nnbDoc_contractorNumber]", contractor_num[0]) or get_dbResult(cursor,"document_metadata_history","[nnbDoc_contractorNumber]", contractor_num[0])
                                    #print(result)
                                    if not result:
                                        #logging.info(contractor_num[0])
                                        flagged_pages.append(page_number)
                                        break
 
    cursor.close()
    conn.close()
    comment = ""
    documentReferenceValue = ""                
    if flagged_pages:
        comment = "Unable to verify LTQR Referenced ID."       
        if len(flagged_pages) > 10:        
            documentReferenceValue = f"Page {','.join([str(x) for x in flagged_pages[:10]])}...(X)"
        else:
            documentReferenceValue = f"Page {','.join([str(x) for x in flagged_pages])}"
 
    pg_check_result = {
        "name": "LTQR Referenced ID",
        "comment": comment,
        "commentGrading": "Minor",
        "documentReference": "Page",
        "documentReferenceValue": documentReferenceValue,
        "commentVisibility": "Public",
        "commentStatus": "Open"
    }
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Refrence ID Check is completed for file {filename} in {tot_time} seconds") 
    pg_check_result['time'] = tot_time          
    
    return pg_check_result
 