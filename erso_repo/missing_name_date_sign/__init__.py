import fitz
import json, re
from  PIL import Image
import time 
import logging
from io import BytesIO
import base64
from shared_code.utils import phi3_vision_predict, blob_download_as_bytes
 
def get_page_image(page):   
    pixmap = page.get_pixmap(dpi=300)
    image = Image.frombytes('RGB',[pixmap.width,pixmap.height],pixmap.samples)
    return image
 
def call_vision(prompt, img_str):
 
    input = {
            "input_data": 
            {
                "inputs": {
                    "messages": [
                        {
                            "role": "Find signature",
                            "content": prompt
                        }
                    ],
                    "image": img_str,
                    "doc_type": 'image',
                    "max_new_tokens": 1024
                }
            }
        }
    return json.loads(json.loads(phi3_vision_predict(input).decode()))['predictions']['output']
 
def main(metadata:dict):
    logging.info(f"Missing Signatures names and dates check started for file {metadata['blobName']}")
    start_time = time.time()
    filename = metadata['blobName']
    filebytes = blob_download_as_bytes(metadata['blobName'])
    pdf_file = fitz.open(stream=filebytes, filetype='pdf')  
    page_nums = range(pdf_file.page_count)
    missing_pages = []
    ignore_pages =  metadata['illegible_pages'] 
 
    if(metadata['is_meh']):
        ignore_pages.extend(metadata['meh_drawing_pages'])
    electricTemplateIds = ['HK8010-IEG-ITR','HK8010-HVAC-ITR','HK8010-ALL','HK8010-BNI-LTQR','HK8010-CI-BOP','HK8010-BNI','HK8010-PIPE-TRA','HK8010-HVAC','HK8010-IEG','HK8010-ELEC-TRA','HK8010-PIPE-TEM','HK8010-IED','HK8010-BNI-ITR','HK8010-BOP-LTQR','HK8010-ALL-LTQR','HK8010-HVAC-LTQR','HK8010-ELEC-TEM','HK8010-MISC-TEM','HK8010-HVAC-TEM','HK8010-IEG-LTQR','HK8010-I&C','HK8010-IED-LTQR','HK8010-BOP-ITR','HK8010-IED-ITR']
    textToReplace = 'surveillance stamp and signature'
    skipSignWordsinPara = False
    if metadata['nnbDoc_contractID'] in electricTemplateIds: 
        skipSignWordsinPara = True
    for page_num,page in enumerate(pdf_file):
        if page_num+1 not in ignore_pages and page_num+1 <=metadata['page_count']:
            text = metadata[f'page{page_num+1}']['page_content']
            if skipSignWordsinPara and textToReplace.lower() in text.lower():
                text = text.replace(textToReplace,'')
            image = get_page_image(page)
 
            if (len(page_nums) > 2 and page_num <=1) : # if the page is more than 2 pages then skip first 2 pages 
                continue
            #pattern = r'\b(visa|sign)\w*'
            pattern = r'\b(Signature|Visa)\b' # matches if the word starts with sign or visa to match signature
            matches = re.findall(pattern, text, re.IGNORECASE)
            
            if matches :
                buffered = BytesIO()
                image.save(buffered, format='PNG')
                img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
                new_prompt = "I am looking for signatures within a given document, specifically where signature is accompanied by the signer's  name and the date. These signature can be either hand written or digital. Some signatures may be digital signatures, in which case 'digitally signed by [Name]' will be mentioned. Requirement is each signature must be found along side the correcponding name individual who signed it, as well the date on which document was signed. Please check the document to identify one or more signature(s), name(s), date(s). If a signature meets the condition of having both signer's name and date are present, return True, otherwise return  False"
                if metadata['is_meh']:
                    #logging.info(f"Missing Signatures names and dates MEH -doc, checking for 3rd party sign {metadata['blobName']}")
                    new_prompt = "Examine the table for the presence of handwritten signatures in the designated blocks. Verify if the following blocks contain handwritten signatures: 1. Technician 2. Reviewer Name, Ignore the signature in the ‘3rd Party Approver’ block. Confirm the presence or absence of signatures in the specified blocks while disregarding any other details then return True otherwise return False"
                try:
                    response = call_vision(f'<|image_1|> {new_prompt}.', img_str)
                    if response.lower().strip() == "false":
                        missing_pages.append(page_num+1)
                        #logging.info(f"Missing Signatures names and dates - {metadata['blobName']}")
                except:
                    logging.error(f"Error in the processing name date and signature when passed to GEN AI ---> {filename} and page num {str(page_num+1)}")
                            
    sign_comment = ""
    date_comment = ""
    name_comment = ""
    documentReferenceValue = ""
    if missing_pages:
        sign_comment = "Signatures missing on pages(s)."       
        date_comment = "Dates missing in signature field on page(s)"       
        name_comment = "Printed name missing in signature field on page(s)"       
        if len(missing_pages) > 10:        
            documentReferenceValue = f"Page {','.join([str(x) for x in missing_pages[:10]])}...(X)"
        else:
            documentReferenceValue = f"Page {','.join([str(x) for x in missing_pages])}"
 
 
    return_signatures_missing = {
                        "name": "Signature",
                        "comment": sign_comment, #
                        "commentGrading": "Minor",
                        "documentReference": "Page",
                        "documentReferenceValue": documentReferenceValue,
                        "commentVisibility" : "Public",
                        "commentStatus" : "Open"
                    }
    return_dates_missing = {
                        "name": "Date of Signature",
                        "comment": date_comment, #
                        "commentGrading": "Minor",
                        "documentReference": "Page",
                        "documentReferenceValue": documentReferenceValue,
                        "commentVisibility" : "Public",
                        "commentStatus" : "Open"
                    }
    return_names_missing = {
                        "name": "Printed Name",
                        "comment": name_comment, #
                        "commentGrading": "Minor",
                        "documentReference": "Page",
                        "documentReferenceValue": documentReferenceValue,
                        "commentVisibility" : "Public",
                        "commentStatus" : "Open"
                    } 
    end_time = time.time()
    tot_time = end_time - start_time
 
    logging.info(f"Missing Signatures names and dates check completed for file {metadata['blobName']} in {tot_time} seconds") 
    return_signatures_missing['time'] = tot_time
    return_dates_missing['time'] = tot_time
    return_names_missing['time'] = tot_time
 
    return return_signatures_missing, return_dates_missing, return_names_missing