import time
import logging
import pandas as pd
import numpy as np
 
def get_conf_mean(confs):
    positive_numbers = [conf for conf in confs if conf>0]
    if positive_numbers:
        return sum(positive_numbers)/len(positive_numbers)
    return 95
 
def main(metadata:dict):
    start_time = time.time()
    filename = metadata['blobName'] #starter_input
    logging.info(f"Starting  'Print and Write Legibility check' for file: {filename}")
    logging.info(f"received metadata: {metadata}")
    page_count = metadata['page_count']
    illegible_pages = []
    documentReferenceValue = ""
    comment = ""
    skip_pages = []
    if(metadata['is_meh']):
        skip_pages = metadata['meh_drawing_pages']
    for page_num in range(1,page_count+1):
        if(page_num not in skip_pages):
                data = metadata[f"page{page_num}"]["pytesseract_img_to_data"]
                if data:
                    conf = metadata[f"page{page_num}"]["pytesseract_img_to_data"]           
                    mean = get_conf_mean(conf)
                    logging.info(f"confidence for {page_num} is {mean}")
                    if mean < 70:
                        illegible_pages.append(page_num)
         
    if illegible_pages:
        comment = "Illegible writing or print has been detected on page(s)."       
        if len(illegible_pages) > 10:        
            documentReferenceValue = f"Page {','.join([str(x) for x in illegible_pages[:10]])}...(X)"
        else:
            documentReferenceValue = f"Page {','.join([str(x) for x in illegible_pages])}"
 
    pg_check_result = {
        "name": "Writing and Printing Legibility",
        "comment": comment,
        "commentGrading": "Minor",
        "documentReference": "Page",
        "documentReferenceValue": documentReferenceValue,
        "commentVisibility": "Public",
        "commentStatus": "Open"
    }
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Print and Write Legibility is completed for file {filename} in {tot_time} seconds") 
    pg_check_result['time'] = tot_time 
    pg_check_result['illegible_pages'] = illegible_pages       
    
    return pg_check_result