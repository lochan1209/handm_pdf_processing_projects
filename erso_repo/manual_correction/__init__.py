# from pathlib import Path
import fitz
import time
from shared_code.utils import *
import logging
from manual_correction.digital_blacktapes import black_tape_finder
from manual_correction.crossed_out import crossed_out_finder
from manual_correction.merge_bboxes import merge_boxes, merge_boxes_dist
from manual_correction.yolo_predict import yolo_predict
import base64
from PIL import Image
from io import BytesIO
# import pandas as pd
import os
 
 
endpoint_retries = 15
 
def phi3_vison_prompt_json(prompt, img):
    prompt_json = {
                "input_data": 
                {
                    "inputs": {
                        "messages": [
                            {
                                "role": "user",
                                "content": prompt
                            }
                        ],
                        "image": img,
                        "doc_type": 'image'
                    }
                }
            }
    return prompt_json
    
 
def inference(tcid, file_nm, invalid_pgs_lst,start_time,doc_timeOut, dpi_increase=True):
    
    pages = fitz.open(stream=blob_download_as_bytes(file_nm),filetype='pdf')
    # total_pages = len(pages)
    # logging.info(f"total_pages {total_pages}")
    # digital black-tapes logic
    black_tape_pg_nos = []
    try:
        black_tape_pg_nos = black_tape_finder(pages,start_time,doc_timeOut, invalid_pgs_lst)
    except:
        pass
    if len(black_tape_pg_nos) > 10:
        return black_tape_pg_nos
    # if a page has digital black-tapes then no need to check through yolo
    if len(black_tape_pg_nos) !=0:
        invalid_pgs_lst.extend(black_tape_pg_nos)
 
 
    # crossed-out pages logic (no need to check on black-tape pages, but check on all other pages)
    flagged_pages = crossed_out_finder(pages, black_tape_pg_nos, invalid_pgs_lst,start_time,doc_timeOut)
    print(f'crossed_out_pgs: {flagged_pages}')
    if len(flagged_pages) > 10:
        return flagged_pages
 
    # if a page is crossed-out then no need to check through yolo
    invalid_pgs_lst.extend(flagged_pages)
 
    strk_pg_nos, page_numbers = [], flagged_pages
    
    for page_no in range(len(pages)):
        if(time.time() - start_time > doc_timeOut):
            break
        page_no = page_no + 1
        if page_no not in invalid_pgs_lst:
 
            # print("-------->", page_no)
            #logging.info(f'correction check started for {file_nm}  ---> {page_no}')
            if dpi_increase:
                try:
                    pix1= pages[page_no-1].get_pixmap(dpi=300).tobytes()
                    # pix1= pages[page_no-1].get_pixmap()
                except:
                    pix1= pages[page_no-1].get_pixmap().tobytes()
    
            else:
                pix1= pages[page_no-1].get_pixmap().tobytes()
 
            image = Image.open(BytesIO(pix1))
            buffered = BytesIO()
            image.save(buffered, format='PNG')
            img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
            input = {
                "input_data": 
                {
                    "inputs": {
                        "threshold":0.2,
                        "image": img_str,
                        "doc_type": 'image'
                        }
                    
                }
            }
 
            cnt = 0
            cnt_ssl = 0
            
            while cnt < endpoint_retries or cnt_ssl < endpoint_retries:
                try:
                    preds = yolo_predict(input)
                    cnt_ssl = endpoint_retries
                except:
                    cnt_ssl = cnt_ssl + 1
                    preds = 'error_ssl'
                    logging.info(f"Manual Correction YOLO check by SSL Error Retrying for file for {file_nm}  ---> page:{page_no}")
 
                    
                if preds == 'error':
                    cnt = cnt +1
                    logging.info(f"Manual Correction YOLO check by Azure ML ENDPOINT Retrying for file for {file_nm}  ---> page:{page_no}")
 
                else:
                    cnt = endpoint_retries
            
            if preds == 'error':
                logging.info(f"Manual Correction YOLO check by phi3 Azure ML error for file for {file_nm}  ---> page:{page_no}")
                raise Exception('Yolo endpoint failed after retries due to Azure ML endpoint error')
            elif preds == 'error_ssl':
                logging.info(f"Manual Correction YOLO check by phi3 SSL error for file for {file_nm}  ---> page:{page_no}")
                raise Exception('Yolo endpoint failed after retries due to SSL error')
 
    
            #logging.info(f"Manual Correction Yolo check completed for file for {file_nm}  ---> page:{page_no}")
            preds = json.loads(preds)
            tol_x = 150
            tol_y = 50
 
            blk_tape_preds = {'scores':[], 'labels': [], 'boxes': [], 'actual_labels': []}
            strk_preds = {'scores':[], 'labels': [], 'boxes': [], 'actual_labels': []}
            blk_tp_found = 0
            for lbl in range(len(preds['actual_labels'])): 
                if preds['actual_labels'][lbl] == 'black-tape':
                    if preds['scores'][lbl] >=0.80:
                        blk_tape_preds['scores'].append(preds['scores'][lbl])
                        blk_tape_preds['labels'].append(preds['labels'][lbl])
                        blk_tape_preds['boxes'].append(preds['boxes'][lbl])
                        blk_tape_preds['actual_labels'].append(preds['actual_labels'][lbl])
                        black_tape_pg_nos.append(page_no)
                        page_numbers.append(page_no)
                        blk_tp_found = 1
                        break
 
                if preds['actual_labels'][lbl] == 'strikethrough':
                    strk_preds['scores'].append(preds['scores'][lbl])
                    strk_preds['labels'].append(preds['labels'][lbl])
                    strk_preds['boxes'].append(preds['boxes'][lbl])
                    strk_preds['actual_labels'].append(preds['actual_labels'][lbl])
 
            if len(page_numbers) > 10:
                return page_numbers
            preds = strk_preds
            boxes = preds['boxes']
            # If a page has blacktape dont check for strikethrough
            if len(boxes) !=0 and blk_tp_found == 0:
                boxes = merge_boxes(boxes, iou_threshold=0.01)
                boxes = merge_boxes_dist(boxes, distance_threshold=350)
                labels = preds['labels'][0:len(boxes)] 
 
                for predict_strk in range(len(boxes)):
                    box = boxes[predict_strk]
                    w1, h1 = image.size
                    x = box[0]
                    x2 = box[2]
                    y2 =box[1]
                    y = box[3]
                    crop = image.crop((x-4, y2, x2, y))
                    # crop.save(f"./{val_yolo_phi3_iou}/crops/{file}_{predict_strk}.png")
                    buffered = BytesIO()
                    crop.save(buffered, format='PNG')
                    crop_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
 
                    prompt = "<|image_1|> Does any word in the image been struckthrough or corrected manually? Strikethrough means the word has a line passing through the text with ink pen stroke ? Corrections are when a word is overwritten or scribbled out. Start your answer with Yes or no and provide an explanation in detail?"
                    input = phi3_vison_prompt_json(prompt, crop_str)
                    cnt = 0
                    cnt_ssl = 0
                    
                    while cnt < endpoint_retries:
                        while cnt_ssl < endpoint_retries:
                            try:
                                strk_phi3_preds = phi3_vision_predict(input)
                                cnt_ssl = endpoint_retries
                            except:
                                cnt_ssl = cnt_ssl + 1
                                strk_phi3_preds = 'error_ssl'
                                logging.info(f"Manual Correction Strikethrough check by phi3 SSL Retrying for file for {file_nm}  ---> page:{page_no}")
                            
                        if strk_phi3_preds == 'error':
                            cnt = cnt +1
                            logging.info(f"Manual Correction Strikethrough check by Azure ML ENDPOINT Retrying for file for {file_nm}  ---> page:{page_no}")
 
                        else:
                            cnt = endpoint_retries
                            
                    if strk_phi3_preds == 'error':
                        logging.info(f"Manual Correction Strikethrough check by phi3 Azure ML error for file for {file_nm}  ---> page:{page_no}")
                        raise Exception('Strikethrough prompt for phi3-vision endpoint for correction check failed after retries due to Azure ML endpoint error')
                    
                    elif strk_phi3_preds == 'error_ssl':
                        logging.info(f"Manual Correction Strikethrough check by phi3 SSL error for file for {file_nm}  ---> page:{page_no}")
                        raise Exception('Strikethrough prompt for phi3-vision endpoint for correction check failed after retries due to SSL error')
                    
                    strk_phi3_preds = (json.loads(json.loads(strk_phi3_preds.decode()))['predictions']['output']).lower()
                    
                    
                    
                    #logging.info(f"Manual Correction strikethrough by phi3 completed for file for {file_nm}  ---> page:{page_no} with pred {strk_phi3_preds}")
                    if strk_phi3_preds.startswith("yes"):
                        correction_detected = True
                        box = boxes[predict_strk]
                        w1, h1 = image.size
                        x = max(min(box[0], box[2]) - tol_x, 0)
                        x2 = min(max(box[0], box[2]) + tol_x, w1)
                        y2 = min(max(box[1], box[3]) + tol_y, h1)
                        y = max(min(box[1], box[3]) - tol_y, 0)
                        crop_dt = image.crop((x, y, x2, y2))
                        # preds['file'] = file_nm
                        # preds['tcid'] = tcid
                        # preds['page_no'] = page_no
                        # preds['client_annot'] = client_annot
                        # end_time = time.time()
                        # tot_time = end_time - start_time
                        # preds['page_time'] = tot_time
 
                        buffered = BytesIO()
                        crop_dt.save(buffered, format='PNG')
                        crop_dt = base64.b64encode(buffered.getvalue()).decode('utf-8')
                        
 
                        ################################################################
                        ###############PHI3-VISION FOR DATE AND SIGNATURE START##########  
                        # currently for first iteration we are only prompting for date and assuming date will be followed by signature. As it is difficult to differentiate betweeen handwritten corrections and handwritten signatures
                        # prompt = "<|image_1|> Is there a handwritten signature present in the image. Note signature can't be a date. Start your answer with Yes or no?"
                
 
                        prompt = "<|image_1|> Is there a handwritten date present in the image ? Note signature can't be a date. Start your answer with Yes or no?"
                        # input['input_data']['inputs']['messages'][0]['content'] = prompt
                        input = phi3_vison_prompt_json(prompt, crop_dt)
                        
                        cnt = 0
                        cnt_ssl = 0
                        # for ssl errors try for retry limit
                        while cnt < endpoint_retries:
                            while cnt_ssl < endpoint_retries:
                                try:
                                    date_preds = phi3_vision_predict(input)
                                    cnt_ssl = endpoint_retries
                                except:
                                    cnt_ssl = cnt_ssl + 1
                                    date_preds = 'error_ssl'
                                    logging.info(f"Manual Correction Date check by phi3 SSL Retrying for file for {file_nm}  ---> page:{page_no}")
                                
                            if date_preds == 'error':
                                cnt = cnt +1
                                logging.info(f"Manual Correction Date check by phi3 Azure ML Retrying for file for {file_nm}  ---> page:{page_no}")
 
                            else:
                                cnt = endpoint_retries
 
                        if date_preds == 'error':
                            logging.info(f"Manual Correction date check by phi3 Azure ML error for file for {file_nm}  ---> page:{page_no}")
                            raise Exception('Date prompt for phi3-vision endpoint for correction check failed after retries due to Azure ML endpoint error')
                        if date_preds == 'error_ssl':
                            logging.info(f"Manual Correction date check by phi3 SSL error for file for {file_nm}  ---> page:{page_no}")
                            raise Exception('Date prompt for phi3-vision endpoint for correction check failed after retries due to SSL error')
                        
                        date_preds = (json.loads(json.loads(date_preds.decode()))['predictions']['output']).lower()
                        
 
 
                        ################################################################
                        ###############PHI3-VISION END FOR DATE AND SIGNATURE END##########
 
 
                        # logging.info(f"date_pred: {date_preds}")
                        #logging.info(f"Manual Correction date check by phi3 completed for file for {file_nm}  ---> page:{page_no} with pred {date_preds}")
                        preds["date_pred"] = date_preds.lower()
                        # signature_detected = True if preds["signature_pred"].startswith("yes") else False
                        date_detected = True if preds["date_pred"].startswith("yes") else False
 
                        if correction_detected and (not date_detected):
                            strk_pg_nos.append(page_no)
                            page_numbers.append(page_no)
                            break
 
 
        if len(page_numbers) > 10:
            return page_numbers
    return page_numbers
            
 
 
def generate_doc_ref_val(input_list):
    if len(input_list) > 10:        
        documentReferenceValue = f"Page {','.join([str(x) for x in input_list[:10]])}...(X)"
    else:
        documentReferenceValue = f"Page {','.join([str(x) for x in input_list])}"
    return documentReferenceValue
 
 
 
 
def main(metadata):
 
    invalid_manual_correction ={
    "name": "Manual Correction",
    "comment": "Correction located without initials and dates on page(s)",
    "commentGrading": "Minor",
    "documentReference" : "Page",
    "documentReferenceValue": "",
    "commentVisibility" : "Public",
    "commentStatus" : "Open"
}
    file_name = metadata['blobName']
    tcid =  str(metadata["nnbDoc_id"])
    invalid_pages = metadata['illegible_pages'] + (metadata['drawing_pages'] if metadata['is_civils'] else [])
    start_time = time.time()
    doc_timeOut = 600 #seconds
    skipManulCorrection = False
    mehContractIdList = ['28455','28596', '28597', '29817', '47894', 'HK2721', 'HK4102', 'HK4102-1', 'HK4102-2', 'HK4102-3', 'HK4102-4', 'HK4284', 'HK4286', 'HK4291-1', 'HK4297-2','HK8010-HVAC-ITR', 'HK8010-IEG-ITR', 'OH3631', 'OH3631-2', 'OH3631-4', 'OH3631-5','HK8010-IEG-ITR','HK8010-HVAC-ITR']
    if metadata['nnbDoc_contractID'] in mehContractIdList:
        skipManulCorrection = True
    
    logging.info(f"Manual correction check started for file {metadata['blobName']}")
    if(not metadata['is_meh'] and  skipManulCorrection == False):
        page_count = metadata['page_count']
        for page_num in range(1, page_count+1):
            # page having image area less than 50% is being considered as non-scanned and we are not running the check on it as page is digitally created
            # illegilbe pages we are not considering
            percent_size_page_largest_image = metadata[f'page{page_num}']['scan_percentage'] 
            if percent_size_page_largest_image <50:
                invalid_pages.append(page_num)
 
        invalid_pages = list(set(invalid_pages))
 
        page_numbers = inference(tcid, file_name, invalid_pages,start_time,doc_timeOut, dpi_increase=True)
        page_numbers = sorted(page_numbers)
    else:
        page_numbers = []
    if len(page_numbers) != 0:
        invalid_manual_correction["documentReferenceValue"] = generate_doc_ref_val(page_numbers) 
        end_time = time.time() 
        tot_time = end_time - start_time
        invalid_manual_correction['time'] = tot_time 
        logging.info(f"Manual Correction check completed for file {metadata['blobName']} in {tot_time} seconds")
        return invalid_manual_correction
    else:
        invalid_manual_correction["comment"] = ""
        end_time = time.time() 
        tot_time = end_time - start_time
        invalid_manual_correction['time'] = tot_time
        logging.info(f"Manual Correction check completed for file {metadata['blobName']} in {tot_time} seconds")
        return invalid_manual_correction