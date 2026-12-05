import time
from signature_validation_check.A17_sig_annots_endesive_init import a17_part1_main
from signature_validation_check.A17_sig_loose_img_init import a17_part2_main
from signature_validation_check.A_all_erso_orchestration_output_dict import print_orchestration_output
import logging
from shared_code.utils import blob_download_as_bytes, get_drawing_pages
import fitz
 
'''
This use case is A17. Deals with validation of signatures.
-------------------------------------------------------------
 
Types of signatures, functions handing them and location of function call:
=========================================================================
1. Part I: When signatures e-Sign with certificate - fucntion: a17_part1_main - it is called here
    Arguments to a17_part1_main: path of the pdf doc as a string
    Rationale: Endesive (the main package) requires to assess the meta of the entire file at once
2. Part II: When signatures are loose images on an electronically generated pdf page - function: a17_part2_main - called here
    Arguments to a17_part2_main: file path, list of pages already flagged by part I, test_limit.
    When test_limit is set to 0, it will scan the full document. When assigned a +ve integer, it will restrict to those many pages
    Rationale: Since, Part I needed file_path, I just passed file path to Part II.
    exclusion_list - if the page flasgs more than 10 pages in a PDF document, then it won't process further.
    ***Part II performs page level operations for both II and III***; therefore, there is no repetition.
3. Part III: When we are dealing with detecting "suspecious" signatures in scanned pages - Function: a17_part3_operation_at_page_level
            - called from a17_part2_main
    Arguments to a17_part3_operation_at_page_level: page_num (as in index of the page), fitz.Page object
'''
 
def main(metadata: dict) -> dict:
 
    exclusion_list_1 = []
    exclusion_list_2_and_3 = []
    overall_exclusion_list = []
 
    blobname = metadata['blobName']
 
    start_time = time.time()    
    doc_timeOut = 900 #seconds
    logging.info(f"Signature validation check started for file {metadata['blobName']}")
 
    # Throughout this program, the pdf file needs to open in 3 different ways by three packages
    # That's the requirement. Have adopted a near 100% efficient process
 
    # In this case, the entire document needs to pass because of the nature of Endesive 
    #[the main model for certified signature verification]
    exclusion_list_1 = a17_part1_main(blobname,start_time,doc_timeOut) # Function in A17_sig_annots_endesive_init.py
 
 
    # A17 Part II, calls A17 Part III at page level
    # location of the this function: A17_sig_loose_img_init.py
    exclusion_list_2_and_3 = a17_part2_main(blobname,metadata, exclusion_list_1, start_time,doc_timeOut,test_limit=0)
 
    
    overall_exclusion_list = exclusion_list_1 + exclusion_list_2_and_3
 
    # skipping drawing pages for weld eye 5 and 8 contracts
    
    if metadata['is_weldeye']:
        file_bytes = blob_download_as_bytes(blobname)
        pdf_file = fitz.open(stream=file_bytes, filetype='pdf') 
        drawing_pages = get_drawing_pages(metadata=metadata, pdf_file=pdf_file, blob_filename=blobname)
        logging.info(f"drawing pages : {drawing_pages} and overall exclusion list : {overall_exclusion_list} for file {blobname}")
        if drawing_pages:
            overall_exclusion_list = [page for page in overall_exclusion_list if page not in drawing_pages]
 
 
    pg_check_result = {}
    if len(overall_exclusion_list) == 0:
        pg_check_result =   {
                    "name": "Signature Image",
                    "comment": "",
                    "commentGrading": "Minor",
                    "documentReference": "Page",
                    "documentReferenceValue": "",
                    "commentVisibility": "Public",
                    "commentStatus": "Open"
        }
    else:
        pg_check_result = print_orchestration_output(
            name="Signature Image", 
            comment="Signature is not printed text or a stamp from the contractor's system on page(s).", 
            commentGrading='Minor', 
            documentReference='Page', 
            defective_page_list=overall_exclusion_list, 
            commentVisibility='Public', 
            commentStatus='Open'
        )
    
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Signature check completed for file {metadata['blobName']} in {tot_time} seconds")
    pg_check_result['time'] = tot_time
 
    return pg_check_result