import time
import logging
from page_orientation_check.A_all_erso_orchestration_output_dict import print_orchestration_output
import re
 
 
def main(metadata: dict) -> dict:
    start_time = time.time()
 
    logging.info(f"Page Orientation check started for file {metadata['blobName']}")
 
    page_count = metadata["page_count"]
 
    exception_pages = []
    ignore_pages =  metadata['illegible_pages'] 
    if(metadata['is_meh']):
        ignore_pages.extend(metadata['meh_drawing_pages'])
    for page_num in range(1, page_count+1):
        if page_num not in ignore_pages:
            page_orientation_data = metadata[f'page{page_num}']['page_orientation'] or 'Orientation in degrees: 0'
            match = re.search(r"Orientation in degrees: (\d+)",page_orientation_data)
            page_orientation_angle = match.group(1)
            if int(page_orientation_angle) == 0:
                pass
 
            # Note: For now I'm passing the pages which pytesseract can't handle [returns error for]
            elif int(page_orientation_angle) == -1:
                pass
            else: exception_pages.append(page_num)
 
 
    pg_check_result = {}
    if len(exception_pages) == 0:
        pg_check_result =   {
                    "name": "LTQR Orientation",
                    "comment": "",
                    "commentGrading": "Minor",
                    "documentReference": "Page",
                    "documentReferenceValue": "",
                    "commentVisibility": "Public",
                    "commentStatus": "Open"
        }
    else:
        pg_check_result = print_orchestration_output(
            name="LTQR Orientation", 
            comment='Document Page not orientated correctly.', 
            commentGrading='Minor', 
            documentReference='Page', 
            defective_page_list=exception_pages, 
            commentVisibility='Public', 
            commentStatus='Open'
        )
    
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Page Orientation check completed for file {metadata['blobName']} in {tot_time} seconds")
    pg_check_result['time'] = tot_time
 
    return pg_check_result