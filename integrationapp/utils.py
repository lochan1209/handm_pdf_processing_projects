import uuid
import azure.cosmos.cosmos_client as cosmos_client
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
from contextlib import contextmanager
from tempfile import NamedTemporaryFile
from datetime import datetime
from azure.storage.blob import BlobClient,ContentSettings
import json
 
def current_datetime():
    """
    Generates the current date time in format %d/%m/%Y - %H:%M:%S.
 
    Arguments:
        None
    
    Returns:
        dt: current date time in format %d/%m/%Y - %H:%M:%S
    """
 
    now=datetime.now()
    dt=now.strftime("%d/%m/%Y - %H:%M:%S")
 
    return dt
 
def i7_upload_file_blob(
        json_send,
        rowID,
        filename,
        uid,
        storage_container_name,
        storage_conn_str
):
    """
    Uploads i7 payload as a json to specified blob storage container.
 
    Arguments:
        json - The json to upload to blob
        storage_container_name {str}: The name of the blob storage container to upload the file to.
        storage_conn_str {str}: The connection string for the Azure Blob Storage  account.
        rowID {str}: The ID of from the metadata table corresponding to the S6Q entry of processed document.
        filename {str}: The filename of the teamcenter document.
        uid {str}: The dataset uid associated with the teamcenter document.
    """
    noExt=filename.rsplit('.', 1)[0]
    json_filename=noExt +'_'+rowID+'.json'
    content_setting=ContentSettings(content_type='application/json')
    newBlob=BlobClient.from_connection_string(conn_str=storage_conn_str,container_name=storage_container_name,blob_name=json_filename)
    newBlob.upload_blob(json.dumps(json_send, indent=4),content_settings=content_setting)
    newBlob.set_http_headers(content_settings=content_setting)
 
 
def create_item_cosmos_db(
    cosmos_db_account_uri,
    cosmos_db_key,
    cosmos_db_db_id,
    cosmos_db_container_id,
    item
):
    """
    Creates an item in Azure Cosmos DB.
 
    Arguments:
        cosmos_db_account_uri {str}: The URI of the Azure Cosmos DB account.
        cosmos_db_key {str}: The key for the Azure Cosmos DB account.
        cosmos_db_db_id {str}: The ID of the Azure Cosmos DB database.
        cosmos_db_container_id {str}: The ID of the Azure Cosmos DB container.
        item {dict}: The item to be created in the container.
    """
 
    # Create the Cosmos DB client
    client = cosmos_client.CosmosClient(
        cosmos_db_account_uri, {"masterKey": cosmos_db_key}
    )
 
    # Get the database by ID
    database = client.get_database_client(cosmos_db_db_id)
 
    # Geth the container by ID
    container = database.get_container_client(cosmos_db_container_id)
 
    # Create an item in the container
    item["id"] = str(uuid.uuid4())
    container.create_item(item)
    
 
def interface_3_check(data):
    '''
    Checks whether dataset UID needs to be requested for the document. 
    The dataset UID would be requested for the document if:
    - document is either a word or pdf
    - metadata is for an MEH contract
    - document is at S6 true or S6Q if LTQR
    - document is HPC specific
    
    Arguments:
    data: json payload
    returns: check status
    '''
    allowed_filetypes = ('pdf', 'doc', 'docx')
    allowed_plantId= ('HPC', 'Hinkley Point C')
 
    # Get all filetypes from 'NnbDataset_DocFileExtension'
    contains_filetypes = data['nnbDataset_DocFileExtension'].split(',')
    contains_filetypes = [file_typ.lower() for file_typ in contains_filetypes]
    # Check if any files are of allowed filetype (PDF, Word)
    if not set(contains_filetypes).intersection(set(allowed_filetypes)):
        return False
    
    # Check if files are for HPC / Hinkley Point C
    if data['nnbDoc_plantId'] not in allowed_plantId:
        return False
 
    s6_true = data['nnbDoc_status'] == "S6 - For Acceptance"
    s6_q = data['nnbDoc_status'] == "S6Q - Reviewed: Quality Checked"
 
    # Check if document is an LTQR.
    ltqr = data['nnbDoc_LTQR'] == "True"
 
    # If document is at S6True, or if it is an LTQR at S6Q, we need to get it.
    if s6_true:
        return 'S6 - True'
    elif (s6_q and ltqr):
        return 'S6Q'
    else: 
        return 'Not eligible'
 
 
def send_to_mulesoft(data):
    
    '''
    Checks whether the request is a json payload or a MuleSoft response. 
    
    The Mulesoft response has the following json.
    {"TeamcenterQASheetUpdateConfirmation": string,"code": int,"text": string,"transactionId": string,"status": string}
 
    
    Arguments:
    data: json payload
    
    '''
    if data.get('TeamcenterQASheetUpdateConfirmation'):
        if data.get('code') == 200:
            return "QA Checksheet updated"
        elif data.get('code') != 200:
            return 'Error updating QASheet at Teamcenter:' + data.get('text')
    
    else:
        return 'Json payload'
    
    
@contextmanager
def pfx_to_pem(private_key, certificate, additional_certificates):
    '''
    Writes the certificate and private key to temporary pem file which can then be attached to post requests. 
    
    Arguments: 
    private key: retrieved private key from SSL .pfx file
    certificate: retrieved certificate from SSL .pfx file
    additional_certificates: retrieved additional certificates from SSL .pfx file
    
    '''
 
    with NamedTemporaryFile(suffix='.pem') as t_pem:
        with open(t_pem.name, 'wb') as pem_file:
            pem_file.write(private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
            pem_file.write(certificate.public_bytes(Encoding.PEM))
            for ca in additional_certificates:
                pem_file.write(ca.public_bytes(Encoding.PEM))
                
        yield t_pem.name