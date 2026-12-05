import os
import requests
from azure.storage.blob import BlobServiceClient, ContainerClient, BlobClient
from azure.cosmos import CosmosClient
import logging
 
import urllib.request
import json
import ssl
import re
import pyodbc
import string
import random
import time
from dotenv import load_dotenv
load_dotenv()
 
def generate_access_token():
    '''
    Generates access_token for authorising the post request to the app service.
 
    Returns:
    - Access token to be added as Authorisation header in post request
    '''
 
    client_id=os.environ['CLIENT_ID']
    client_secret=os.environ['CLIENT_SECRET']
    scope="api://"+str(client_id) +"/.default"
 
    url = f"https://login.microsoftonline.com/{os.environ['TENANT_ID']}/oauth2/v2.0/token"
    payload = {
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": scope,
        "grant_type": "client_credentials"
        }
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    response = requests.post(url, data=payload, headers=headers)
    
    return response.json()['access_token']
 
 
def __cosmos_container_client(database_name,container_name):
    """
    cosmos db container client within specified database and container
 
    Arguments:
    database_name - name of database to upload to
    container_name - name of container to upload to
    """
    COSMOS_URI=os.environ.get("COSMOS_URI")
    COSMOS_PRIMARY_KEY=os.environ.get("COSMOS_PRIMARY_KEY")
    cosmos_client=CosmosClient(COSMOS_URI,COSMOS_PRIMARY_KEY)
    database=cosmos_client.get_database_client(database_name)
    container=database.get_container_client(container_name)
    return container
 
def cosmos_upload(database_name,container_name,item):
    container = __cosmos_container_client(database_name,container_name)
    container.create_item(item)
 
def cosmos_query(database_name,container_name,query):
    container = __cosmos_container_client(database_name,container_name)
    results = container.query_items(query=query)
    return results
 
def cosmos_replace_item(database_name,container_name,item):
    container = __cosmos_container_client(database_name,container_name)
    return container.replace_item(item)
 
def blob_container_client(containername):
    """
    Downloads the requested file into memory
 
    Arguments:
    blobname - name of file to download from the input folder
 
    Returns:
    blob_data - in memory representation of the requested file
    """   
 
    # Get Env Variables
    STORAGEACCOUNTURL=os.environ.get('STORAGE_ACCOUNT_URL')
    logging.info(f'storage account url:\t {STORAGEACCOUNTURL}')
    STORAGEACCOUNTKEY=os.environ.get('STORAGE_ACCOUNT_KEY')
 
    blob_service_client_instance = BlobServiceClient(account_url=STORAGEACCOUNTURL, credential=STORAGEACCOUNTKEY)
    container_client=blob_service_client_instance.get_container_client(containername)
 
    return container_client
 
def blob_download_from_container(containername, blobname):
    print("blobname", blobname)
    print("containername", containername)
    container_client=blob_container_client(containername)
    blob_client = container_client.get_blob_client(blobname)
    if blob_client.exists():
        return container_client.download_blob(blobname)
    else:
        return None
 
def blob_upload_to_container(containername, blobname, data, overwrite=False):
    container_client=blob_container_client(containername)
    blob_data=container_client.upload_blob(blobname, data,overwrite=overwrite)
 
    return blob_data
 
def blob_download(blobname):
    return blob_download_from_container(os.environ.get('INPUT_BLOB_CONTAINER'), blobname)
 
def blob_upload(blobname, data):
    return blob_upload_to_container(os.environ.get('INPUT_BLOB_CONTAINER'), blobname, data)
 
def blob_download_as_bytes(blobname):
    return blob_download(blobname).content_as_bytes()
 
 
 
def mlOnlineEndpointReq(endpoint_url:str, request_json: json, bearer_token:str, deployment_name=None, allowSelfSignedHttps=True):
 
    logging.info(f"Online Endpoint Inference Function for chunk of file {request_json['file_name']} start from {request_json['start_page']}:: Initiated")
   
    # this line is needed if you use self-signed certificate in your scoring service.
    if allowSelfSignedHttps and not os.environ.get('PYTHONHTTPSVERIFY', '') and getattr(ssl, '_create_unverified_context', None):
        ssl._create_default_https_context = ssl._create_unverified_context
 
    body = str.encode(json.dumps(request_json))
 
    if not bearer_token:
        raise Exception("A key should be provided to invoke the endpoint")
 
    # The azureml-model-deployment header will force the request to go to a specific deployment.
    # Remove this header to have the request observe the endpoint traffic rules
    headers = {'Content-Type':'application/json', 
               'Authorization':('Bearer '+ bearer_token)}
    if deployment_name:
        headers['azureml-model-deployment'] = deployment_name 
 
 
    req = urllib.request.Request(endpoint_url, body, headers)
    logging.info(f"Tessarct ocr header log ==>> {req.header_items()} for file {request_json['file_name']}")
    retry_count = 0
    backoff_factor = 1
    max_retries = 5
    while retry_count < max_retries:
 
        try:
            # Timeout of 360 seconds set for now
            response = urllib.request.urlopen(req, timeout=360)
            result = str(response.read().decode())
            
            logging.info(f"Tesseract Online Endpoint result for chunk of file {request_json['file_name']} start from {request_json['start_page']}: {result}")
            logging.info(f"Tesseract Online Endpoint  Inference Function for chunk of file {request_json['file_name']} start from {request_json['start_page']}:: Completed")
            return result
        except urllib.error.HTTPError as error:
            logging.info(f"The Tesseract ocr request for chunk of file {request_json['file_name']}  start from {request_json['start_page']}: failed with status code: {error.code}")
            # Print the headers - they include the requert ID and the timestamp, which are useful for debugging the failure
            logging.info(f" Tesseract ocr for chunk of file {request_json['file_name']} start from {request_json['start_page']} error info:: {error.info()}")
            error_str = error.read().decode("utf8", 'ignore')
            logging.info(f"tesseract error for chunk of file {request_json['file_name']} start from {request_json['start_page']}:: {error}")
            # print("http error", error)
            # Retry for specific errors (including 424)
            if error.code in [424, 429, 500, 502, 503, 504, 408]:
                
                retry_count += 1
                wait_time = backoff_factor * (2 ** retry_count)
                if retry_count == 1:
                    wait_time += random.uniform(8,9)
                else:
                    wait_time += random.uniform(2,4)
                # wait_time = max(wait_time, wait_time)
                logging.info(f"Tesseract for chunk of file {request_json['file_name']} start from {request_json['start_page']}:: Retrying... ({retry_count}/{max_retries}) - Waiting {wait_time:.2f} seconds")
                time.sleep(wait_time)
            else:
                raise error_str
        
        except urllib.error.URLError as err:
            # DNS / connection / timeout issues wrapped as URLError        
            retry_count += 1
            logging.info(f"The Tesseract ocr request for chunk of file {request_json['file_name']} start from {request_json['start_page']} failed. An error occurred: {err}")
            if retry_count < max_retries:
                wait_time = backoff_factor * (2 ** retry_count)
                if retry_count == 1:
                    wait_time += random.uniform(8, 9)
                else:
                    wait_time += random.uniform(2, 4)
                logging.info(f"Retrying after URLError... ({retry_count}/{max_retries}) - Waiting {wait_time:.2f} seconds")
                time.sleep(wait_time)
            else:
                logging.info(f"Tesseract OCR maximum retry count for URLError reached for file {request_json['file_name']}")
                raise err
            
        except Exception as err:
            # Handle other exceptions like network errors
            print(f"Tesseract error for file {request_json['file_name']} start from {request_json['start_page']}:: An error occurred: {err}")
            raise err
    return None
 
def format_polygon(polygon, kind):
    """
    Format the coordinates of the bounding boxes into a list  for a particular text in Form Recognizer
    """
    if not polygon:
        return []
    if kind == 1:
        return [{'x':p.x, 'y':p.y} for p in polygon]
    elif kind == 2:
        return [{'x':polygon[p], 'y': polygon[p+1]} for p in range(0, len(polygon), 2)]
    else:
        return []
    
 
def preprocess(string_process):
    # string = string.replace(", ", ",")
    # string = string.replace(" , ", ",")
    #print(string)
    string_process = string_process.replace("'", "")
    punctuations = (string.punctuation).replace('.', '')
    string_process = string_process.translate(str.maketrans(punctuations, ' '*len(punctuations) ))
    string_process = string_process.replace('\n', ' ')
    string_process = re.sub(r'[^a-zA-Z0-9\.\s]', r'', string_process)
    string_process = re.sub(r' +', ' ', string_process).lower()
    return string_process
 
 
def blob_upload_to_folder(metadata, blob_filename, container_name='h-m-ocr-results'):
    
    #blob_name = metadata["nnbDoc_id"] + "/" + metadata["nnbDoc_revisionID"] + "/" + blob_filename + ".json" 
    STORAGECONNSTR =os.environ.get("STORAGE_CONN_STR") 
    container_client = ContainerClient.from_connection_string(conn_str=STORAGECONNSTR,container_name=container_name)
    blob_client = container_client.get_blob_client(blob_filename)
    blob_client.upload_blob(json.dumps(metadata, indent=4), overwrite=True)
    logging.info(f"Blob {blob_filename} uploaded to container {container_name} successfully")
 
def delete_blob(blob_filename, container_name='h-m-ocr-results'):
    STORAGECONNSTR =os.environ.get("STORAGE_CONN_STR") 
    container_client = ContainerClient.from_connection_string(conn_str=STORAGECONNSTR,container_name=container_name)
    blob_client = container_client.get_blob_client(blob_filename)
    try:
        blob_client.delete_blob()
        logging.info(f"{blob_filename} deleted successfully")
    except:
        logging.info(f"{blob_filename} does not exist so no need to delete")
        pass
 
 
def blob_download_file(blobname):
    """
    Downloads the requested file into memory
 
    Arguments:
    blobname - name of file to download from the input folder
 
    Returns:
    blob_data - in memory representation of the requested file
    """   
 
    # Get Env Variables
    STORAGEACCOUNTURL=os.environ.get('STORAGE_ACCOUNT_URL')
    logging.info(f'storage account url:\t {STORAGEACCOUNTURL}')
    STORAGEACCOUNTKEY=os.environ.get('STORAGE_ACCOUNT_KEY')
    CONTAINERNAME=os.environ.get('INPUT_BLOB_CONTAINER')
 
    # Download Blob
    blob_service_client_instance = BlobServiceClient(account_url=STORAGEACCOUNTURL, credential=STORAGEACCOUNTKEY)
    blob_client_instance=blob_service_client_instance.get_blob_client(CONTAINERNAME,blobname)
    blob_data=blob_client_instance.download_blob()
 
    return blob_data
 
def blob_size(blobname):
    containername=os.environ.get('INPUT_BLOB_CONTAINER')
    container_client=blob_container_client(containername)
    blob_client = container_client.get_blob_client(blobname)
    if blob_client.exists():
        return blob_client.get_blob_properties().size
    
def count_underscores(blobName):
    """
    Count the number of underscores within blobName, used to help determine filename and datasetuid.
 
    Arguments:
     - blobName (str): name of blob that triggered function app
 
    Returns:
    - cunderscores (int): count of underscores in blobName
    """
    cunderscores=0
    for c in blobName:
        if c=='_':
            cunderscores+=1
    return cunderscores
 
def pos_underscores(blobName):
    """
    Returns the indexes of any underscores within blobName, used to help determine filename and datasetuid.
 
    Arguments:
     - blobName (str): name of blob that triggered function app
 
    Returns:
    - positions (list): list of index positions of all underscores within blobName
    """
    positions=[]
    for i, c in enumerate(blobName):
        if c=='_':
            positions.append(i)
    
    return positions
 
def duid_search(positions,blobName):
    """
    Returns a list of potential of values used in first sql query to determine the dataset uid correctly.
    
    Arguments:
     - blobName (str): name of blob that triggered function app
     - positions (list): list of index positions of all underscores within blobName
 
    Returns:
    - duids (list): list of values to determine correct dataset uid
    """
    duids=[]
    for i in positions:
        duids.append(blobName[:i])
 
    return duids
 
 
def insert_into_sql(insert_dict:dict, table="h_m_monitor.h_m_monitor_evalidator"):
    # Construct SQL Connection String
    sql_username=os.environ["SQL_USERNAME"]
    sql_password=os.environ["SQL_PASSWORD"]
    sql_conn_str=os.environ["SQL_CONNECTION_STRING"]
    for key,value in insert_dict.items():
        if key =='error':
            value = str(value)
            if value =='None':
                value = value.replace('None', "\'null\'")
                insert_dict[key] = value
 
        else:
            if isinstance(value, int) or isinstance(value, float):
                insert_dict[key] = value
            else:
                value = str(value)
                value = value.replace('None', "\'null\'")
                insert_dict[key] = value
 
    columns = ', '.join(map(str, insert_dict.keys()))
    values = ', '.join(map(repr, insert_dict.values()))
 
 
    # Connect to SQL database
    cnxn = pyodbc.connect(sql_conn_str)
    cursor = cnxn.cursor()
    
    query = f"""INSERT INTO {table} ({columns}) VALUES ({values})"""
    # query = query.replace('None', "\'null\'")
    logging.info(f"INSERT INTO {table} ({columns}) VALUES ({values})")
    cursor.execute(query)
    cnxn.commit()
    cnxn.close()
 
def does_blob_exists(blob_filename, container_name='h-m-ocr-results'):
    STORAGECONNSTR =os.environ.get("STORAGE_CONN_STR")
    blob = BlobClient.from_connection_string(conn_str=STORAGECONNSTR,container_name=container_name, blob_name=blob_filename) 
    exists = blob.exists()
    # print('EXISTS', exists)
    if exists:
        return 1
    return 0
 
 
 
def allowSelfSignedHttps(allowed):
    # bypass the server certificate verification on client side
    if allowed and not os.environ.get('PYTHONHTTPSVERIFY', '') and getattr(ssl, '_create_unverified_context', None):
        ssl._create_default_https_context = ssl._create_unverified_context
 
def phi3_vision_predict(prompt):
    allowSelfSignedHttps(True) # this line is needed if you use self-signed certificate in your scoring service.
 
    # Request data goes here
    # The example below assumes JSON formatting which may be updated
    # depending on the format your endpoint expects.
    # More information can be found here:
    # https://docs.microsoft.com/azure/machine-learning/how-to-deploy-advanced-entry-script
    data = prompt
 
    body = str.encode(json.dumps(data))
 
    url = os.environ['PHI3_VISION_ENDPOINT_URL']
    # Replace this with the primary/secondary key, AMLToken, or Microsoft Entra ID token for the endpoint
    api_key = os.environ['PHI3_VISION_ENDPOINT_KEY']
    if not api_key:
        raise Exception("A key should be provided to invoke the endpoint")
 
    # The azureml-model-deployment header will force the request to go to a specific deployment.
    # Remove this header to have the request observe the endpoint traffic rules
    headers = {'Content-Type':'application/json', 'Authorization':('Bearer '+ api_key), 'azureml-model-deployment': 'blue' }
 
    req = urllib.request.Request(url, body, headers)
 
    try:
        response = urllib.request.urlopen(req)
 
        result = response.read()
        # print(result)
        return result
    except urllib.error.HTTPError as error:
        print("The request failed with status code: " + str(error.code))
 
        # Print the headers - they include the requert ID and the timestamp, which are useful for debugging the failure
        print(error.info())
        print(error.read().decode("utf8", 'ignore'))
        return "error"
 
def update_sql(query, parameters):
    # Construct SQL Connection String
    sql_conn_str=os.environ["SQL_CONNECTION_STRING"]
    cnxn = pyodbc.connect(sql_conn_str)
    cursor = cnxn.cursor()
    cursor.execute(query, parameters)
    cnxn.commit()
    cnxn.close()
    return None
 
def get_drawing_pages(metadata, pdf_file, blob_filename):
    """
    Returns a list of drawing pages on pdf document.
 
    Arguments:
     - metadata (dict): metadata dictionary to get page count and content of page
     - blob_filename (str): name of blob that triggered function app
     - pdf_file (list): list of pages from pdf file
 
    Returns:
    - drawing_pages (list): list of drawing pages on pdf file
    """
    logging.info(f"Drawing page detection started for file {blob_filename}")
    drawing_pages = []
    TOLERANCE = 1.0
    drawing_dims = {
        (3370.00, 2384.00), (2384.00, 3370.00),  # A0
        (2384.00, 1684.00), (1684.00, 2384.00),  # A1
        (1684.00, 1191.00), (1191.00, 1684.00),  # A2
        (1191.00, 842.00),  (842.00, 1191.00),   # A3
    }
    DRAWING_KEYWORDS = ['drawing']
    for page_num in range(1, metadata['page_count']+1):
        page = pdf_file[page_num-1]
        page_rect = page.rect
        width, height = round(page_rect.width, 2), round(page_rect.height, 2)
        for dw, dh in drawing_dims:
            if (abs(width -dw) <= TOLERANCE and abs(height- dh) <= TOLERANCE):
                textpage = page.get_text()
                if any(keyword in textpage.lower() for keyword in DRAWING_KEYWORDS):
                    logging.info(f"drawing page {page_num} is identified on file {blob_filename}")
                    drawing_pages.append(page_num)
                break # stops checking other dimensions
    logging.info(f'Drawing pages on file {blob_filename}: {drawing_pages}')
    return drawing_pages
Sign in to your account
 