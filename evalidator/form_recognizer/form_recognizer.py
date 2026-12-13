import logging
from shared_code.utils import format_polygon, blob_download_as_bytes, cosmos_upload, blob_upload_to_folder, blob_size, delete_blob
import datetime
from azure.ai.formrecognizer import DocumentAnalysisClient
from azure.core.credentials import AzureKeyCredential
from azure.core.pipeline.transport import RequestsTransport
from azure.core.pipeline.policies import SansIOHTTPPolicy
from azure.core.exceptions import ServiceResponseError, ServiceRequestError, HttpResponseError
import random
import os
import fitz
import json
#from pathlib import Path
import copy
import time
 
transport = RequestsTransport(connection_verify=True)
 
 
class LogRequestHeadersPolicy(SansIOHTTPPolicy):
    def on_request(self, request):
        logging.info("=== <<<<-->>>> Request Headers <<<<-->>>>===")
        logging.info(f"header request log --<<>>-- {request.http_request.headers.items()}")
        # for k, v in request.http_request.headers.items():
        #     logging.info(f" -->><< {k}: {v}")
        logging.info("========= <<<<-->>>> End Headers <<<<-->>>> ==============")
 
 
DRAWING_CROPPING_AREA_CONSTANT = .50
document_analysis_client = DocumentAnalysisClient(
            endpoint=os.environ['FR_ENDPOINT'], credential=AzureKeyCredential(os.environ['FR_KEY']),
            transport=transport,per_call_policies=[LogRequestHeadersPolicy()]
        )
FR_MAX_SIZE = 500
MAX_COVER_PAGES = 2
 
def FR(result, metadata, extra_pages = [], page_no=-1):
    """
    page_no is essential when we pass pixmaps to FR so explicitly we need to pass page_no 
    Ex: For drawings when we pass a particular page pixmap after cropping through FR
        For file size > FR size limit when we pass individual page pixamps 
    For other cases page_no = -1 as we dont need to pass explicitly page no and we can get
    the actual page no from FR Result
    """
    if len(extra_pages) !=0:
        metadata_extra_pages = copy.deepcopy(metadata)
 
    for page in result.pages:
        logging.info("#########################################################")
        logging.info(page.page_number)
        pages_dict = {}
        pages_dict['angle'] = page.angle
        pages_dict['page_size'] = {'width': page.width, 'height': page.height, 'unit': page.unit}
        pages_dict['lines'] = []
        page_content = ''
        for line_idx, line in enumerate(page.lines):
            if line_idx == 0:
                page_content = line.content
            else:
                page_content = page_content + "\n" + line.content
            temp = {}
            line_no = line_idx + 1
            line_num_key = 'line'+str(line_no)
            temp[line_num_key] = {}
            temp[line_num_key]['line_content'] = line.content
            temp[line_num_key]['bounding_regions'] = format_polygon(line.polygon, kind=1)
            words = line.get_words()
            words_list = []
            for word in words:
                word_dict = {}
                word_dict['word_content'] = word.content
                word_dict['bounding_regions'] = format_polygon(word.polygon, kind=2)
                word_dict['confidence'] = word.confidence
                words_list.append(word_dict)
            temp[line_num_key]['words'] = words_list
            pages_dict['lines'].append(temp)
        pages_dict['page_content'] = page_content
        # When page_no can be determined from FR result
        if page_no == -1:
            if page.page_number in extra_pages:
                pages_dict = {'page_content':pages_dict['page_content']}
                metadata_extra_pages['page'+str(page.page_number)] = pages_dict
            else:
                metadata['page'+str(page.page_number)] = pages_dict
 
        else:
            # For page pixmaps we need to pass page_no explicitly           
            if page_no in extra_pages:
                pages_dict = {'page_content':pages_dict['page_content']}
                metadata_extra_pages['page'+str(page_no)] = pages_dict
                metadata['page'+str(page_no)] = pages_dict
            else:
                metadata['page'+str(page_no)] = pages_dict
                # pages_dict['paragraphs'] = [{'para_content': para.content, 'bounding_regions':format_polygon(para.bounding_regions[0].polygon, kind=1)} for para in result.paragraphs]
 
 
    
    #metadata['paragraphs'] = [{'para_content': para.content, 'bounding_regions':format_polygon(para.bounding_regions[0].polygon, kind=1)} for para in result.paragraphs]
    #metadata['document_insertion_timestamp'] = datetime.datetime.now()
 
    if len(extra_pages) !=0 and page_no ==-1:
        metadata_extra_pages['scanned_extra_pages'] = len(extra_pages)
        
        # with open(f"data/{file_pth}/FR_extra_pages.json", "w") as outfile:
        #     json.dump(metadata_extra_pages, outfile, indent=4)
        #     print("OCR completeted in FR")
        blob_filename = metadata["file_name"].split(".pdf")[0] + '-' + 'FR_extrapages'
        logging.info(f"{metadata['file_name']} uploading extra pages FR output to blob storage")
        blob_filename = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json"
        blob_upload_to_folder(metadata_extra_pages, blob_filename)
 
    return metadata
 
def detect_coverpage(doc, page_no, max_cover_pages=MAX_COVER_PAGES):
    # A5 - 5.8  x 8.3     #  default portrait look
    # A4 - 8.3  x 11.7    #  default portrait look
    # A3 - 11.7 x 16.5    #  default landscape look
    # A2 - 16.5 x 23.4    #  default landscape look
    # A1 - 23.4 x 33.1    #  default landscape look
    # max_cover_pages: We usually check the first 2 pages for cover page
 
    page_rect = doc[page_no].rect
    if page_rect[3]>page_rect[2] and page_rect[3]/96<12 and (page_no+1) <=max_cover_pages:
        return True
    else:
        return False
 
def pdf_file_open(file_bytes):
    pages = fitz.open(stream=file_bytes, filetype='pdf')
    pdf_page_images = []
    for page in pages:
        pix1= page.get_pixmap()
        pdf_page_images.append(pix1.tobytes())
    return pdf_page_images
 
def dynamic_crop(file_bytes, DRAWING_CROP_PAGE_COUNT):
    #pages = fitz.open(stream=blob_download_file(filename).readall(),filetype='pdf')
    pages = fitz.open(stream=file_bytes, filetype='pdf')
    #pgs = max(DRAWING_CROP_PAGE_COUNT, pages_to_be_parsed)
    pages_to_be_parsed = min(len(pages), DRAWING_CROP_PAGE_COUNT)
    dpi_list = [300, 200, 100, 72]
    pdf_page_images = []
    cover_pages = []
    msg = ("Page could not be processed as it contains very large and complex content.")
    for page_no in range(pages_to_be_parsed):
        logging.info(f"--------> {page_no}")
        coverpage = detect_coverpage(pages, page_no)
        if coverpage:
            logging.info(f"{page_no+1} is a cover page")
            dpi_flg = 0
            for dpi in dpi_list:
                pix1= pages[page_no].get_pixmap(dpi=300)
                if pix1.width <=10000 and pix1.height<=10000:
                    print("dpi---",dpi)
                    dpi_flg =1
                    print(pix1.width, pix1.height)
                    print("!!!!!!!!!!!")
                    break
            if dpi_flg ==0:
                pix1= pages[page_no].get_pixmap()
            pdf_page_images.append(pix1.tobytes())
            cover_pages.append(True)
        
        else:
            print(f"{page_no+1} is not a cover page")
            cover_pages.append(False)
            print('ROTATION', pages[page_no].rotation)
            fitz_image_page_width = pages[page_no].mediabox.width
            fitz_image_page_height = pages[page_no].mediabox.height
            print(fitz_image_page_width, fitz_image_page_height)
            
            if pages[page_no].rotation == 0:
                try:
                    pages[page_no].set_cropbox(fitz.Rect(DRAWING_CROPPING_AREA_CONSTANT* fitz_image_page_width, 0, fitz_image_page_width, fitz_image_page_height))
                except ValueError as e:
                    logging.info(f"WARNING: Could not set crop box for page {page_no} of rotation {pages[page_no].rotation}. Using page as is. Error: {e}")
            if pages[page_no].rotation == 90:
                try:
                    pages[page_no].set_cropbox(fitz.Rect(0, 0, fitz_image_page_width, (1 - DRAWING_CROPPING_AREA_CONSTANT)*fitz_image_page_height))
                except:
                    pages[page_no].set_mediabox(fitz.Rect(0,0,fitz_image_page_width,fitz_image_page_height))
                    pages[page_no].set_cropbox(fitz.Rect(0, 0, fitz_image_page_width, (1 - DRAWING_CROPPING_AREA_CONSTANT)*fitz_image_page_height))
            if pages[page_no].rotation == 270:
                try:
                    pages[page_no].set_cropbox(fitz.Rect(0, DRAWING_CROPPING_AREA_CONSTANT * fitz_image_page_height, fitz_image_page_width, fitz_image_page_height))
                except ValueError as e:
                    logging.info(f"WARNING: Could not set crop box for page {page_no} of rotation {pages[page_no].rotation}. Using page as is. Error: {e}")
            
            dpi_list = [300, 200, 100, 72]
 
            dpi_flg = 0
            last_error = None
            for dpi in dpi_list:
                try:
                    pix1= pages[page_no].get_pixmap(dpi=dpi) #300 --replaced this hard coded value
                    last_error = None # Reset value of error to None on successful response
                except Exception as err:
                    logging.info(f"Page {page_no+1} could not be processed with dpi value {dpi} as it contains very large and complex content.")
                    last_error = err # Set the value of error to exception message
                    continue
                if pix1.width <=10000 and pix1.height<=10000:
                    logging.info(f"dpi---{dpi}")
                    dpi_flg =1
                    logging.info(f"Rendered size : {pix1.width} x{pix1.height}")
                    logging.info("!!!!!!!!!!!")                
                    break
            
            if last_error is not None:
                raise Exception(msg) from last_error 
            if dpi_flg ==0:
                try:
                    pix1= pages[page_no].get_pixmap()
                except Exception as e:
                    logging.info(f"Page {page_no+1} could not be processed as it contains very large and complex content")
                    raise Exception(msg) from e
 
            logging.info(f"width: {pix1.width}")
            logging.info(f"height: {pix1.height}")
            pdf_page_images.append(pix1.tobytes())
            logging.info(f"len of drawing pages {len(pdf_page_images)}")
 
    return pdf_page_images, cover_pages
 
def FR_parse_page_as_bytes(pdf_pages, metadata, page_no_list):
 
    count_pages = 0
    count_extra_pages = 0
    retry_count=0
    backoff_factor=1
    max_retries=5
    for page_number in page_no_list:
        if page_number <= len(pdf_pages):
            #index of list starts at 0
            page_pix = pdf_pages[page_number-1]
            while retry_count <= max_retries:
                try:
                    poller = document_analysis_client.begin_analyze_document(
                        "prebuilt-read", page_pix
                    )
                    result = poller.result()
                    break
                except (ServiceResponseError,ServiceRequestError,HttpResponseError) as e:
                    retry_count += 1
                    logging.info(f"Form recognizer attempt {retry_count} failed for metadata file {metadata['file_name']} with error:: {e}")
                    if retry_count<=max_retries:
                        wait_time = backoff_factor*(2**retry_count)
                        if retry_count==1:
                            wait_time+=random.uniform(8,9)
                        else:
                            wait_time+=random.uniform(2,4)
                        logging.info(f"Retrying Form Recognizer ({retry_count}/{max_retries}) for metadata file {metadata['file_name']} - Waiting {wait_time:.2f} seconds...")
                        time.sleep(wait_time)
                    else:
                        logging.info(f"Form recognizer maximum retry count reached for metadata file {metadata['file_name']}")
                        raise e
                except Exception as err:
                    logging.info(f"Form recognizer non-retriable error occured for metadata file {metadata['file_name']} :: error: {err}")
                    raise err
            if page_number <= metadata['pages_to_be_parsed']:
               count_pages = count_pages + 1
               metadata = FR(result, metadata, [], page_number)
            else:
                count_extra_pages = count_extra_pages + 1
                metadata = FR(result, metadata, page_no_list, page_number)
    if count_pages >0:
        metadata['scanned_pages'] = count_pages
    elif count_extra_pages >0:
        metadata['scanned_extra_pages'] = count_extra_pages
    return metadata
 
 
 
 
def main(metadata:dict):
    start_time = time.time()
    filename = metadata['starter_input']
    #file_pth = filename.split(".pdf")[0]
    # Path(file_pth).mkdir(parents=True, exist_ok=True)
    pages_to_be_parsed = metadata["pages_to_be_parsed"]
    extra_pages = metadata['extra_pages']
 
    metadata = metadata['metadata']
    logging.info(f"Starting Form Recognizer extraction for file: {filename}")
    file_format = filename.split('.')[-1]
    metadata['file_name'] = filename
    metadata['id']= datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    metadata['creation_time'] = datetime.datetime.now().strftime("%d/%m/%Y, %H:%M:%S")
    metadata['OCR_TYPE'] = 'FR'
    
    metadata["pages_to_be_parsed"] = pages_to_be_parsed
    if pages_to_be_parsed == 1 and len(extra_pages) ==0:
        pages_to_be_parsed = '1'
    else:
        
        if len(extra_pages) !=0:
            if metadata['nnbDoc_docType'] == "Drawing":
                pages_to_be_parsed = ','.join(map(str, extra_pages))
                print("+++++++++++++++++", pages_to_be_parsed)
 
            else:
                pages_to_be_parsed = '1' + '-' + str(pages_to_be_parsed)
                pages_to_be_parsed = [pages_to_be_parsed]
                pages_to_be_parsed.extend(extra_pages)
                pages_to_be_parsed = ','.join(map(str, pages_to_be_parsed))
                print("+++++++++++++++++", pages_to_be_parsed)
        else:
            pages_to_be_parsed = '1' + '-' + str(pages_to_be_parsed)
    MAX_URI_LENGTH = 5400    
    actual_uri_length = len(pages_to_be_parsed)    
    if actual_uri_length > MAX_URI_LENGTH:
        logging.info(f"File {filename} cannot be processed because "
                        f"number of pages sent to Form Recognizer exceeds the allowed limit "
                        f"(URI limit {MAX_URI_LENGTH}, found {actual_uri_length}).")
        raise Exception(f"File cannot be processed because "
                        f"number of pages sent to Form Recognizer exceeds the allowed limit "
                        f"(URI limit {MAX_URI_LENGTH}, found {actual_uri_length}).")
    if  file_format =='pdf':
    
        file_bytes = blob_download_as_bytes(filename)
        file_size = round(blob_size(filename)/(1024*1024), 2)
        logging.info(f"{metadata['file_name']} filesize============================> {file_size}")
        metadata['file_size_in_MB'] = file_size
        if len(extra_pages) == 0:
            blob_filename = metadata["file_name"].split(".pdf")[0] + '-' + 'FR_extrapages'
            blob_name = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json" 
            delete_blob(blob_name, container_name='h-m-ocr-results')
        if metadata['nnbDoc_docType'] != "Drawing":
            if file_size <FR_MAX_SIZE:
                logging.info("parse Document normally")
                retry_count=0
                backoff_factor=1
                max_retries=5
                while retry_count <= max_retries:
                    try:
                        poller = document_analysis_client.begin_analyze_document(
                                "prebuilt-read", file_bytes, pages=pages_to_be_parsed
 
                            )
                        result = poller.result()
                        break
                    except (ServiceResponseError,ServiceRequestError,HttpResponseError) as e:
                        retry_count += 1
                        logging.info(f"Form recognizer attempt {retry_count} failed for file {metadata['file_name']} with error:: {e}")
                        if retry_count<=max_retries:
                            wait_time = backoff_factor*(2**retry_count)
                            if retry_count==1:
                                wait_time+=random.uniform(8,9)
                            else:
                                wait_time+=random.uniform(2,4)
                            logging.info(f"Retrying Form Recognizer ({retry_count}/{max_retries}) for file {metadata['file_name']} - Waiting {wait_time:.2f} seconds...")
                            time.sleep(wait_time)
                        else:
                            logging.info(f"Form recognizer maximum retry count reached for file {metadata['file_name']}")
                            raise e
                    except Exception as err:
                        logging.info(f"Form recognizer non-retriable error occured for file {metadata['file_name']}:: error: {err}")
                        raise err
                metadata = FR(result, metadata, extra_pages)
                metadata['scanned_pages'] = len(result.pages) - len(extra_pages)
            else:
                
                metadata_extra_pages = copy.deepcopy(metadata)
                
                pdf_pages = pdf_file_open(file_bytes)
                page_no_list = [i+1 for i in range(metadata['pages_to_be_parsed']) if i>=0]
                logging.info(f"{metadata['file_name']} file size is equal to {file_size}mb and greater than FR Max size of {FR_MAX_SIZE} so parsing initial pages of document individually")
                metadata = FR_parse_page_as_bytes(pdf_pages, metadata, page_no_list)
                if len(extra_pages) >0:
                    logging.info(f"{metadata['file_name']} file size is equal to {file_size}mb and greater than FR Max size of {FR_MAX_SIZE} so parsing extra pages of document individually")
                    metadata_extra_pages = FR_parse_page_as_bytes(pdf_pages, metadata_extra_pages, extra_pages)
                    # with open(f"data/{file_pth}/FR_extra_pages.json", "w") as outfile:
                    #     json.dump(metadata_extra_pages, outfile, indent=4)
                    #     print("pages done in FR")
                    
                    blob_filename = metadata["file_name"].split(".pdf")[0] + '-' + 'FR_extrapages'
                    metadata_extra_pages.pop("pages_to_be_parsed", None)
                    logging.info(f"{metadata['file_name']} uploading extra pages FR output to blob storage ==>")
 
                    blob_filename = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json"
                    blob_upload_to_folder(metadata_extra_pages, blob_filename)
                
        #logging.info(f"Completed Form Recognizer extraction for file: {filename}")
 
        elif metadata['nnbDoc_docType'] == "Drawing":
 
            pdf_page_images, cover_pages = dynamic_crop(file_bytes, metadata["pages_to_be_parsed"])
            if len(extra_pages) !=0:
                if file_size <FR_MAX_SIZE:
                    logging.info("parse extra pages for Drawings normally")
                    extra_pages_to_be_parsed = ",".join(map(str, extra_pages))
                    retry_count=0
                    backoff_factor=1
                    max_retries=5
                    while retry_count <= max_retries:
                        try:
                            poller = document_analysis_client.begin_analyze_document(
                                    "prebuilt-read", file_bytes, pages=extra_pages_to_be_parsed
 
                                )
                            result = poller.result()
                            break
                        except (ServiceResponseError,ServiceRequestError,HttpResponseError) as e:
                            retry_count += 1
                            logging.info(f"Form recognizer attempt {retry_count} failed for file {metadata['file_name']} (drawing filesize < fr_maxsize) with error:: {e}")
                            if retry_count<=max_retries:
                                wait_time = backoff_factor*(2**retry_count)
                                if retry_count==1:
                                    wait_time+=random.uniform(8,9)
                                else:
                                    wait_time+=random.uniform(2,4)
                                logging.info(f"Retrying Form Recognizer ({retry_count}/{max_retries}) for file {metadata['file_name']} (drawing filesize < fr_maxsize) - Waiting {wait_time:.2f} seconds...")
                                time.sleep(wait_time)
                            else:
                                logging.info(f"Form recognizer maximum retry count reached for file {metadata['file_name']} (drawing filesize < fr_maxsize)")
                                raise e
                        except Exception as err:
                            logging.info(f"Form recognizer non-retriable error occured for file {metadata['file_name']} (drawing filesize < fr_maxsize):: error: {err}")
                            raise err
                    _ = FR(result, metadata, extra_pages)
                else:
                    logging.info(f"file size is equal to {file_size}mb and greater than FR Max size of {FR_MAX_SIZE} so parsing extra pages of drawing individually")
                    metadata_extra_pages = copy.deepcopy(metadata)
                    pdf_pages = pdf_file_open(file_bytes)
                    metadata_extra_pages = FR_parse_page_as_bytes(pdf_pages, metadata_extra_pages, extra_pages)
                    # with open(f"data/{file_pth}/FR_extra_pages.json", "w") as outfile:
                    #     json.dump(metadata_extra_pages, outfile, indent=4)
                    #     print("pages done in FR")
                    blob_filename = metadata["file_name"].split(".pdf")[0] + '-' + 'FR_extrapages'
                    logging.info(f"{metadata['file_name']} uploading extra pages FR output to blob storage")
                    metadata_extra_pages.pop("pages_to_be_parsed", None)
                    blob_filename = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json"
                    blob_upload_to_folder(metadata_extra_pages, blob_filename)
 
            page_number =0 
            retry_count=0
            backoff_factor=1
            max_retries=5
            for page_pix in pdf_page_images:
                    
                page_number = page_number + 1
                if page_number <= metadata['pages_to_be_parsed']:
                    
                    while retry_count<=max_retries:
                        try:
                            poller = document_analysis_client.begin_analyze_document(
                                "prebuilt-read", page_pix
                            )
                            result = poller.result()
                            break
                        except (ServiceResponseError,ServiceRequestError,HttpResponseError) as e:
                            retry_count += 1
                            logging.info(f"Form recognizer attempt {retry_count} failed for drawing file {metadata['file_name']} with error:: {e}")
                            if retry_count<=max_retries:
                                wait_time = backoff_factor*(2**retry_count)
                                if retry_count==1:
                                    wait_time+=random.uniform(8,9)
                                else:
                                    wait_time+=random.uniform(2,4)
                                logging.info(f"Retrying Form Recognizer ({retry_count}/{max_retries}) for drawing file {metadata['file_name']} (drawing filesize < fr_maxsize) - Waiting {wait_time:.2f} seconds...")
                                time.sleep(wait_time)
                            else:
                                logging.info(f"Form recognizer maximum retry count reached for drawing file {metadata['file_name']} (drawing filesize < fr_maxsize)")
                                raise e
                        except Exception as err:
                            logging.info(f"Form recognizer non-retriable error occured for drawing file {metadata['file_name']} (drawing filesize < fr_maxsize):: error: {err}")
                            raise err
                    metadata = FR(result, metadata, [], page_number)
                    
                    if page_number <=len(cover_pages):
                        is_coverpage = cover_pages[page_number-1]
                        metadata['page'+str(page_number)]['coverpage'] = is_coverpage
            metadata['scanned_pages'] = len(pdf_page_images)
        # with open(f"data/{file_pth}/FR.json", "w") as outfile:
        #     json.dump(metadata, outfile, indent=4)
        #     print("pages done in FR")
        blob_filename = metadata["file_name"].split(".pdf")[0] + '-' + 'FR'
        blob_filename = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json"
        logging.info(f"{metadata['file_name']} uploading normal pages FR output to blob storage")
        blob_upload_to_folder(metadata, blob_filename)        
 
 
    else:
        metadata['error'] = f"Unable to process file {filename} due to incorrect file format {file_format}"
        #logging.info(f"Unable to process file {filename} due to incorrect file format {file_format}")
 
    #cosmos_upload('HMLC6', 'document_extracts', metadata)
    end_time = time.time()
    FR_time = end_time - start_time
    logging.info(f"FR Time taken for {metadata['file_name']} is {FR_time} seconds")
    metadata["FR_time"] = FR_time
    return metadata