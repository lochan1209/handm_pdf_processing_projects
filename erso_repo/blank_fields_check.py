import cv2
import fitz
from PIL import Image, ImageEnhance
import numpy as np
import logging
import time
from shared_code.utils import blob_download_as_bytes, get_drawing_pages
'''
This logic to check if any blank cell is present in a given page and flag that page if it has.
 
Conditions : Don't consider a empty row  as blank while flagging.
 
For MEH doc type:
    --- process_MEH_Weld_inspection_register_page is a special logic for 'Weld Inspection Register Pages' after page 3
    --- for page3, need to ignore certains cells, which are available in MEH_skip_table_cells list
'''
 
##
""" 
    Crops the center portion of an image based on specified percentage.
    Input: numpy array image and crop percentage
    Output: Cropped center portion of the image
    """    
def crop_center(img, crop_percent=20):
    height, width = img.shape[:2]
    crop_width = int(width * crop_percent / 100)
    crop_height = int(height * crop_percent / 100)
    start_x = (width - crop_width) // 2
    start_y = (height - crop_height) // 2
    return img[start_y:start_y+crop_height, start_x:start_x+crop_width]
 
    """
     Extracts a specific portion from the left side of the image.
     Input: numpy array image
     Output: Left cropped portion (2-30 pixels from left, excluding bottom 2 pixels)     
    """
def crop_left(img):
    return img[:-2,2:30]
 
    """     
    Extracts a specific portion from the right side of the image.
    Input: numpy array image
    Output: Right cropped portion (excluding last 30 pixels and bottom 2 pixels)     
    """ 
def crop_right(img):
    return img[:-2,:-30]
 
    """     
    Calculates percentage of white pixels in an image.     
    Input: numpy array image     
    Output: Percentage of pixels with value > 150 (considered white)     
    """
def get_white_pixel_percentage(sub_img):
    return np.sum(sub_img > 150) / sub_img.size * 100
 
 
    """    
    Compares two sets of coordinates (x,y,w,h) within specified tolerance.
    Input: Two coordinate tuples and tolerance value
    Output: Boolean indicating if coordinates match within tolerance     
    """
def is_coordinate_match(coord1, coord2, tolerance=20):
    x1, y1, w1, h1 = coord1
    x2, y2, w2, h2 = coord2
    return (abs(x1 - x2) <= tolerance and 
            abs(y1 - y2) <= tolerance and 
            abs(w1 - w2) <= tolerance and 
            abs(h1 - h2) <= tolerance)
 
    """
    Multi-step validation of white space in an image:
    1. Checks overall white percentage
    2. If >98% white, validates center portion
    3. If center valid, checks left edge
    4. If left valid, checks right edge 
    Returns True if area is confirmed as blank field
    """
def check_white_percentage(cropped):
    white_pixel_percentage = get_white_pixel_percentage(cropped)
    if white_pixel_percentage > 98:
        if(white_pixel_percentage!=100):
            center_cropped = crop_center(cropped,20)
            white_pixel_percentage = get_white_pixel_percentage(center_cropped)    
            if(white_pixel_percentage>99.5):
                left_cropped = crop_left(cropped)
                white_pixel_percentage = get_white_pixel_percentage(left_cropped)
                if(white_pixel_percentage>99.5):
                    right_cropped = crop_right(cropped)
                    white_pixel_percentage = get_white_pixel_percentage(right_cropped)
        return white_pixel_percentage > 99.5
    return False
    """     
    Validates individual contour dimensions and checks for blank field.
    Input: Image and contour
    Output: Boolean indicating if contour contains blank field
    """
def process_contour(img, contour):
    x, y, w, h = cv2.boundingRect(contour)
    if all([w > 50, w < img.shape[1], h > 30, h < img.shape[0]/2]):
        cropped = img[y:y+h, x:x+w]
        if check_white_percentage(cropped):
            return True
    return False
 
 
    """     
    Processes a specific column of the document:
    1. Applies threshold to create binary image
    2. Finds contours 
    3. Checks each contour for blank fields
    Returns True if any blank fields found
    """
def process_column(column_img):
    _, binary_image = cv2.threshold(column_img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary_image, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    return any(process_contour(column_img, contour) for contour in contours)
 
    """
    Special processing for MEH_Weld_inspection_register_page based on document size:
    - For 6-page docs: Checks first column (0-168 pixels)
    - For morethan 7 page docs: Checks combined columns (163-495 pixels)
    """
def process_MEH_Weld_inspection_register_page(gray_image, doc_size):
    if doc_size >5:
        if(process_column(gray_image[:, 0:168])):
            return True
    if doc_size >=7:
        return process_column(gray_image[:, 163:495])
    return False
 
    """     
    Processes regular page contours:
    1. Validates contour dimensions
    2. Groups fields by row
    3. Categorizes as blank or non-blank
    4. Checks for blank/non-blank pairs in same row
    Returns True if valid blank field found     
    """
def process_regular_contour(contour, gray_image, threshold_width, max_height, pix_width, row_fields, row_tolerance):
    x, y, w, h = cv2.boundingRect(contour)
    if w > threshold_width and w < pix_width and h > 30 and h < max_height:
        row_key = y // row_tolerance * row_tolerance
        if row_key not in row_fields:
            row_fields[row_key] = {'blank': [], 'non_blank': []}
        cropped = gray_image[y+5 : y+h-5, x+5 : x+w-5]
        if check_white_percentage(cropped):
            row_fields[row_key]['blank'].append((x, y, w, h))
        else:
            row_fields[row_key]['non_blank'].append((x, y, w, h))
        return bool(row_fields[row_key]['blank'] and row_fields[row_key]['non_blank'])
    return False
 
    """     
    Main processing function:
    1. Initializes parameters based on document type
    2. Processes each page:
    - Special handling for page MEH_Weld_inspection_register_page of MEH doc
    - Regular processing for other pages 
    3. Tracks pages with blank fields
    4. Generates formatted result with:
    - Comment         
    - Page references 
    - Processing time 
    - Status information     
    """
def main(metadata:dict):
    start_time = time.time()
    flagged_pages = []    
    filename = metadata["blobName"]
    logging.info(f"Starting  'Blank Fields Check' for file: {filename}")
    file_bytes = blob_download_as_bytes(filename)
    pdf_file = fitz.open(stream=file_bytes, filetype='pdf')    
    ignore_pages = metadata['illegible_pages']    
    threshold_width = 120 if metadata['is_meh'] else 50
    max_height = 245 if metadata['is_meh'] else None
    MEH_skip_table_cells = {3:[(556, 1543, 1307, 60),(148, 1168, 340 ,60)]} if metadata['is_meh'] else {}
    MEH_Weld_inspection_register_pages = [4]
    if metadata['is_meh']:
        ignore_pages.extend(metadata['meh_drawing_pages'])
 
    # skipping drawing pages for weld eye 5 and 8 contracts
    
    if metadata['is_weldeye']:
        drawing_pages = get_drawing_pages(metadata=metadata, pdf_file=pdf_file, blob_filename=filename)
        if drawing_pages:
            ignore_pages.extend(drawing_pages)
            ignore_pages = list(dict.fromkeys(ignore_pages)) #removes duplicate page numbers
            
    logging.info(f"list of pages to be ignored in blank fields check for file {filename} : {ignore_pages}")
    doc_timeOut = 300 #seconds
    for page_num, page in enumerate(pdf_file):        
        if page_num+1 not in ignore_pages and (page_num+1) <= metadata['page_count']:
            if(metadata['is_civils'] and page_num+1==1):
                continue
            if(time.time() - start_time > doc_timeOut):
                break
            pix = page.get_pixmap(dpi=300)    
            page_arr = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            enhancer = ImageEnhance.Sharpness(page_arr)
            page_arr = enhancer.enhance(25)
            page_arr = np.array(page_arr)
 
            if page_num + 1 in MEH_Weld_inspection_register_pages and metadata['is_meh']:
                page_arr = page_arr[300:pix.height, 1850:2345]
                gray_image = cv2.cvtColor(page_arr, cv2.COLOR_RGB2GRAY)
                if process_MEH_Weld_inspection_register_page(gray_image, pdf_file.page_count):
                    flagged_pages.append(page_num+1)
                continue
 
            gray_image = cv2.cvtColor(page_arr, cv2.COLOR_RGB2GRAY)
            _, binary_image = cv2.threshold(gray_image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)    
            contours, _ = cv2.findContours(binary_image, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
 
            if not metadata['is_meh']:                
                max_height = pix.height/2
 
            row_fields = {}
            row_tolerance = 2
            exclude_cells = MEH_skip_table_cells.get(page_num+1, [])
 
            for contour in contours:
                x, y, w, h = cv2.boundingRect(contour)
                if metadata['is_meh'] and y >= 2900:
                    continue
 
                if any(is_coordinate_match((x, y, w, h), exclude_coord) for exclude_coord in exclude_cells):
                    continue
 
                if process_regular_contour(contour, gray_image, threshold_width, max_height, pix.width, row_fields, row_tolerance):
                    flagged_pages.append(page_num+1)
                    break
 
    comment = ""
    documentReferenceValue = ""
    if flagged_pages:
        comment = "Blank Fields located on page(s)."       
        if len(flagged_pages) > 10:        
            documentReferenceValue = f"Page {','.join([str(x) for x in flagged_pages[:10]])}...(X)"
        else:
            documentReferenceValue = f"Page {','.join([str(x) for x in flagged_pages])}"
 
    pg_check_result = {
        "name": "Blank Fields",
        "comment": comment,
        "commentGrading": "Minor",
        "documentReference": "Page",
        "documentReferenceValue": documentReferenceValue,
        "commentVisibility": "Public",
        "commentStatus": "Open"
    }
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Blank Fields Check is completed for file {filename} in {tot_time} seconds") 
    pg_check_result['time'] = tot_time          
    return pg_check_result