import hashlib
import fitz
from PIL import Image
from shared_code.utils import *
import datetime
 
def main(filename: str):
    doc = fitz.open(stream=blob_download(filename).readall(),filetype='pdf')
    newhashes = {}
    for p, page in enumerate(doc.pages()):
        pix = page.get_pixmap()
        image = Image.frombytes("RGB",[pix.width,pix.height],pix.samples) 
        imghash = hashlib.md5(image.tobytes()).hexdigest()
        text = page.get_text()
        texthash = hashlib.md5(text.encode()).hexdigest()
        newhashes[f"page{p}"] = {"pageimg_hash":imghash, "text_hash":texthash}
    
    # items = cosmos_query(database_name="HMLC6",container_name="document_extracts",
    #                      query= f"select * from c where c.file_name='{filename}' and c.extract_type='hashes'"
    #                      )
    # records = list(items)
    # existing_record = None
    # existing_hashes = None
    # if records:
    #     existing_record = records[0]
    #     existing_hashes = records[0]['hashes']
    
    items = blob_download_from_container(containername='document-extracts',blobname=f"hashes-{filename.replace('.pdf','.json')}")
    
    existing_hashes = None
    if items:
        existing_hashes = json.loads(items.readall())
 
    hashsum_result = {'status':"",
                      'changed_pages':[],
                      'unchanged_pages':[]}
 
    if existing_hashes == None:
        # cosmos_upload(database_name='HMLC6',container_name='document_extracts',
        #               item={"file_name":filename,
        #                     'id': datetime.datetime.now().strftime("%Y%m%d%H%M%S"),
        #                     "extract_type":"hashes",
        #                     "hashes":newhashes})
        blob_upload_to_container('document-extracts',f"hashes-{filename.replace('.pdf','.json')}",json.dumps(newhashes),True)
        hashsum_result["status"] = "New document uploaded."
    
    elif existing_hashes == newhashes:
        hashsum_result["status"] = "Document already exists and No changes identified"
        hashsum_result["unchanged_pages"]= [*range(doc.page_count)]
    elif existing_hashes != newhashes:
        cross_page_matches = {}
        no_change_in_text = []
        for p in range(len(existing_hashes)):
            if existing_hashes[f"page{p}"]['pageimg_hash'] == existing_hashes[f"page{p}"]['pageimg_hash']:
                hashsum_result['unchanged_pages'].append(p)
            elif existing_hashes[f"page{p}"]['text_hash'] == existing_hashes[f"page{p}"]['text_hash']:
                no_change_in_text.append(p)
                hashsum_result['changed_pages'].append(p)
            else:
                hashsum_result['changed_pages'].append(p)
                for k, v in existing_hashes.items():
                    if newhashes[f"page{p}"]['pageimg_hash'] == v['pageimg_hash']: 
                        cross_page_matches[f"page{p}"] = k
 
        if no_change_in_text:
            hashsum_result['no_changes_in_text'] = no_change_in_text
        if cross_page_matches:
            hashsum_result["cross_page_matches"] = cross_page_matches
 
        # existing_record['hashes'] = newhashes
        # existing_record['id'] = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        # cosmos_replace_item(database_name='HMLC6',container_name='document_extracts',existing_record)
 
        blob_upload_to_container('document-extracts',f"hashes-{filename.replace('.pdf','.json')}",json.dumps(newhashes),True)
    return hashsum_result