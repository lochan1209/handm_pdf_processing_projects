import logging
import os
import json
import pyodbc
import requests
from urllib.parse import urlparse
import azure.functions as func
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient
from azure.storage.blob import BlobServiceClient
from datetime import datetime
from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (FileSearchTool, PromptAgentDefinition)
from io import BytesIO
import uuid
import re
from json import JSONDecoder
import fitz
 
 
# Set the default auth level to ANONYMOUS for service-to-service triggers like Event Grid
app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
 
# (Optional) This endpoint used as indicator for successful deployment tests
@app.route(route="hello")
def hello_app2(req: func.HttpRequest) -> func.HttpResponse:
    # This endpoint used as indicator for successful deployment
    return func.HttpResponse(f"Hello World from app 02 {datetime.now()}!")
  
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
 
    def get_file_hash(self, file_name: str):
        """Gets the most recent hash for a given file name from the tracking table."""
        try:
            with pyodbc.connect(self.connection_string) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT TOP 1 FileHash FROM FileTracking WHERE FileName = ? ORDER BY EventTimestamp DESC",
                    (file_name,)
                )
                row = cursor.fetchone()
                return row[0] if row else None
        except Exception as e:
            logging.error(f"Error getting FileHash for {file_name}: {str(e)}")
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
 
    def upload_blob(self, data: bytes, container_name: str, folder_name: str, file_name: str):
        """Uploads data as a new blob to the specified location."""
        blob_path = f"{folder_name}/{file_name}" if folder_name else file_name
        logging.info(f"Uploading data to {container_name}/{blob_path}")
        try:
            blob_client = self.blob_service_client.get_blob_client(container=container_name, blob=blob_path)
            blob_client.upload_blob(data, overwrite=True)
            logging.info(f"Successfully uploaded blob to {container_name}/{blob_path}")
        except Exception as e:
            logging.error(f"BLOB_UPLOAD_FAILED: Could not upload to {container_name}/{blob_path}. Error: {e}")
            raise
 
# --- Helper Class for Microsoft Foundry ---
class FoundryAgentManager:
    """
    Handles the Microsoft Foundry processing for one PDF.
 
    This replaces the old OpenAI Assistants API implementation while
    keeping the existing EDF orchestration around it the same.
 
    For each PDF the class:
 
    1. Creates a temporary vector store
    2. Uploads and indexes the PDF from memory
    3. Creates a temporary Prompt Agent
    4. Runs the extraction prompt
    5. Returns the JSON response as a string
    6. Cleans up the temporary Foundry resources
    """
 
    def __init__(self):
        project_endpoint = os.getenv("PROJECT_ENDPOINT")
        model_deployment = os.getenv("MODEL_DEPLOYMENT")
 
        if not all([
            project_endpoint,
            model_deployment,
        ]):
            raise ValueError(
                "Missing one or more required Foundry environment "
                "variables (PROJECT_ENDPOINT, MODEL_DEPLOYMENT)"
            )
 
        client_id = os.getenv("MI_CLIENT_ID")
 
        self.credential = DefaultAzureCredential(
            managed_identity_client_id=client_id
        )
 
        self.project_client = AIProjectClient(
            endpoint=project_endpoint,
            credential=self.credential,
        )
 
        self.openai = self.project_client.get_openai_client()
 
        self.model_deployment = model_deployment
 
        logging.info(
            "Successfully initialised Microsoft Foundry client."
        )
 
    def process_file(
        self,
        instructions: str,
        file_content: bytes,
        file_name: str,
        prompt: str,
    ) -> str:
        """
        Process one PDF through Microsoft Foundry.
        """
 
        if not file_content:
            raise ValueError("file_content must not be empty")
 
        if not file_name:
            raise ValueError("file_name must not be empty")
 
        if not instructions:
            raise ValueError("instructions must not be empty")
 
        if not prompt:
            raise ValueError("prompt must not be empty")
 
        vector_store = None
        agent = None
        extraction_conversation = None
        hazard_conversation = None
        uploaded_file_id = None
 
        try:
            
            # Create a temporary vector store for this PDF
            logging.info(
                f"Creating Foundry vector store for '{file_name}'."
            )
 
            vector_store = self.openai.vector_stores.create(
                name=f"pdf-reader-{uuid.uuid4()}"
            )
 
            # Keep the PDF in memory
            pdf_file = BytesIO(file_content)
            pdf_file.name = file_name
 
            """
            # Read PDF
            doc = fitz.open(stream=file_content, filetype="pdf")
 
            pages = [page.get_text("text") for page in doc]
 
            # Create reduced PDF
            reduced_pdf = fitz.open()
 
            # Always include Page 1
            pages_to_include = {0}
 
            # SDS section header detection
            #
            # Matches:
            #   SECTION 1
            #   SECTION 14
            #   SECTION 14:
            #   SECTION 14 - Transport Information
            #   14 Transport Information
            #   14. Transport Information
            #
            # Does NOT match:
            #   1.1
            #   1.2
            #   9.1
            #   14.1
            #
            section_header_pattern = re.compile(
                r"^\s*(?:SECTION\s+(\d{1,2})\b(?:\s*[:\-])?|(\d{1,2})(?!\.\d)\.?\s+[A-Za-z])",
                re.IGNORECASE,
            )
 
            # Detect all section starts
            section_starts = []
 
            for page_num, page_text in enumerate(pages):
 
                sections_found_on_page = set()
 
                for line in page_text.splitlines():
 
                    line = line.strip()
 
                    if not line:
                        continue
 
                    match = section_header_pattern.match(line)
 
                    if not match:
                        continue
 
                    section_num = int(
                        match.group(1) or match.group(2)
                    )
 
                    if section_num < 1 or section_num > 16:
                        continue
 
                    # Avoid duplicate detection of same section
                    # multiple times on same page
                    if section_num in sections_found_on_page:
                        continue
 
                    section_starts.append(
                        (section_num, page_num)
                    )
 
                    sections_found_on_page.add(
                        section_num
                    )
 
            # Preserve document order
            section_starts.sort(
                key=lambda x: x[1]
            )
 
            logging.info(
                f"Detected SDS sections: {section_starts}"
            )
 
            for section_num, page_num in section_starts:
                logging.info(
                    f"Section {section_num} starts on page "
                    f"{page_num + 1}"
                )
 
            # Include required sections
            required_sections = {1, 2, 3, 9, 14}
 
            for idx, (section_num, start_page) in enumerate(
                section_starts
            ):
 
                if section_num not in required_sections:
                    continue
 
                next_page = len(pages)
 
                # Find next section that begins on a later page
                for next_idx in range(
                    idx + 1,
                    len(section_starts),
                ):
 
                    candidate_page = (
                        section_starts[next_idx][1]
                    )
 
                    if candidate_page > start_page:
                        next_page = candidate_page
                        break
 
                # Ensure at least one page is included
                if next_page <= start_page:
                    next_page = min(
                        start_page + 1,
                        len(pages)
                    )
 
                pages_to_include.update(
                    range(start_page, next_page)
                )
 
                logging.info(
                    f"Including Section {section_num}: "
                    f"pages {start_page + 1} "
                    f"to {next_page}"
                )
 
            # Include first 10 pages from every Section 16 occurrence
            for section_num, start_page in section_starts:
 
                if section_num != 16:
                    continue
 
                end_page = min(
                    start_page + 10,
                    len(pages),
                )
 
                pages_to_include.update(
                    range(start_page, end_page)
                )
 
                logging.info(
                    f"Including Section 16 pages "
                    f"{start_page + 1} "
                    f"to {end_page}"
                )
 
            logging.info(
                f"Pages selected for reduced PDF (0-based): "
                f"{sorted(pages_to_include)}"
            )
 
            logging.info(
                f"Pages selected for reduced PDF (1-based): "
                f"{[p + 1 for p in sorted(pages_to_include)]}"
            )
 
            # Add selected pages to reduced PDF
            for page_num in sorted(pages_to_include):
 
                reduced_pdf.insert_pdf(
                    doc,
                    from_page=page_num,
                    to_page=page_num,
                )
 
            logging.info(
                f"Reduced PDF page count: "
                f"{reduced_pdf.page_count}"
            )
 
            # Create reduced PDF in memory
            reduced_pdf_bytes = reduced_pdf.tobytes()
 
            logging.info(
                f"Reduced PDF pages: "
                f"{len(pages_to_include)} out of {len(pages)}"
            )
 
            # Upload reduced PDF
            reduced_file = BytesIO(reduced_pdf_bytes)
 
            reduced_file.name = (
                file_name.rsplit(".", 1)[0]
                + "_selected_sections.pdf"
            )
 
            reduced_file.seek(0)
 
            doc.close()
            reduced_pdf.close()
 
            logging.info(
                f"Uploading and indexing "
                f"'{reduced_file.name}' in Foundry."
            )
 
            indexed_file = (
                self.openai.vector_stores.files.upload_and_poll(
                    vector_store_id=vector_store.id,
                    file=reduced_file,
                )
            )
"""
            indexed_file = (
                self.openai.vector_stores.files.upload_and_poll(
                    vector_store_id=vector_store.id,
                    file=pdf_file,
                )
            )
 
            uploaded_file_id = getattr(
                indexed_file,
                "file_id",
                None,
            )
 
            if indexed_file.status != "completed":
                raise RuntimeError(
                    f"PDF indexing failed: {indexed_file.status}"
                )
 
            # Create a temporary Prompt Agent
            agent = self.project_client.agents.create_version(
                agent_name=f"chemical-extraction-{uuid.uuid4()}",
                definition=PromptAgentDefinition(
                    model=self.model_deployment,
                    instructions=instructions,
                    tools=[
                        FileSearchTool(
                            vector_store_ids=[vector_store.id]
                        )
                    ],
                ),
                description="Chemical PDF extraction",
            )
 
 
 
            extraction_conversation = self.openai.conversations.create()
 
            response = self.openai.responses.create(
                conversation=extraction_conversation.id,
                input=prompt,
                extra_body={
                    "agent_reference": {
                        "name": agent.name,
                        "type": "agent_reference",
                    }
                },
                timeout=120.0,
            )
 
            if response.status != "completed":
                raise RuntimeError(
                    f"Foundry response failed: {response.status}"
                )
 
            # Validate that Foundry returned JSON before handing the response back into the existing EDF orchestration.
 
            logging.info(f"extraction_response Input tokens: {response.usage.input_tokens}")
            logging.info(f"extraction_response output tokens: {response.usage.output_tokens}")
            logging.info(f"extraction_response Total tokens: {response.usage.total_tokens}")
 
            
            response_text = response.output_text.strip()
 
            try:
                parsed_json = json.loads(response_text)
 
                if isinstance(parsed_json, list):
                    logging.warning(
                        "Foundry returned a JSON array with %s items. "
                        "Using the first item only.",
                        len(parsed_json)
                    )
 
                    if not parsed_json:
                        raise RuntimeError(
                            "Foundry returned an empty JSON array."
                        )
 
                    parsed_json = parsed_json[0]
 
            except json.JSONDecodeError:
                try:
                    decoder = JSONDecoder()
 
                    parsed_json, end_idx = decoder.raw_decode(response_text)
 
                    remaining = response_text[end_idx:].strip()
 
                    if remaining:
                        logging.warning(
                            "Foundry returned multiple JSON objects. "
                            "Using the first JSON object and discarding the rest."
                        )
 
                except Exception as exc:
                    raise RuntimeError(
                        "Foundry returned invalid JSON: "
                        f"{response_text}"
                    ) from exc
 
            logging.info(
                f"Successfully processed '{file_name}' with Foundry."
            )
 
            return json.dumps(parsed_json)
        except Exception as e:
            logging.error(
                f"Error processing '{file_name}' with Foundry: {e}",
                exc_info=True,
            )
            raise
 
        finally:
            logging.info(
                f"Starting Foundry cleanup for '{file_name}'."
            )
 
            if extraction_conversation is not None:
                try:
                    self.openai.conversations.delete(
                        extraction_conversation.id
                    )
                    logging.info(
                        "Deleted Foundry conversation."
                    )
                except Exception as e:
                    logging.warning(
                        f"Failed to delete conversation: {e}"
                    )
 
            if agent is not None:
                try:
                    self.project_client.agents.delete_version(
                        agent_name=agent.name,
                        agent_version=agent.version,
                    )
                    logging.info(
                        "Deleted Foundry agent version."
                    )
                except Exception as e:
                    logging.warning(
                        f"Failed to delete agent version: {e}"
                    )
 
            if vector_store is not None:
                try:
                    self.openai.vector_stores.delete(
                        vector_store.id
                    )
                    logging.info(
                        "Deleted Foundry vector store."
                    )
                except Exception as e:
                    logging.warning(
                        f"Failed to delete vector store: {e}"
                    )
 
            if uploaded_file_id:
                try:
                    self.openai.files.delete(
                        uploaded_file_id
                    )
                    logging.info(
                        "Deleted uploaded Foundry file."
                    )
                except Exception as e:
                    logging.warning(
                        f"Failed to delete uploaded file: {e}"
                    )
            
            logging.info(
                f"Foundry cleanup completed for '{file_name}'."
            )
 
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
 
    """Orchestrates the processing of a file through the Microsoft Foundry flow."""
    logging.info(f"Starting orchestration for {file_name}...")
 
    # Initialize managers - can be overridden via kwargs
    db_manager = kwargs.get('db_manager') or DatabaseManager()
    blob_manager = kwargs.get('blob_manager') or BlobManager()
    api_manager = kwargs.get('api_manager') or ApiManager()
    foundry_manager = kwargs.get('foundry_manager') or FoundryAgentManager()
    # Initialize variables to ensure they are available in the final exception block
    file_hash, etag = None, None
    try:
        # --- Step 1: Get File Hash (better way to track file) ---
        try:
            file_hash = db_manager.get_file_hash(file_name)
            logging.info(f"Step 1: Successfully retrieved file hash: {file_hash}")
        except Exception as e:
            logging.error(f"Step 1 failed: Error getting file hash. {e}")
            raise
 
        # --- Step 2: Download File Blob and etag to Process ---
        try:
            file_content_bytes, _, etag = blob_manager.download_blob(container_name, folder_name, file_name)
            logging.info(f"Step 2: Successfully download file {file_name}: size {len(file_content_bytes)} bytes")
        except Exception as e:
            logging.error(f"Step 2 failed: Error downloading blob. {e}")
            raise
 
        # --- Step 3: Log 'Processing' Status in DB ---
        try:
            db_manager.insert_event(file_hash, container_name, folder_name, file_name, etag, "Processing")
            logging.info("Step 3: Successfully logged 'Processing' status to database.")
        except Exception as e:
            logging.error(f"Step 3 failed: Error logging 'Processing' status. {e}")
            raise
 
        # --- Step 4: Download AI Instructions and Prompts ---
        try:
            instruction_extract_data_bytes, _, _ = blob_manager.download_blob(container_name, "prompts", "extract_data_instruction.txt")
            instruction_text = instruction_extract_data_bytes.decode('utf-8')
            prompt_extract_data_bytes, _, _ = blob_manager.download_blob(container_name, "prompts", "extract_data_prompt.txt")
            prompt_text = prompt_extract_data_bytes.decode('utf-8')
            logging.info("Step 4: Successfully downloaded AI extract instructions and prompts.")
        except Exception as e:
            logging.error(f"Step 4 failed: Error downloading extract instruction. {e}")
            raise
 
        # --- Step 5: Process PDF with Foundry ---
        try:
            # Main agent calling step
            foundry_response_str = foundry_manager.process_file(
                instructions=instruction_text,
                file_content=file_content_bytes,
                file_name=file_name,
                prompt=prompt_text
            )
            logging.info(f"Step 5: Successfully received response from Foundry. Output: {foundry_response_str}")
        except Exception as e:
            logging.error(f"Step 5 failed: Error during Foundry processing. {e}")
            raise
 
        # --- Step 6: Validate and Construct Final JSON ---
        try:
            # Extract JSON from response using regex to handle wrapped/formatted responses
            json_match = re.search(r'\{.*\}', foundry_response_str, re.DOTALL)
            if json_match:
                json_string = json_match.group(0)
            else:
                # Fallback to original response if no JSON pattern found
                json_string = foundry_response_str
                logging.warning("No JSON pattern found, using original response")
 
            extracted_data = json.loads(json_string)
 
            # Ensure the output always contains the real source filename
            extracted_data["Filename"] = file_name
 
            logging.info(
                f"Step 6: Successfully created JSON response from Foundry. "
                f"Output: {extracted_data}"
            )
 
            # Check whether Foundry returned an application-level validation error
            extracted_error_msg = extracted_data.pop("error", None)
 
        except json.JSONDecodeError as e:
            logging.error(
                f"Step 6 failed: Foundry did not return valid JSON. "
                f"Response: {foundry_response_str}. Error: {e}"
            )
            raise
 
        # --- Step 7: Upload JSON to Output Container ---
        try:
            output_container = container_name
            output_folder = "processed"
            output_file = f"{os.path.splitext(file_name)[0]}.json"
            blob_manager.upload_blob(json.dumps(extracted_data, indent=2).encode('utf-8'), output_container, output_folder, output_file)
            logging.info("Step 7: Successfully uploaded final JSON.")
        except Exception as e:
            logging.error(f"Step 7 failed: Error uploading final JSON. {e}")
            raise
 
        # --- Step 8: Call External API to send JSON output ---
        try:
            payload_bytes = json.dumps(extracted_data, indent=2).encode('utf-8')
 
            if extracted_error_msg:
                # Handle validation error (e.g., not a valid SDS file)
                logging.warning(f"Foundry returned validation error: {extracted_error_msg}")
                # Send notification immediately with the error
                api_manager.send_notification(
                    payload=payload_bytes,
                    current_filename=file_name,
                    system_message=f"Code 602: {extracted_error_msg}"
                )
            else:
                # Send notification for success processing
                api_manager.send_notification(
                    payload=payload_bytes,
                    current_filename=file_name,
                    system_message="Code 200: Processing completed successfully"
                )
            logging.info("Step 8: Successfully sent notification to external API.")
        except Exception as e:
            logging.error(f"Step 8 failed: Error calling external API. {e}")
            raise
 
        # --- Step 9: Log 'Processed' Status ---
        try:
            if extracted_error_msg:
                # Log as invalid SDS file with the error message as comment
                db_manager.insert_event(file_hash, container_name, "processed", file_name, etag, "Invalid", extracted_error_msg)
                logging.info(f"Step 9: Successfully logged 'Invalid' status to database with error: {extracted_error_msg}")
            else:
                # Log as Processed for successful extraction
                db_manager.insert_event(file_hash, container_name, "processed", file_name, etag, "Processed")
                logging.info("Step 9: Successfully logged 'Processed' status to database.")
        except Exception as e:
            # This is not a critical failure of the orchestration itself, so we log but don't re-raise
            logging.error(f"Step 9 failed: Error logging final 'Processed' status. {e}")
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
                system_message=f"Code 500: System 2 error processing '{file_name}' at {timestamp} - Contact support for error {error_message}"
            )
        except Exception as notify_e:
            logging.critical(f"CRITICAL: Failed to log or notify for original error. Original error: {error_message}. Notification/DB error: {notify_e}")
        # Re-raise the original exception to ensure the function execution is marked as failed
        raise e
 
# --- Function Triggers ---
@app.function_name(name="ReceiveInStageEventGridTrigger")
@app.event_grid_trigger(arg_name="event")
def receive_in_stage_event(event: func.EventGridEvent):
    """Triggered by a blob in the stage container. Parses the event and calls the orchestration logic."""
    logging.info("Event Grid trigger processing an event for a staged document.")
 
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
    foundry_manager = FoundryAgentManager()
    # The orchestrator function has its own robust try/except block for logging failures to the DB.
    run_orchestration(container_name, folder_name, file_name, 
                     db_manager=db_manager, 
                     blob_manager=blob_manager, 
                     api_manager=api_manager,
                     foundry_manager=foundry_manager)
 
@app.route(route="ReceiveInStageManualTrigger")
def ReceiveInStageManualTrigger(req: func.HttpRequest) -> func.HttpResponse:
    """An HTTP-triggered function for testing a single file manually."""
    logging.info("Event Grid manual processing an event for a staged document.")
 
    # --- Level 1: Parse the incoming event ---
    container_name = req.params.get('container')
    folder_name = req.params.get('folder')
    file_name = req.params.get('file')
 
    if not all([container_name, folder_name, file_name]):
        return func.HttpResponse(
             "Please pass 'container', 'folder', and 'file' names in the query string.",
             status_code=400
        )
    
    # --- Level 2: Execute the business logic via the orchestrator ---
    logging.info(f"Received triggered event for: {container_name}/{folder_name}/{file_name}")
    db_manager = DatabaseManager()
    blob_manager = BlobManager()
    api_manager = ApiManager()
    foundry_manager = FoundryAgentManager()
    # The orchestrator function has its own robust try/except block for logging failures to the DB.
    run_orchestration(container_name, folder_name, file_name, 
                    db_manager=db_manager, 
                    blob_manager=blob_manager, 
                    api_manager=api_manager,
                    foundry_manager=foundry_manager)
        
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
        # added line
        # added line