import fitz
from PIL import Image
from shared_code.utils import phi3_vision_predict
from io import BytesIO
import base64
import json
import ast
import re
from shared_code.utils import blob_download_as_bytes
import time
import logging
from string import digits
 
 
def get_page_image(page):   
    pixmap = page.get_pixmap(dpi=300)
    image = Image.frombytes('RGB',[pixmap.width,pixmap.height],pixmap.samples)
    return image
 
def is_content_order(content_list):
    content_pagenums =[]
    # Extract integers from the second element of each tuple
    for item in content_list:
        matches = re.findall('\d+',str(item[1]))
        content_pagenums.append(int(matches[0]))
    # Check if the list of integers is sorted
    #print(content_pagenums)
    return all(content_pagenums[i] <= content_pagenums[i + 1] for i in range(len(content_pagenums) - 1)), content_pagenums
 
def extract_list(response_text):
    # Extract the list part from the response
    list_str = re.search(r'\[(.*)\]', response_text).group(1)
    
    # Split the string into individual tuple strings
    tuple_strings = re.findall(r'\("([^"]+)",\s*(\d+(?:\s*-\s*\d+)?)\)', list_str)
    
    # Convert tuple strings to actual tuples, handling page ranges
    response_list = []
    for title, pages in tuple_strings:
        if '-' in pages:
            start_page = int(pages.split('-')[0].strip())
            response_list.append((title, start_page))
        else:
            response_list.append((title, int(pages)))
    return response_list
 
def compare_strings_ignore_special(title, page_text):
    # Function to remove special characters
    def remove_special_chars(s):
        # Remove special characters
        cleaned = re.sub(r'[^a-zA-Z0-9\s]', '', s)
        # Replace multiple spaces with single space and strip
        cleaned = ' '.join(cleaned.split())
        return cleaned
    # Remove special characters from both strings
    cleaned_title = remove_special_chars(title.lower())
    cleaned_page_text = remove_special_chars(page_text.lower())
    # Compare the cleaned strings
    return cleaned_title in cleaned_page_text
 
def main(metadata:dict):
    start_time = time.time() 
    flagged_section = ""
    comment = ""
    toc_page = ""    
    filename = metadata["blobName"] #starter_input
    logging.info(f"Starting  'Table of Contents Check' for file: {filename}")
    logging.info(f"received metadata: {metadata}")
    file_bytes = blob_download_as_bytes(filename)
    pdf_file = fitz.open(stream=file_bytes, filetype='pdf')    
    bookmarks_list = pdf_file.get_toc()
    response = ""
    bm_comment = ""
    is_content_order_flag = False
    toc_all_pages = []
    toc_bad_pages = []
    skipTocCheck = False
    mehContractIdList = ['28455', '28596', '28597', '29817', '47894', 'HK2721', 'HK4102', 'HK4102-1', 'HK4102-2', 'HK4102-3', 'HK4102-4', 'HK4284', 'HK4286', 'HK4291-1', 'HK4297-2', 'OH3631', 'OH3631-2', 'OH3631-4', 'OH3631-5','HK8010-IEG-ITR','HK8010-HVAC-ITR','HK8010-ALL','HK8010-BNI-LTQR','HK8010-CI-BOP','HK8010-BNI','HK8010-PIPE-TRA','HK8010-HVAC','HK8010-IEG','HK8010-ELEC-TRA','HK8010-PIPE-TEM','HK8010-IED','HK8010-BNI-ITR','HK8010-BOP-LTQR','HK8010-ALL-LTQR','HK8010-HVAC-LTQR','HK8010-ELEC-TEM','HK8010-MISC-TEM','HK8010-HVAC-TEM','HK8010-IEG-LTQR','HK8010-I&C','HK8010-IED-LTQR','HK8010-BOP-ITR','HK8010-IED-ITR','GEN0456-3']
    if metadata['nnbDoc_contractID'] in mehContractIdList:
        skipTocCheck = True
 
    if(metadata["page_count"]>3 ) and metadata['nnbDoc_docSubType']!="Quality Release Certificate" and not metadata['is_meh'] and not metadata['is_civils'] and not skipTocCheck:
        for page_num,page in enumerate(pdf_file):
            if page_num<5 and page_num+1 <= metadata["page_count"]:
                text = metadata[f'page{page_num+1}']['page_content']
                image = get_page_image(page)
                if True : #('content' in text.lower()):
                    buffered = BytesIO()
                    image.save(buffered, format='PNG')
                    img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')  
                    input = {
                    "input_data": 
                    {
                        "inputs": {
                            "messages": [
                                {
                                    "role": "Table of Content Inspector",
                                    "content": f'<|image_1|> Is there is table of contents or table of content or content or contents or Index or list of sections available? If yes, provide me the section names and number after section names as page numbers. Give me in the form of python list, example :Yes - [("section name1",pagenumber1),("section name2",pagenumber2)] or No'
                            
                                }
                            ],
                            "image": img_str,
                            "doc_type": 'image',
                            "max_new_tokens": 1024
                        }
                    }
                    }
                    try : 
                        response = json.loads(json.loads(phi3_vision_predict(input).decode()))['predictions']['output']
                        #print(response)
                        if('Yes' in response):
                            toc_page = page_num + 1 # indexing
                            break
                    except Exception as e:
                        toc_page = 0
                        logging.error(f"ToC check failed for GenAI call. Filename: {filename}, Page#: {page_num+1}. Error: {str(e)[0:250]}")
 
 
    
    content_list = []
    
    if ('Yes' in response and len(response.strip())>10):
        try:
            content_list = extract_list(response)
        except:
            content_list = []
 
        if len(content_list) >0:
            is_content_order_flag, toc_all_pages = is_content_order(content_list)         
            if(is_content_order_flag):
                for item in content_list:
                    page_num = 0
                    #exctrating the page number if item[1] is like 'page1'
                    matches = re.findall('\d+',str(item[1]))
                    if(matches):
                        page_num = int(matches[0])
                    if(page_num>int(toc_page)):
                        if(f"page{page_num}" in metadata):
                            text = metadata[f'page{page_num}']['page_content']
                        else:
                            text = ""
                        title = item[0].lower()
                        if ('content' not in title and 'index' not in title ):
                            if(not compare_strings_ignore_special(title,text)):
                                comment = "Table of Contents does not match the actual content." #Table of content found, but one of the section is not available
                                toc_bad_pages.append(page_num)
                                #break
            else:
               comment = "Table of Contents does not match the actual content."
        
                ## bookmarks hyperlink ##
        logging.info(f"Starting  'Bookmarks Check' for file: {filename}") 
        if(len(bookmarks_list) > 0) and metadata['nnbDoc_docSubType']!="Quality Release Certificate" and len(content_list)>0 and not metadata['is_meh'] and not metadata['is_civils']:     
            if(comment):
                bm_comment = "Bookmarks are not correctly formatted/hyperlinked"
            else:     
                if (len(bookmarks_list) >= len(content_list)):
                    for idx, item in enumerate(content_list):
                        remove_digits = str.maketrans('', '', digits)
                        content_string = content_list[idx][0].translate(remove_digits).strip()
                        bookmark_string = bookmarks_list[idx][1].translate(remove_digits).strip()
                        content_page =  content_list[idx][1] # check the page number of TOC
                        bookmark_page = bookmarks_list[idx][2] # check the page number of the bookmarks
                        if (content_string is not bookmark_string) and (content_page is not bookmark_page): # match the strings, toc and bookamrks
                            bm_comment = "Bookmarks are not correctly formatted/hyperlinked"
                            break
    
    if(toc_page=="" and metadata["page_count"]>3 and metadata['nnbDoc_docSubType']!="Quality Release Certificate") and not metadata['is_meh'] and not metadata['is_civils'] and not skipTocCheck: # Table of content is not available # skipping the TOC check for electrical templates
            comment = "No Contents listed."
   
    pg_check_result = {
        "name": "Table of Contents",
        "comment": comment,
        "commentGrading": "Minor",
        "documentReference": "Section",
        "documentReferenceValue": "",
        "commentVisibility": "Public",
        "commentStatus": "Open"
    }
 
    bm_check_result = {
                        "name": "Bookmarks",
                        "comment": bm_comment,
                        "commentGrading": "Minor",
                        "documentReference": "Section",
                        "documentReferenceValue": "",
                        "commentVisibility": "Public",
                        "commentStatus": "Open"
                    }
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Table of Contents Check is completed for file {filename} in {tot_time} seconds")
    logging.info(f"Bookmarks Check is completed for file {filename} in {tot_time} seconds")  
 
    pg_check_result['toc_bad_pages'] = toc_bad_pages
    pg_check_result['toc_all_pages'] = toc_all_pages
    pg_check_result['time'] = tot_time  
    bm_check_result['time'] = tot_time        
    
    return pg_check_result,bm_check_result