import time
from scan_quality_drawing_non_drawing_check.piq_endpoint import ask_brisque
from scan_quality_drawing_non_drawing_check.A_all_erso_orchestration_output_dict import print_orchestration_output
import logging
 
 
 
def _print_results_(nnbDoc_docType, exclusion_list) -> dict:
    # A28 (Drawing) output:
    if nnbDoc_docType == "Drawing":
        pg_check_result = {}
        if len(exclusion_list) == 0:
            pg_check_result =   {
                        "name": "Drawing and Images Legibility",
                        "comment": "",
                        "commentGrading": "Minor",
                        "documentReference": "Page",
                        "documentReferenceValue": "",
                        "commentVisibility": "Public",
                        "commentStatus": "Open"
            }
        else:
            pg_check_result = print_orchestration_output(
                name="Drawing and Images Legibility", 
                comment='Illegible drawings or images has been detected on page(s).', 
                commentGrading='Minor', 
                documentReference='Page', 
                defective_page_list=exclusion_list, 
                commentVisibility='Public', 
                commentStatus='Open'
            )
    # A22 (non-Drawing) output:
    else:
        if len(exclusion_list) == 0:
            pg_check_result =   {
                        "name": "Scan Quality",
                        "comment": "",
                        "commentGrading": "Minor",
                        "documentReference": "Page",
                        "documentReferenceValue": "",
                        "commentVisibility": "Public",
                        "commentStatus": "Open"
            }
        else:
            pg_check_result = print_orchestration_output(
                name="Scan Quality", 
                comment='Intra-Document/Drawings/Pictures/Images Quality Failure detected on page(s).', 
                commentGrading='Minor', 
                documentReference='Page', 
                defective_page_list=exclusion_list, 
                commentVisibility='Public', 
                commentStatus='Open'
            )
    
    return pg_check_result
 
 
 
def main(metadata: dict) -> dict:
    filename = metadata['blobName'] # For now, keeping filename = blobname
    pgs_lst = [] # Getting populated later in the program
    container_name= 'input-tcfunc' #For now putting 'input-tcfunc'; can also be: 'h-m-dev-vik' or anything else
 
    page_count = metadata['page_count']
    nnbDoc_docType = metadata['nnbDoc_docType'] # Document type: Drawing or anything else
 
    start_time = time.time()
    logging.info(f"Scan quality of drawing and non-drawings check started for file {filename}")
 
    valid_pages_list = range(1, page_count+1)
    if(metadata['is_meh']):
        valid_pages_list = metadata['illegible_pages']
    electricContractIdList = ['HK8010-IEG-ITR','HK8010-HVAC-ITR','HK8010-ALL','HK8010-BNI-LTQR','HK8010-CI-BOP','HK8010-BNI','HK8010-PIPE-TRA','HK8010-HVAC','HK8010-IEG','HK8010-ELEC-TRA','HK8010-PIPE-TEM','HK8010-IED','HK8010-BNI-ITR','HK8010-BOP-LTQR','HK8010-ALL-LTQR','HK8010-HVAC-LTQR','HK8010-ELEC-TEM','HK8010-MISC-TEM','HK8010-HVAC-TEM','HK8010-IEG-LTQR','HK8010-I&C','HK8010-IED-LTQR','HK8010-BOP-ITR','HK8010-IED-ITR']    
    # Assuming all the pages in the document are accounted for, serially, in metadata
    for page_num in valid_pages_list:
        # If image is big enough, treat as scanned: client requirement
        if(metadata['nnbDoc_contractID'] in electricContractIdList and page_num ==1): #skipping page 1 for electrical contracts
            continue
            
        percent_size_page_largest_image = metadata[f'page{page_num}']['scan_percentage'] 
        if percent_size_page_largest_image >=50:
            pgs_lst.append(page_num)
 
 
    pg_check_result = {}
    if len(pgs_lst) == 0: # if no scanned pages or pages with large image is found
        pg_check_result = _print_results_(nnbDoc_docType, [])
        end_time = time.time()
        tot_time = end_time - start_time
        logging.info(f"Scan quality of drawing and non-drawings check completed for file {metadata['blobName']} in {tot_time} seconds")
        pg_check_result['time'] = tot_time
        pg_check_result['illegible_pages'] = []
 
        return pg_check_result
    else:
        try:
            brisque_result = ask_brisque(filename, pgs_lst, container_name)
            exclusion_list = []
 
            for page_num in pgs_lst:
                if brisque_result[f'page{page_num}'] < 150:
                    exclusion_list.append(page_num)
 
            pg_check_result = _print_results_(nnbDoc_docType, exclusion_list)
            
            log_string = f"Scan quality of drawing and non-drawings check completed for file "
            
        except Exception as e:
            logging.error(f"Scan Quality Check failed: ERROR MESSAGE STARTS HERE ---> {str(e)[:250]}")
            log_string = f"Scan quality of drawing and non-drawings check FAILED WITH EXCEPTIONS for file "
            exclusion_list = []
            pg_check_result = _print_results_(nnbDoc_docType, exclusion_list)
 
        finally:
            end_time = time.time()
            tot_time = end_time - start_time
            pg_check_result['time'] = tot_time
            pg_check_result['illegible_pages'] = exclusion_list
            logging.info(f"{log_string}{metadata['blobName']} in {tot_time} seconds")
 
        
 
        return pg_check_result