import time
import logging
from PIL import Image
import numpy as np
import fitz
import re
from blank_page_check.A_all_erso_orchestration_output_dict import print_orchestration_output
from shared_code.utils import blob_download_as_bytes
 
 
def search_keywords_in_text(text, list_of_key_words):
    # Clean the text by replacing all special characters and carriage returns with ' '
    cleaned_text = re.sub(r'\W+|\n', ' ', text).strip()
 
    # Convert the text and keywords to lowercase
    cleaned_text = cleaned_text.lower()
    list_of_key_words = [keyword.lower() for keyword in list_of_key_words]
 
    # Search for each keyword in the text
    for keyword in list_of_key_words:
        if keyword in cleaned_text:
            return True
 
    # If no keyword is found, return False
    return False
 
    
 
def a23_intentional_blank_page_level_operation(page, text="", is_civils= False, is_weldeye=False):
    
    
    pix = page.get_pixmap()#matrix=fitz.Matrix(300/72, 300/72))
    image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
 
    #image.show()
 
    
    # Calculate the center of the page
    width, height = image.size
    center_x, center_y = width / 2, height / 2
    
 
    # this will crop out an area which is 35%(left of center) + 20% (right of center) of the page in width = 55%
    # and
    # 70% in of the page in height
    '''
    55% of Width   | 20% of Width
    ---------------^-----------
    '''
    crop_side_width_pixel_right = width*0.2
    crop_side_width_pixel_left = width*0.35
    crop_side_height_pixels = height*0.45 if (is_civils or is_weldeye) else height*0.35
 
    crop_area = (
        center_x - crop_side_width_pixel_left,
        center_y - crop_side_height_pixels,
        center_x + crop_side_width_pixel_right,
        center_y + crop_side_height_pixels
    )
 
    cropped_image = image.crop(crop_area)
    #cropped_image.show()
    
    # Check if cropped portion is completely blank (assumes blank is white)
    array_cropped_image = np.array(cropped_image)
 
    dark_pixel_count = np.count_nonzero(array_cropped_image < 120)
    light_pixel_count = np.count_nonzero(array_cropped_image > 120)
    
    # --- FIX: Prevent ZeroDivisionError ---
    if light_pixel_count == 0:
    # If everything is dark or no bright pixel exists,
    # treat as non-blank → not an intentionally blank page
        dark_vs_light = float('inf')
    else:
        dark_vs_light = dark_pixel_count*100/light_pixel_count
    
    result = ''
    list_of_key_words = ['Intentionally left blank', 'Allocated Spare', 'LEFT BLANK INTENTIONALLY', 'SECTION NOT USED','CERTIFICATE','Approve','Purchase order','next page','following page','temporary protection', 'not applicable']
    if dark_vs_light < 0.01:
        #if text == "":
        #    text = pytesseract.image_to_string(image)
        if text != "" and text!= " ":
            if search_keywords_in_text(text, list_of_key_words):
                result = "Pass"
            else: result = "Fail"
        else: result = "Fail"
    else: result = "Pass"
 
    return result
 
        
 
# --- main() wil come here ---
def main(metadata: dict) -> dict:
 
    filename = metadata['blobName']
    start_time = time.time()
    logging.info(f"blank pages check started for file {filename}")
 
 
    page_count = metadata["page_count"]
    blob_byte_pdf_file_stream = blob_download_as_bytes(filename)
 
    is_civils = metadata["is_civils"]
    is_weldeye = metadata["is_weldeye"]
    
    doc = fitz.open(stream=blob_byte_pdf_file_stream, filetype='pdf')
    exclusion_list = []
    pages_to_ignore = metadata['illegible_pages'] + list(set(metadata['toc_all_pages']) - set(metadata['toc_bad_pages']))
    if(metadata['is_meh']):
        pages_to_ignore.extend(metadata['meh_drawing_pages'])
 
    for page_index, page in enumerate(doc):
        if page_index+1 not in pages_to_ignore and page_index+1 <= page_count: # the page_count logic is temp. ONLY
            text = metadata[f'page{page_index+1}']['page_content']
            result = a23_intentional_blank_page_level_operation(page, text, is_civils, is_weldeye)
 
            if result == 'Fail':
                exclusion_list.append(page_index+1)
 
 
    pg_check_result = {}
    if len(exclusion_list) == 0:
        pg_check_result =   {
                    "name": "Blank Pages",
                    "comment": "",
                    "commentGrading": "Minor",
                    "documentReference": "Page",
                    "documentReferenceValue": "",
                    "commentVisibility": "Public",
                    "commentStatus": "Open"
        }
    else:
        pg_check_result = print_orchestration_output(
            name="Blank Pages", 
            comment='Blank Pages detected not stating "intentionally left blank" or equivalent on page(s).', 
            commentGrading='Minor', 
            documentReference='Page', 
            defective_page_list=exclusion_list, 
            commentVisibility='Public', 
            commentStatus='Open'
        )
    
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"blank pages check completed for file {metadata['blobName']} in {tot_time} seconds")
    pg_check_result['time'] = tot_time
 
    return pg_check_result