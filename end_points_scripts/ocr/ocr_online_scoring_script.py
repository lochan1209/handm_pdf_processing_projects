import os
import json
import pytesseract
from pytesseract import *
from io import BytesIO
import base64
from azure.storage.blob import BlobServiceClient, BlobClient, ContainerClient
import re
from PIL import Image
import fitz
import time
 
def init():
    os.environ["TESSDATA_PREFIX"] = os.environ.get("AZUREML_CONDA_ENVIRONMENT_PATH")+"/share/tessdata"
 
class OCR:
    def __init__(self, req_data):
        self.input_container_client = ContainerClient.from_connection_string(conn_str=os.environ.get("STORAGE_CONN_STR"),container_name='input-tcfunc')
        self.output_container_client = ContainerClient.from_connection_string(conn_str=os.environ.get("STORAGE_CONN_STR"),container_name='h-m-ocr-extracts')
        self.start_page = req_data['start_page'] if 'start_page' in req_data else 1
        self.filebytes = self.input_container_client.get_blob_client(req_data['file_name']).download_blob().readall()
        self.pdf = fitz.open(stream=self.filebytes,filetype="pdf")
        self.page_result = {}
        self.timeout = time.time()+ req_data['time_out'] if 'time_out' in req_data else 150
        self.pages_for_fr = req_data['pages_for_fr'] if 'pages_for_fr' in req_data else []
 
    def get_img_areas(self,page):
        images = {f'img{i}_bbox':img['bbox'] for i,img in enumerate(page.get_image_info())}
        areas = [abs(i[0]-i[2])*abs(i[1]-i[3]) for i in images.values()]
        if areas:
            max_img_area = max(areas)
            total_img_area = sum(areas)
            return max_img_area, total_img_area
        else: return 0.0, 0.0
 
    def processPDF(self):
        last_scanned = 0
        total_pages = self.pdf.page_count
        if self.start_page > total_pages:
            last_scanned = total_pages
        for p in range(self.start_page,total_pages+1):
            print(f'page{p}')
            if time.time() < self.timeout:
                page = self.pdf[p-1]
                hashsum = page.get_pixmap().digest.hex()
                maxa, total_img_area = self.get_img_areas(page)
                page_rect = page.rect
                page_area = page_rect[2] * page_rect[3]
                ocr_ratio = int(total_img_area*100/page_area)
                last_scanned = p
                if ocr_ratio >= 90:
                    self.pages_for_fr.append(p)
                    textpage = page.get_textpage(flags=3)
                    self.page_result[f"page{p}"] = {'page_content':textpage.extractTEXT(sort=True),
                                        'isExtractable':False,'extractability_percent': ocr_ratio,'hashsum':hashsum}
                else:
                    textpage = page.get_textpage_ocr(flags=3,full=False,tessdata=fitz.get_tessdata())
                    self.page_result[f"page{p}"] = {'page_content':textpage.extractTEXT(sort=True),
                                        'isExtractable':True,'extractability_percent': ocr_ratio,'hashsum':hashsum}
                
            else:
                print('Timed out')
                self.page_result['last_scanned'] = last_scanned
                self.page_result['page_count'] = self.pdf.page_count
                self.page_result['pages_for_fr'] = self.pages_for_fr
                return self.page_result
            
        self.page_result['last_scanned'] = last_scanned
        self.page_result['page_count'] = self.pdf.page_count
        self.page_result['pages_for_fr'] = self.pages_for_fr
        return self.page_result
        
def run(raw_data):
    req_data = json.loads(raw_data)
    ocr = OCR(req_data)
    result = ocr.processPDF()
    return {'ocr_result': result}
 
 