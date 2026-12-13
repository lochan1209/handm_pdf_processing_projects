import logging
import os
import json
import pyodbc
import hashlib
import requests
from urllib.parse import urlparse
import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient
from azure.storage.blob import BlobServiceClient
from azure.core.pipeline.transport import RequestsTransport
from datetime import datetime
 
# Set the default auth level to ANONYMOUS for service-to-service triggers like Event Grid
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
 
# (Optional) This endpoint used as indicator for successful deployment tests
@app.route(route="hello")
def hello_app1(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(f"Hello World from app 01 {datetime.now()}!")
 
# --- Helper Class for Database ---
class DatabaseManager:
    """Handles database connection and queries for FileTracking."""
 
    def __init__(self):
        """Building database connection string."""
        self.connection_string = self.get_connection_string()
 
    def get_connection_string(self):
        """Building database connection string from database variables."""
        try:
            sql_server = os.getenv("SQL_SERVER")
            database = os.getenv("SQL_DATABASE")
            username = os.getenv("SQL_USERNAME")
            key_vault_url = os.getenv("KEY_VAULT_URL")
            kv_sql_password = os.getenv("SQL_PASSWORD_KVNAME")
 
            if not all([sql_server, database, username, key_vault_url]):
                raise ValueError("Missing one or more required environment variables (SQL_SERVER, SQL_DATABASE, SQL_USERNAME, KEY_VAULT_URL)")
 
            # Use managed identity to access keyvault for password
            logging.info("Using managed identity for database client connection")
            client_id = os.getenv("MI_CLIENT_ID")
            credential = DefaultAzureCredential(managed_identity_client_id=client_id)
            secret_client = SecretClient(vault_url=key_vault_url, credential=credential)
            password = secret_client.get_secret(kv_sql_password).value
 
            # Concatenate values to the connection string
            return (
                f"Driver={{ODBC Driver 18 for SQL Server}};"
                f"Server=tcp:{sql_server},1433;"
                f"Database={database};"
                f"Uid={username};"
                f"Pwd={password};"
                f"Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
            )
 
        except Exception as e:
            logging.error(f"Failed to build connection string: {str(e)}")
            raise
 
    def check_hash_exists(self, file_hash: str):
        """Checks if a blob with the given hash has been successfully processed. Returns original filename if found."""
        try:
            with pyodbc.connect(self.connection_string) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT TOP 1 FileName FROM FileTracking WHERE FileHash = ? AND Status = 'Processed' ORDER BY EventTimestamp ASC",
                    (file_hash,)
                )
                row = cursor.fetchone()
                return row[0] if row else None
        except Exception as e:
            logging.error(f"Error checking for FileHash existence: {str(e)}")
            raise
    
    def insert_event(self, file_hash, container_name, folder_name, file_name, etag, status, error_message=None):
        """Inserts a new event into the FileTracking table."""
        try:
            with pyodbc.connect(self.connection_string) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO FileTracking (FileHash, ContainerName, FolderName, FileName, BlobETag, Status, ErrorMessage)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (file_hash, container_name, folder_name, file_name, etag, status, error_message)
                )
                conn.commit()
        except Exception as e:
            logging.error(f"DATABASE_INSERT_FAILED: Could not insert '{status}' event for {file_name}. Error: {str(e)}")
            raise
 
    # (Optional) Give end user an indication of the latest file event
    def get_latest_file_event(self, file_name: str):
        """Gets the most recent event for a given file name."""
        try:
            with pyodbc.connect(self.connection_string) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT TOP 1 FileHash, Status, EventTimestamp, ErrorMessage
                    FROM FileTracking WHERE FileName = ?
                    ORDER BY EventTimestamp DESC
                    """,
                    (file_name,)
                )
                row = cursor.fetchone()
                if row:
                    return {
                        "fileName": file_name,
                        "fileHash": row[0],
                        "latestStatus": row[1],
                        "lastEventTimestamp": row[2].isoformat() if row[2] else None,
                        "errorMessage": row[3]
                    }
                else:
                    return None
        except Exception as e:
            logging.error(f"Error fetching file status for {file_name}: {str(e)}")
            raise
 
    # (Optional) Give an indication the db connection is live
    def health_check(self):
        try:
            with pyodbc.connect(self.connection_string) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                result = cursor.fetchone()
                return result and result[0] == 1
        except Exception as e:
            logging.error(f"Database health check failed: {str(e)}")
            raise
 
# --- Helper Class for Blob Storage ---
class BlobManager:
    """Handles blob operations (copy, delete, etc)."""
 
    def __init__(self):
        """Get storage account name, use managed identity for service client"""
        self.storage_account_name = os.getenv("STORAGE_ACCOUNT_NAME")
        if not self.storage_account_name:
            raise ValueError("STORAGE_ACCOUNT_NAME environment variable not set.")
        
        # Use managed identity for blob service client
        logging.info("Using managed identity for blob service client")
        account_url = f"https://{self.storage_account_name}.blob.core.windows.net"
        client_id = os.getenv("MI_CLIENT_ID")
        credential = DefaultAzureCredential(managed_identity_client_id=client_id)
        self.blob_service_client = BlobServiceClient(
            account_url=account_url, 
            credential=credential
        )
 
    def download_blob(self, container_name: str, folder_name: str, file_name: str) -> tuple[bytes, str, str]:
        """Downloads a blob and returns its content, name, and ETag."""
        blob_path = f"{folder_name}/{file_name}" if folder_name else file_name
        logging.info(f"Downloading blob: {container_name}/{blob_path}")
        try:
            blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=blob_path)
            properties = blob_client.get_blob_properties()
            etag = properties.etag
            file_content_bytes = blob_client.download_blob().readall()
            logging.info(f"Successfully downloaded {file_name} into memory.")
            # Add more return values if required, current design only uses the following
            return file_content_bytes, file_name, etag
        except Exception as e:
            logging.error(f"BLOB_DOWNLOAD_FAILED: Could not download {container_name}/{blob_path}. Error: {e}")
            raise
 
    # Added requirement to check source file validatity
    def is_pdf(self, container_name, folder_name, file_name):
        """Checks if a blob is a valid PDF by reading its first 4 bytes."""
        blob_path = f"{folder_name}/{file_name}" if folder_name else file_name
        try:
            blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=blob_path)
            # Download only the first 4 bytes to check for the '%PDF' signature
            header = blob_client.download_blob(offset=0, length=4).readall()
            return header == b'%PDF'
        except Exception as e:
            logging.error(f"Failed to read blob header for {blob_path}. Error: {e}")
            # Assume it's not a PDF if we can't read it
            return False
        
    def get_blob_hash(self, container_name, folder_name, file_name):
        """Gets the MD5 hash of a blob. Prioritizes reading from metadata. If not present, calculates it, and writes it back to metadata."""
        blob_path = f"{folder_name}/{file_name}" if folder_name else file_name
        try:
            blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=blob_path)
            properties = blob_client.get_blob_properties()
            etag = properties.etag
            
            # Check if MD5 hash is already in metadata
            stored_md5 = properties.metadata.get("md5")
            if stored_md5:
                logging.info(f"Using stored MD5 from metadata for {blob_path}: {stored_md5}")
                return stored_md5, etag
 
            # If not, download, calculate, and write back
            logging.info(f"No MD5 in metadata for {blob_path}, calculating now...")
            downloader = blob_client.download_blob()
            
            hasher = hashlib.md5()
            for chunk in downloader.chunks():
                hasher.update(chunk)
            
            file_hash = hasher.hexdigest()
            logging.info(f"Calculated MD5 hash for {blob_path}: {file_hash}")
 
            # Write the calculated hash back to metadata for future use
            new_metadata = properties.metadata
            new_metadata["md5"] = file_hash
            blob_client.set_blob_metadata(metadata=new_metadata)
            logging.info(f"Stored new MD5 hash back to metadata for {blob_path}")
            
            return file_hash, etag
        except Exception as e:
            logging.error(f"BLOB_HASH_FAILED: Could not get or calculate hash for {container_name}/{blob_path}. Error: {e}")
            raise
 
    def copy_blob(self, source_container, source_folder, source_file, dest_container, dest_folder, dest_file):
        """Starts a server-side asynchronous copy of a blob."""
        source_blob_path = f"{source_folder}/{source_file}" if source_folder else source_file
        dest_blob_path = f"{dest_folder}/{dest_file}" if dest_folder else dest_file
        try:
            source_blob_client = self.blob_service_client.get_blob_client(container=source_container, blob=source_blob_path)
            dest_blob_client = self.blob_service_client.get_blob_client(container=dest_container, blob=dest_blob_path)
            dest_blob_client.start_copy_from_url(source_blob_client.url)
            logging.info(f"Started copy of blob from {source_container}/{source_blob_path} to {dest_container}/{dest_blob_path}")
        except Exception as e:
            logging.error(f"Failed to start blob copy: {str(e)}")
            raise
 
    # (Optional) NOT used in current design, as we are required to keep all source files
    def delete_blob(self, container, folder, file):
        """Deletes a blob from the specified container."""
        blob_path = f"{folder}/{file}" if folder else file
        try:
            blob_client = self.blob_service_client.get_blob_client(container=container, blob=blob_path)
            blob_client.delete_blob()
            logging.info(f"Deleted blob from container {container}: {blob_path}")
        except Exception as e:
            logging.error(f"Failed to delete blob {container}/{blob_path}: {str(e)}")
            raise
 
# --- Helper Class for External API Calls ---
class ApiManager:
    """Handles calls to the external notification API."""
 
    def __init__(self):
        self.api_url = os.getenv("EXTERNAL_API_URL")
        if not self.api_url:
            raise ValueError("EXTERNAL_API_URL environment variable not set.")
 
        # Get API token from Key Vault
        key_vault_url = os.getenv("KEY_VAULT_URL")
        kv_api_token_name = os.getenv("API_TOKEN_KVNAME")
        
        if not all([key_vault_url, kv_api_token_name]):
            raise ValueError("Missing one or more required environment variables "
                             "(KEY_VAULT_URL, API_TOKEN_KVNAME)")
        
        # Use managed identity to access keyvault for API token
        logging.info("Using managed identity for API token retrieval")
        client_id = os.getenv("MI_CLIENT_ID")
        credential = DefaultAzureCredential(managed_identity_client_id=client_id)
        secret_client = SecretClient(vault_url=key_vault_url, credential=credential)
        self.api_token = secret_client.get_secret(kv_api_token_name).value      
 
    def send_notification(self, payload: bytes, current_filename: str, system_message: str):
        """Sends a notification to the external API with a payload and custom headers."""
        headers = {
            'Content-Type': 'application/json',
            'Filename': current_filename,
            'X-System-Message': system_message,
            'edf-x-auth': self.api_token
        }
        logging.info(f"Sending notification for '{current_filename}' to external API. Message: '{system_message}'")
        try:
            # The 'verify=False' parameter disables SSL certificate verification, equivalent to 'curl -k', implemented due to natural of networking setup
            logging.warning("Disabling SSL certificate verification for the external API call.")
            response = requests.post(self.api_url, data=payload, headers=headers, verify=False)
 
            # Check response status and log accordingly without breaking the flow
            if 200 <= response.status_code < 300:
                try:
                    response_msg = response.json()
                    logging.info(f"Successfully sent notification for '{current_filename}'. Response details: {response_msg} and Status: {response.status_code}")
                except json.JSONDecodeError:
                    logging.info(f"Successfully sent notification for '{current_filename}'. Status: {response.status_code}, Response: {response.text}")
            elif 400 <= response.status_code < 600:
                try:
                    response_msg = response.json()
                    logging.warning(f"External API returned status {response.status_code} for '{current_filename}'. Response details: {response_msg}")
                except json.JSONDecodeError:
                    logging.warning(f"External API returned status {response.status_code} for '{current_filename}'. Response: {response.text}")
                       
        except requests.exceptions.RequestException as e:
            logging.error(f"API_CALL_FAILED: Failed to send notification for '{current_filename}'. Error: {e}")
            raise
 
# --- Main Orchestration Workflow Logic ---
def run_orchestration(container_name: str, folder_name: str, file_name: str, **kwargs):
    """Orchestrates the processing of a raw file: deduplication and staging."""
    logging.info(f"Starting orchestration for {file_name}...")
 
    # Initialize managers - can be overridden via kwargs
    db_manager = kwargs.get('db_manager') or DatabaseManager()
    blob_manager = kwargs.get('blob_manager') or BlobManager()
    api_manager = kwargs.get('api_manager') or ApiManager()
    
    # Initialize variables to ensure they are available in the final exception block
    file_hash, etag = None, None
    try:
        # --- Step 1: Duplication Content Handling ---
        file_hash, etag = blob_manager.get_blob_hash(container_name, folder_name, file_name)
        previous_filename = db_manager.check_hash_exists(file_hash)
 
        # Some files has same content but different file name, no need to reprocess again in app 2
        if previous_filename:
            logging.info(f"DUPLICATE: File '{file_name}' has the same content as a previously processed file '{previous_filename}'. Reusing previous output.")
            # --- Step 1.1: Log 'Duplicate' Status in DB ---
            try:
                db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Duplicate")
                logging.info("Step 1.1: Successfully logged 'Duplicate' status to database.")
            except Exception as e:
                logging.error(f"Step 1.1 failed: Error logging 'Duplicate' status. {e}")
                raise
 
            # --- Step 1.2: Locate previously processed JSON output ---
            try:
                output_container = "process-blob"
                output_folder = "processed"
                # Construct the JSON filename from the original PDF's name
                json_filename = f"{os.path.splitext(previous_filename)[0]}.json"
 
                # Download the previous JSON output
                previous_json_bytes, _, _ = blob_manager.download_blob(output_container, output_folder, json_filename)
            except Exception as e:
                logging.error(f"Step 1.2 failed: Error downloading previous file. {e}")
                raise
 
            # --- Step 1.3: Update FileName in previously processed JSON output ---
            try:         
                json_payload = json.loads(previous_json_bytes)
                json_payload['Filename'] = file_name
                updated_payload_bytes = json.dumps(json_payload, indent=2).encode('utf-8')
            except Exception as e:
                logging.error(f"Step 1.3 failed: Error to convert previous file json. {e}")
                raise
 
            # --- Step 1.4: Call External API to send JSON output ---   
            try:
                api_manager.send_notification(
                    payload=updated_payload_bytes,
                    current_filename=file_name,
                    system_message=f"Code 201: Duplicate file processed using result from '{previous_filename}'."
                )
            except Exception as e:
                logging.error(f"Step 1.4 failed: Error sending processed duplicate file. {e}")
                raise
 
            # --- Step 1.5: Log 'Duplicate Processed' Status in DB ---
            try:
                db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Duplicate Processed")
                logging.info("Step 1.5: Successfully logged 'Duplicate Processed' status to database.")
            except Exception as e:
                logging.error(f"Step 1.5 failed: Error logging 'Duplicate Processed' status. {e}") 
                raise
 
            # Keep the duplicate file in the raw container, but stop further processing
            return
 
        # --- Step 2: Process New File ---
        # --- Step 2.1: Log 'Received' Status in DB ---
        try:
            db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Received")
            logging.info("Step 2.1: Successfully logged 'Received' status to database.")
        except Exception as e:
            logging.error(f"Step 2.1 failed: Error logging 'Received' status. {e}")
            raise
 
        # --- Step 2.2: Move blob from Raw to Stage ---      
        try:      
            dest_container = "process-blob"
            dest_folder = "stage"
            blob_manager.copy_blob(container_name, folder_name, file_name, dest_container, dest_folder, file_name)
        except Exception as e:
            logging.error(f"Step 2.2 failed: Error copy blob to stage folder. {e}")
            raise
 
        # --- Step 2.3: Log 'Copied' Status in DB ---
        try:
            db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Copied")
            logging.info("Step 2.3: Successfully logged 'Copied' status to database.")
        except Exception as e:
            logging.error(f"Step 2.3 failed: Error logging 'Copied' status. {e}")
            raise
        
        logging.info(f"Successfully completed orchestration for {file_name}")
        
    except Exception as e:
        # This is the main catch-all for any failure in the steps above
        error_message = f"Orchestration failed for {file_name}. Last error: {str(e)}"
        logging.error(error_message, exc_info=True)
        
        # Use placeholder values if the hash/etag calculation failed before the exception
        final_hash = file_hash if file_hash else "HASH_UNKNOWN"
        final_etag = etag if etag else "ETAG_UNKNOWN"
        
        try:
            # Attempt to log the failure to the database
            db_manager.insert_event(final_hash, container_name, folder_name, file_name, final_etag, "Failed", error_message)
            # Notify end user of the failure
            timestamp = datetime.utcnow().isoformat()
            api_manager.send_notification(
                payload=b'{}',
                current_filename=file_name,
                system_message=f"Code 500: System 1 error processing '{file_name}' at {timestamp} - Contact support for error {error_message}"
            )
        except Exception as notify_e:
            logging.critical(f"CRITICAL: Failed to log or notify for original error. Original error: {error_message}. Notification/DB error: {notify_e}")
        # Re-raise the original exception to ensure the function execution is marked as failed
        raise e
 
# --- Function Triggers ---
@app.function_name(name="ReceiveInRawEventGridTrigger")
@app.event_grid_trigger(arg_name="event")
def receive_in_raw_event(event: func.EventGridEvent):
    """Triggered by a blob in the raw container. Parses the event and calls the orchestration logic."""
    logging.info("Event Grid trigger processing an event for a raw document.")
    # --- Level 1: Parse the incoming event ---
    try:
        full_event = event.get_json()
        logging.info(f"Received Event Grid event: {full_event}")
 
        url = full_event.get("url")
        if not url:
            raise ValueError("URL not found in event data")
 
        path = urlparse(url).path.lstrip('/')
        # Expecting path like: container/folder/file.ext
        container_name, folder_name, file_name = path.split('/', 2)
    except (ValueError, TypeError) as e:
        logging.error(f"EVENT_PARSING_FAILED: Could not parse event data. Aborting. Error: {e}")
        # If we can't parse the event, we can't log to the DB, so we just raise to fail the function.
        raise
 
    # --- Level 2: Execute the business logic via the orchestrator ---
    logging.info(f"Received triggered event for: {container_name}/{folder_name}/{file_name}")
    db_manager = DatabaseManager()
    blob_manager = BlobManager()
    api_manager = ApiManager()
 
    # Filtering logic on valid file type
    if not blob_manager.is_pdf(container_name, folder_name, file_name):
        logging.warning(f"INVALID_FILE_TYPE: File '{file_name}' is not a valid PDF. Deleting and stopping orchestration.")
        try:
            # We still need the hash and etag to log the failure event properly
            file_hash, etag = blob_manager.get_blob_hash(container_name, folder_name, file_name)
            db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Invalid", "Invalid file type: Not a PDF")
            
            # Notify the end user of the invalid file type
            api_manager.send_notification(
                payload=b'{}',
                current_filename=file_name,
                system_message="Code 601: The file is not a PDF."
            )
            
            # Keep source file in current design
            # blob_manager.delete_blob(container_name, folder_name, file_name)
        except Exception as e:
            logging.error(f"Failed during cleanup of invalid file '{file_name}'. Error: {e}")
        return
 
    # The orchestrator function has its own robust try/except block for logging failures to the DB.
    run_orchestration(container_name, folder_name, file_name, 
                     db_manager=db_manager, 
                     blob_manager=blob_manager, 
                     api_manager=api_manager)
 
# (Optional) This endpoint is used for developer to check database service health
@app.route(route="health", auth_level=func.AuthLevel.FUNCTION)
def health_check(req: func.HttpRequest) -> func.HttpResponse:
    """Health check endpoint for service monitoring."""
    logging.info('Executing database health check.')
    db_manager = DatabaseManager()
    try:
        db_manager.health_check()
        return func.HttpResponse(
            json.dumps({"status": "ok", "message": "Database connection successful"}),
            mimetype="application/json"
        )
    except Exception as e:
        logging.error(f"Health check failed: {str(e)}")
        return func.HttpResponse(
            json.dumps({"status": "error", "message": "Failed to connect to database"}),
            status_code=500,
            mimetype="application/json"
        )
 
# (Optional) This endpoint is used for end user to query file status from database
@app.route(route="file/info", methods=["GET"], auth_level=func.AuthLevel.FUNCTION)
def get_file_info(req: func.HttpRequest) -> func.HttpResponse:
    """Get the latest event information for a given file name."""
    db_manager = DatabaseManager()
    try:
        file_name = req.params.get('file_name')
        if not file_name:
            return func.HttpResponse(
                json.dumps({"status": "error", "message": "file_name parameter is required"}),
                status_code=400,
                mimetype="application/json"
            )
        file_info = db_manager.get_latest_file_event(file_name)
        if file_info:
            return func.HttpResponse(json.dumps(file_info), mimetype="application/json")
        else:
            return func.HttpResponse(
                json.dumps({"status": "not found", "message": f"No records found for file name '{file_name}'"}),
                status_code=404,
                mimetype="application/json"
            )
    except Exception as e:
        return func.HttpResponse(
            json.dumps({"status": "error", "message": str(e)}),
            status_code=500,
            mimetype="application/json"
        )
        # added line
        # added line