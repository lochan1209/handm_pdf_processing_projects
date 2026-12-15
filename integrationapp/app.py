import os
import http.client
import ssl
from flask import Flask, request
import pyodbc
import requests
import json
import app_logging
import utils
import base64
from cryptography.hazmat.primitives.serialization import pkcs12
import logging
 
# Initialise the Flask application
logger = app_logging.getLogger(__name__)
logger.setLevel(logging.INFO)
app = Flask(__name__)
 
# Load SSL certificate from app service
certificate_path = f"/var/ssl/private/{os.environ['SSL_CERTIFICATE_THUMBPRINT']}.p12"
with open(certificate_path, "rb") as f:
    private_key, certificate, additional_certificates = pkcs12.load_key_and_certificates(f.read(), b"")
 
app.logger.info("Mulesoft certificate loaded successfully to app service")
 
# Authorization headers to be included in requests to Mulesoft
auth_headers = {
    "client_id": os.environ['INTEGRATION_APP_REGISTRATION_CLIENT_KEY'],
    "client_secret": os.environ['INTEGRATION_APP_REGISTRATION_CLIENT_SECRET'],
    "Content-Type": 'application/json'
}
 
@app.route("/", methods=["GET"])
def test_app():
    """
    Displays the words "Hello World". Used for testing.
 
    Arguments:
        None
 
    Return:
        response {str}: Displays "Hello World" when accessed.
        status_code {int}: 200 if no errors, else 500
    """
    try:
        app.logger.info('Somebody called hello world')
        return "Hello World!", 200
    except Exception as e:
        return "Error: " + e, 500
 
@app.route("/test/<message>", methods=["GET"])
def test_message(message):
    """
    Displays the words "Hello World: <message>" for a given message on access
    to route /test/<message>. Used for testing.
 
    Arguments:
        message {str}: a string, the message to be appended to "Hello World: "
 
    Return:
        response {str}: "Hello World: <message>" when accessed. For testing
        purposes.
        status_code {int}: 200 if no errors, else 500
    """
    try:
        return "Hello World: " + message, 200
    except Exception as e:
        return "Error: " + e, 500
 
@app.route("/test_sql", methods=["GET"])
def test_sql():
    """
    Tests the connection to a SQL Server database.
 
    This route sends a GET request to the /test_sql route, which attempts to
    establish a connection to the database using the pyodbc library and the
    connection string stored in the SQL_CONNECTION_STRING environment variable.
 
    If the connection is successful, the function returns the string "Success"
    and a 200 status code. If the connection fails, the function returns an
    error message and a 400 status code.
 
    Args:
        None
 
    Returns:
        response {str}: "Success" if the connection was successful, an error
        message if it was not.
        status_code {int}: 200 if the connection was successful, 500 if it was
        not.
    """
    try:
        app.logger.info('Testing the SQL connection')
        pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
        return "Success", 200
    except Exception as e:
        return "Error: " + str(e), 500
 
@app.route("/interface2", methods=["POST"])
def interface_two():
    """
    Handles a POST request to the /interface2 route.
 
    This function receives a POST request containing a JSON payload. It then establishes
    a connection to a SQL Server database using the pyodbc library and the connection string stored 
    in the SQL_CONNECTION_STRING environment variable. It then loads a SQL insert query from the 
    interface2.sql file and uses it to insert the data from the payload into the database.
    
    If the insertion is successful, the function returns an "OK" message and a 200 status code.
 
    Args:
        None
 
    Returns:
        response {str}: Success Message if the insertion was successful, an error message
        otherwise.
        status_code {int}: 200 if the insertion was successful, 500 otherwise.
    """
    try:
 
        data = request.json
        logging.info(data)
        # logging.info(f"Interface 2: {data['nnbDoc_id']},{data['nnbDoc_revisionID']},{data['nnbDoc_title']},{data['nnbDoc_contractID']},{data['nnbContract_name']},{data['nnbDoc_docType']}, {data['nnbDoc_docSubType']},{data['nnbDataset_DocFileExtension']},{data['nnbDoc_modifiedDate']},{data['nnbDoc_govclassification']},{data['nnbDoc_plantId']},{data['nnbDoc_discipline']},{data['nnbDoc_LDRCLineItem']},{data['nnbDoc_LTQR']}, {data['nnbDoc_ECS']},{data['nnbDoc_FOAK']}, {data['nnbDoc_status']},{data['nnbDoc_contractRevision']},{ data['nnbDoc_desc']}, { data['nnbDoc_contractorNumber']}, { data['nnbDoc_desc']}")
 
        # Truncating nnbDoc_ECS field to 1000 characters to avoid sql errors
        data['nnbDoc_ECS'] = (str(data['nnbDoc_ECS']))[0:1000]
 
        if 'nnbDoc_contractRevision' not in data:
            data['nnbDoc_contractRevision'] = "null"
        if 'nnbDoc_desc' not in data:
            data['nnbDoc_desc'] = "null"
        if 'nnbDoc_contractorNumber' not in data:
            data['nnbDoc_contractorNumber'] = "null"
        if 'nnbDoc_geographicLocation' not in data:
            data['nnbDoc_geographicLocation'] = "null"
 
        if data['nnbDoc_plantId'] not in ['HPC', 'Hinkley Point C']:
            hpc_message = json.dumps( {"status": "success","text": "Teamcenter document contains is not Hinkley Point C (HPC) specific so will not be processed by IRP - " + data['nnbDoc_id']})
            logging.info(f"Interface 2: Metadata received from MuleSoft for {data['nnbDoc_id']} but not Hinkley Point C (HPC) specific so will not be processed by IRP - {utils.current_datetime()}")
            
            return hpc_message, 200
 
 
        # Do not process teamcenter documents with multiple (pdf) files
        if ',' in data['nnbDataset_DocFileExtension']:
           
            multiple_message = json.dumps( {"status": "success","text": "Teamcenter document contains multiple pdfs so will not be processed by IRP - " + data['nnbDoc_id']})
            logging.info(f"Interface 2: Metadata received from MuleSoft for {data['nnbDoc_id']} but contains multiple pdf's so will not be processed by IRP - {utils.current_datetime()}")
            
            return multiple_message, 200
        # Connect to SQL Server database
        logging.info('DB save before connection string')
        cnxn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
        logging.info('DB save connection string')
 
        logging.info('DB save before sql file read')
        # Load SQL query template from interface2.sql
        with open("sql/interface2.sql", "r") as f:
            insert_query = f.read()
        logging.info('DB save  sql file read')
 
        logging.info('DB save before curser object')
        # Insert data into table
        cursor = cnxn.cursor()
        logging.info('DB save after curser object')
        ### Uncomment for implementing code for duplicate removal
        # Query for finding duplicates
        try:
            cursor.execute("SELECT nnbDoc_id FROM metadata_schema.document_metadata where nnbDoc_id=? and nnbDoc_revisionID=? and nnbDoc_title=? and nnbDoc_contractID=? and nnbContract_name=? and nnbDoc_docType=? and nnbDoc_docSubType=? and nnbDataset_DocFileExtension=? and nnbDoc_modifiedDate=? and nnbDoc_govclassification=? and nnbDoc_plantId=? and nnbDoc_discipline=? and nnbDoc_LDRCLineItem=? and nnbDoc_LTQR=? and nnbDoc_ECS=? and nnbDoc_FOAK=? and nnbDoc_status=? and nnbDoc_contractRevision=? and nnbDoc_desc=? and nnbDoc_contractorNumber=? and nnbDoc_geographicLocation=? "  ,
                        (data['nnbDoc_id'],
                            data['nnbDoc_revisionID'],
                            data['nnbDoc_title'],
                            data['nnbDoc_contractID'],
                            data['nnbContract_name'],
                            data['nnbDoc_docType'],
                            data['nnbDoc_docSubType'],
                            data['nnbDataset_DocFileExtension'],
                            data['nnbDoc_modifiedDate'],
                            data['nnbDoc_govclassification'],
                            data['nnbDoc_plantId'],
                            data['nnbDoc_discipline'],
                            data['nnbDoc_LDRCLineItem'],
                            data['nnbDoc_LTQR'],
                            data['nnbDoc_ECS'],
                            data['nnbDoc_FOAK'],
                            data['nnbDoc_status'],
                            data['nnbDoc_contractRevision'],
                            data['nnbDoc_desc'],
                            data['nnbDoc_contractorNumber'],
                            data['nnbDoc_geographicLocation'])
            )
        except Exception in e:
            logging.info('Issue with DB save'+str(e))
 
        
        # Fetching duplicates
        duplicates = cursor.fetchall()
        logging.info(duplicates)
        if not duplicates:
            cursor = cnxn.cursor()
            cursor.execute(
                insert_query,
                data['nnbDoc_id'],
                data['nnbDoc_revisionID'],
                data['nnbDoc_title'],
                data['nnbDoc_contractID'],
                data['nnbContract_name'],
                data['nnbDoc_docType'],
                data['nnbDoc_docSubType'],
                data['nnbDataset_DocFileExtension'],
                data['nnbDoc_modifiedDate'],
                data['nnbDoc_govclassification'],
                data['nnbDoc_plantId'],
                data['nnbDoc_discipline'],
                data['nnbDoc_LDRCLineItem'],
                data['nnbDoc_LTQR'],
                data['nnbDoc_ECS'],
                data['nnbDoc_FOAK'],
                data['nnbDoc_status'],
                data['nnbDoc_contractRevision'],
                data['nnbDoc_desc'],
                data['nnbDoc_contractorNumber'],
                data['nnbDoc_geographicLocation']
            )
 
            cnxn.commit()
            cnxn.close()
            
            success_message = json.dumps( {"status": "sucess","text": "Received document successfully - " + data['nnbDoc_id']})
            
            app.logger.info(f"Interface 2: Metadata received from MuleSoft for {data['nnbDoc_id']} and updated into the SQL Server DB - {utils.current_datetime()}")
 
            return success_message, 200
            
        else:
            
            duplicate_message = json.dumps( {"status": "sucess","text": "Document already exists - " + data['nnbDoc_id']})
            
            app.logger.info(f"Interface 2: Metadata received from MuleSoft for {data['nnbDoc_id']} but already exists so not updated into the SQL Server DB- {utils.current_datetime()}")
 
            return duplicate_message, 200
        
        
    except Exception as e:
        return "Error: " + str(e), 500
 
@app.route("/interface3_check", methods=["POST"])
def interface3_check():
    """
    Handles a POST request to the /interface3_check route.
    
    This function is triggered by the logic app when a new row is added to the document_metadata table in the SQL Server DB.
    It receives a POST request containing a JSON payload. 
    
    The function then checks if the data should be sent to Interface 3. If the data passes the check, 
    it would send a post request to MuleSoft requesting the datasetUID. 
 
    If the request is successfully sent, the function returns an "Success" message and a 200 status code.
 
    Args:
        None
 
    Returns:
        response {str}: "Success" if the insertion was successful, an error message
        otherwise.
        status_code {int}: 200 if the insertion was successful, 500 otherwise.
    """
    try:
        data = request.json
 
        # Check if data should be sent to I3
        send_to_interface_3 = utils.interface_3_check(data)
 
        # If status is S6 - For Acceptance and document is either pdf or word doc
        if (send_to_interface_3 == 'S6 - True'):
            
            app.logger.info('Interface 3 Check Output: Document has status S6 - For Acceptance and is a pdf/doc')
 
            data_i3 = {'document': {
                k: data.get(k, None) for k in (
                    'nnbDoc_id',
                    'nnbDoc_revisionID',
                    'nnbDataset_DocFileExtension'
                )
                }
            }
            
            data_i3_json = json.dumps(data_i3)
            
            with utils.pfx_to_pem(private_key, certificate, additional_certificates) as cert:
                response = requests.post(
                    url= os.environ['MULESOFT_I3_URL'], 
                    headers=auth_headers, 
                    verify=cert, 
                    data=data_i3_json)
 
            app.logger.info(f"Interface 3 check: Request for dataset UID sent to MuleSoft for {data['nnbDoc_id']} - {utils.current_datetime()}")
        
            return f"Request sent to MuleSoft for {data['nnbDoc_id']}", 200 
 
        # If status is S6Q and LTQR and document is either pdf or word doc
        elif (send_to_interface_3 == 'S6Q'):
            
            app.logger.info('Interface 3 Check Output: Document has status S6Q - Reviewed: Quality Checked, is LTQR and is a pdf/doc - {utils.current_datetime()}')
            # Connect to SQL Server database
            cnxn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
            # Insert data into table
            cursor = cnxn.cursor()
            
            cursor.execute("SELECT nnbDoc_datasetUID FROM uid_matching_schema.uid_matching where nnbDoc_id=? and nnbDoc_revisionID=?",
                       (data['nnbDoc_id'],
                        data['nnbDoc_revisionID']))
 
            datasetUID = cursor.fetchone()
            
            cnxn.commit()
            cnxn.close()
            
            ### Dont currently have a http trigger func app so commented code out
            # # If document ID already exists in UID Matching Table
            # if datasetUID:
            #     app.logger.info(f"Inteface 3 S6Q Check Output - DatasetUID, {datasetUID[0]} exists in UID matching table so sending post request to function app - {utils.current_datetime()}")
                
            #     datasetUID_json = json.dumps({'nnbDoc_datasetUID':  datasetUID[0]})
                
            #     response = requests.post(
            #     url= os.environ['FUNCTION_APP_HTTP_TRIGGER_URL'],
            #     data=datasetUID_json,
            #     headers={
            #         "x-functions-key": os.environ["FUNCTIONS_API_KEY"],
            #         "Content-Type": 'application/json'}
            #     )
                
            #     return  "Dataset UID sent to the function app", 200
            
            # # If document ID does not exist in UID Matching Table
            # else: 
            #     app.logger.info('Interface 3 S6Q Check Output - DatasetUID does not exist in UID matching table')
            #     return "Dataset UID does not already exist", 500
        
        # If neither PDF nor (S6 or S6Q & LTQR)
        else:
            app.logger.info(f"Dataset UID does not need to be requested for {data['nnbDoc_id']}")
            return f"Dataset UID does not need to be requested for {data['nnbDoc_id']}", 200   
 
    except Exception as e:
        app.logger.info(f"Interface 3 Check: An error has occurred - {str(e)}")
        return "Error: " + str(e), 500
    
    
@app.route("/interface3", methods=["POST"])
def interface_three():
    """
    Handles a POST request to the /interface3 route.
    
    This function receives a POST request containing a JSON Payload with a datasetUID. It then connects to a SQL Server database,
    loads an sql query template from a file "interface3.sql" and executes it with the input data. This inserts the datasetuid,
    documentid and revisionid into the uid matching table into the sql database. 
 
    Finally, it returns "Success" with a status code of 200 upon success. In case
    of any exception, it returns an error message, with a status code of 500.
 
    Args:
        None
 
    Returns:
        response {str}: "Success" if the insertion was successful, an error message
        otherwise.
        status_code {int}: 200 if the insertion was successful, 500 otherwise.
    """
 
    try:
        data = request.json
        
        # Connect to SQL Server database
        cnxn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
        
        # Load SQL query template from interface2.sql
        with open("sql/interface3.sql", "r") as f:
            insert_query = f.read()
 
 
        # Insert data into table
        cursor = cnxn.cursor()
        for nnb_doc_uid in data['document']['nnbDataset_docUIDdetails']:
            doc_uid = nnb_doc_uid.get('nnb_docUID',None)
            cursor.execute(
                insert_query,
                data['document'].get('nnbDoc_id', None),
                data['document'].get('nnbDoc_revisionID', None),
                doc_uid
            )
            cnxn.commit()
       
        cnxn.close()
        doc_uids=",".join([i.get('nnb_docUID',None) for i in data['document']['nnbDataset_docUIDdetails']])
        
        app.logger.info('Interface 3: Dataset UID received from MuleSoft and updated into the SQL Server DB')
 
        app.logger.info(f"The following Dataset UID's were received from MuleSoft:  {doc_uids} - {utils.current_datetime()}")
 
        return "Interface 3: Dataset UID received from MuleSoft and updated into the SQL Server DB" , 200
 
    except Exception as e:
        app.logger.info(f"Interface 3: An error has occurred, {str(e)}")
        return "Error: " + str(e), 412
 
 
@app.route("/interface6", methods=["POST"])
def interface_six():
    """
    Handles a POST request to the /interface6 route.
 
    This function receives a json payload from the function app. It then posts
    the JSON payload to MuleSoft.
 
    If the event is successfully sent, the function returns a "Success" message and
    a 200 status code.
 
    Args:
        None
 
    Returns:
        response {str}: "Success" if the insertion was successful, an error message
        otherwise.
        status_code {int}: 200 if the insertion was successful, 500 otherwise.
    """
    conn_str = os.environ.get("STORAGE_CONN_STR")
    app.logger.info(f"storage conn str: {conn_str}")
    try:
        data = request.json
        app.logger.info(f'Interface 6: Sending to MuleSoft with results as follows {data}')
        resp = utils.send_to_mulesoft(data)
        
        if resp == 'Json payload':
            data_json = json.dumps(data)
            
            #  Sending post request to MuleSoft
            with utils.pfx_to_pem(private_key, certificate, additional_certificates) as cert:
                response = requests.post(url= os.environ['MULESOFT_I6_URL'], headers=auth_headers, verify=cert, data=data_json)
            app.logger.info(f'Interface 6:: Response from Mulesoft as follows; Status Code: {response.status_code} - Response Headers: {response.headers} - Response Body: {response.text}')
                
            app.logger.info(f'Interface 6: Request sent successfully to MuleSoft with results - {utils.current_datetime()}')
 
            if response.status_code !=200:
                app.logger.info('Interface 6: Status code is not 200 an error has occured between IRP and Mulesoft.')
                return f"An error has occured when sending request to MuleSoft- {response.text}", response.status_code
        
        elif resp == 'QA Checksheet updated':
            app.logger.info('Interface 6: Axknowledgment QA Checksheet was successfully updated from IRP to Teamcenter is the response from Mulesoft')
            return 'Acknowledgment QA Checksheet was successfully updated from IRP to Teamcenter is the response from Mulesoft', 200
 
        else:
            app.logger.info(f'Interface 6: {resp}')
            return f'Interface 6: {resp}', 500
 
 
        return "Success", 200
 
    except Exception as e:
        app.logger.info(f'Interface 6: An error has occurred - {str(e)}')
        return "Error: " + str(e), 500
 
 
@app.route("/interface7", methods=["POST"])
def interface_seven():
    """
    Handles a POST request to the /interface7 route.
 
    This function receives a POST request containing a JSON payload. This payload contains 
    is used by TC to inform IRP that the teamcenter status of the document has progressed to 
    'S6Q :Reviewed - Quality Checked'. First an additional row of metadata for this document
    is added to the metadata sql table but updating the 'nnbDoc_status' column to S6Q. Next 
    it uploads the interface 7 payload to blob storage within the container monitored by the 
    function app in order to trigger the eRSO checks retrieving the container name and blob
    storage connection string in the process.It then retrieves the URI, key, database ID,and 
    container ID for an Azure Cosmos DB instance from the corresponding environment variables. 
    It then uses the create_item_cosmos_db function to create an item in the container using 
    the payload as the item's data.
 
    If the item is successfully created, the function returns a "Success" message
    and a 200 status code.
 
    Key Assumption(s):
        1. When a document fails eRSO it will be resubmitted to eValidator as a new revision.
 
    Args:
        None
 
    Returns:
        response {str}: "Success" if the insertion was successful, an error message
        otherwise.
        status_code {int}: 200 if the insertion was successful, 500 otherwise.
    """
 
    try:
 
        # Pull relevant 
        data = request.json
        app.logger.info(f"Interface 7: payload requested for {data}")
        nnbDoc_status_i7=data['nnbDoc_status'] 
        nnbDoc_id_i7=data['nnbDoc_id']
        nnbDoc_revisionID_i7=data['nnbDoc_revisionID']
        app.logger.info(f"Interface 7: doc_status_i7: {nnbDoc_status_i7}")
        app.logger.info(f"Interface 7: nnbDoc_id_i7: {nnbDoc_id_i7}")
        app.logger.info(f"Interface 7: nnbDoc_revisionID_i7: {nnbDoc_revisionID_i7}")
        if nnbDoc_status_i7 != 'S6 - For Acceptance':
            # Connect to SQL Server database
            cnxn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
            cursor = cnxn.cursor()
 
            # SELECT Statement to pull previous S6True row for this document
            cursor.execute("""
                SELECT * 
                FROM [metadata_schema].[document_metadata] m
                WHERE m.[nnbDoc_id]=?
                AND m.[nnbDoc_revisionID]=?
                AND m.[RowID]=(SELECT MAX(k.RowID) FROM [metadata_schema].[document_metadata] k WHERE k.[nnbDoc_id]=?)
            """,nnbDoc_id_i7, nnbDoc_revisionID_i7, nnbDoc_id_i7)
 
            s6TrueRow=cursor.fetchall()
 
            app.logger.info(f"interface 7 first query done for nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7}")
            # No downstream processing for TC documents where there is no metadata recieved via Interface 2 i.e multiple pdfs
            # Error handling for documents not seen at S6True therefore not downloaded
            # TODO - discuss and see if this can happen and if there is a solution.
            if len(s6TrueRow) == 0:
                app.logger.info(f'Interface 7: Document  nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7} was not seen at S6 True and will not have been downloaded, eRSO checks will not occur')
                return f"Error: Document  nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7} was not seen at S6 True and will not have been downloaded, eRSO checks will not occur" , 500
            
            # Assign values to variables
            (metadatarowID,nnbDoc_id,nnbDoc_revisionID, nnbDoc_title,nnbDoc_contractID, nnbContract_name, nnbDoc_docType,
            nnbDoc_docSubType,nnbDataset_DocFileExtension,nnbDoc_modifiedDate,nnbDoc_govclassification,
            nnbDoc_plantId,nnbDoc_discipline,nnbDoc_LDRCLineItem,nnbDoc_LTQR,nnbDoc_ECS,nnbDoc_FOAK,
            nnbDoc_status,nnbDoc_contractRevision,nnbDoc_desc,nnbDoc_contractorNumber,nnbDoc_geographicLocation,nnbDoc_metadataReceivedDateTime)=s6TrueRow[0]
 
            app.logger.info(f"interface 7  nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7} second alllocation done")
 
            # Insert query to add this row again but with updated S6Q Status loading insert query template from interface2.sql
            with open("sql/interface2.sql", "r") as f:
                insert_query = f.read()
 
            if data['nnbDoc_ltqr'] == 'True':
 
                # Add another entry to the metadata table
                cursor.execute(
                    insert_query,
                    nnbDoc_id,
                    nnbDoc_revisionID,
                    nnbDoc_title,
                    nnbDoc_contractID,
                    nnbContract_name,
                    nnbDoc_docType,
                    nnbDoc_docSubType,
                    nnbDataset_DocFileExtension,
                    nnbDoc_modifiedDate,
                    nnbDoc_govclassification,
                    nnbDoc_plantId,
                    nnbDoc_discipline,
                    nnbDoc_LDRCLineItem,
                    nnbDoc_LTQR,
                    nnbDoc_ECS,
                    nnbDoc_FOAK,
                    nnbDoc_status_i7,
                    nnbDoc_contractRevision,
                    nnbDoc_desc,
                    nnbDoc_contractorNumber,
                    nnbDoc_geographicLocation
                )
                cnxn.commit()
 
                app.logger.info(f"interface 7  nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7} third insertion into metadata table done")
            
            # Pull filename and uid from matching table
            cursor.execute("""
            SELECT [nnbDoc_filename], [nnbDoc_datasetUID]
            FROM [uid_matching_schema].[uid_matching] u
            WHERE u.[nnbDoc_id]=?
            AND u.[nnbDoc_revisionID]=?
            AND u.[RowID]=(SELECT MAX(m.RowID) FROM [uid_matching_schema].[uid_matching] m WHERE m.[nnbDoc_id]=?)
        """,nnbDoc_id_i7, nnbDoc_revisionID_i7, nnbDoc_id_i7)
 
            matching_tbl_record=cursor.fetchall()
            app.logger.info(f"matching_tbl: {matching_tbl_record} for  nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7}")        
            tc_filename, datasetUIDs = matching_tbl_record[0][0], matching_tbl_record[0][1]
            cnxn.close()
            app.logger.info(f"interface 7 get file names done for nnbdocid: {nnbDoc_id_i7} and revision id: {nnbDoc_revisionID_i7} and doc_status_i7: {nnbDoc_status_i7}")
            # Take last appended UID in datasetuid column
            datasetUID=datasetUIDs.split(",")[-1] 
 
            # Upload interface 7 feedback to blob storage as .json only if status is S6Q and ltqr is true for ERSO checks to happen
 
            if nnbDoc_status_i7 == "S6Q - Reviewed: Quality Checked" and nnbDoc_LTQR == 'True' and nnbDoc_docType != "Drawing":
                utils.i7_upload_file_blob(
                    data,
                    str(metadatarowID),
                    tc_filename,
                    datasetUID,
                    os.environ.get("INPUT_BLOB_CONTAINER"),
                    os.environ.get("STORAGE_CONN_STR")
                )
                app.logger.info(f"Interface 7: For doc_id:{nnbDoc_id_i7}, revision:{nnbDoc_revisionID_i7}, doc_status:{nnbDoc_status_i7}, dataset_uid:{datasetUID} upload json file to blob done")
                
            app.logger.info(f'Interface 7: For doc_id:{nnbDoc_id_i7}, revision:{nnbDoc_revisionID_i7}, doc_status:{nnbDoc_status_i7}, dataset_uid:{datasetUID}: Feedback from TC received and uploaded to blob storage - {utils.current_datetime()} ')
 
            # Add interface 7 feedback to cosmos db
            utils.create_item_cosmos_db(
                os.environ["COSMOS_DB_URI"],
                os.environ["COSMOS_DB_KEY"],
                os.environ["COSMOS_DB_ID"],
                os.environ["COSMOS_DB_CONTAINER_ID"],
                data
            )
 
            app.logger.info(f'Interface 7: For doc_id:{nnbDoc_id_i7}, revision:{nnbDoc_revisionID_i7}, doc_status:{nnbDoc_status_i7}, dataset_uid:{datasetUID}: Feedback from TC saved into CosmosDB - {utils.current_datetime()} ')
 
            return "Success", 200
        else:
            # Only update into cosmos db as most probably document got rejected in Teamcenter triggered IRP which caused document to come back in Interface 7 with a status of S6-For Accepatance
            app.logger.info(f'Interface 7: For doc_id:{nnbDoc_id_i7}, revision:{nnbDoc_revisionID_i7}, doc_status:{nnbDoc_status_i7}, dataset_uid:{datasetUID}: Feedback from TC saved into CosmosDB - {utils.current_datetime()} ')
            # Add interface 7 feedback to cosmos db
            utils.create_item_cosmos_db(
                os.environ["COSMOS_DB_URI"],
                os.environ["COSMOS_DB_KEY"],
                os.environ["COSMOS_DB_ID"],
                os.environ["COSMOS_DB_CONTAINER_ID"],
                data
            )
            return "Success", 200
    except Exception as e:
        app.logger.info(f'Interface 7: For doc_id:{nnbDoc_id_i7}, revision:{nnbDoc_revisionID_i7}, doc_status:{nnbDoc_status_i7}, dataset_uid:{datasetUID}: An error has occurred - {str(e)}')
        return "Error: " + str(e), 500
        
        
 
if __name__ == "__main__":
    app.run(debug=True)