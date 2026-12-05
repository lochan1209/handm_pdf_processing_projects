#from azure.storage.blob import BlobServiceClient
import numpy as np
import os
import pyodbc
import logging 
from shared_code.utils import count_underscores, pos_underscores, duid_search
 
def main(blobName: str):
    """
    Example activity function used to demonstrate pulling data from Azure SQL.
    This works with a filename of format'datasetuid_formname.pdf'
 
    Arguments:
    blobname {str}: filename for document which triggered the starter function will contain document UID used to reference data within SQL
 
    Returns:
    Dictionary containing LTQR metadata
    """
    logging.info('pullMetadata Function Initiated')
 
    c_und=count_underscores(blobName)
    p_und=pos_underscores(blobName)
 
    sql_username=os.environ["SQL_USERNAME"]
    sql_password=os.environ["SQL_PASSWORD"]
    sql_url=os.environ["SQL_URL"]
    sql_conn_str=os.environ["SQL_CONNECTION_STRING"] 
 
    # Obtain dataset_uid from filename
    if c_und >1:
        duid_values=duid_search(p_und,blobName)
        duid_values_str=','.join(f"'{str(value)}'" for value in duid_values)
        cnxn = pyodbc.connect(sql_conn_str)
        cursor = cnxn.cursor()
 
        logging.info(f"Count of underscores is {c_und} and duid values is {duid_values} for blobname of {blobName}")
        duid_sql_query="SELECT u.nnbDoc_id, u.nnbDoc_revisionID,u.nnbDoc_datasetUID FROM [uid_matching_schema].[uid_matching] u WHERE u.[nnbDoc_datasetUID] in (" + duid_values_str + ") AND u.[RowID]=(SELECT MAX(k.RowID) FROM [uid_matching_schema].[uid_matching] k WHERE k.[nnbDoc_datasetUID] in (" + duid_values_str +"))"
 
        cursor.execute(duid_sql_query)
        rows = cursor.fetchall()
        dataset_uid = rows[0][2]
 
        logging.info(f"The length of rows is {len(rows)} for dataset uid {dataset_uid}")
                
    else:
        # Continue with basic route for a single underscore
        dataset_uid=blobName.split('.')[0].split('_')[0]
        logging.info(f'Datasetuid from metadata function is: {dataset_uid}')
    
    # Connect to SQL database and run query to fetch metadata
    
    cnxn = pyodbc.connect(sql_conn_str)
    cursor = cnxn.cursor()
    
    if '.json' in blobName:
        tc_status="S6Q - Reviewed: Quality Checked"
    else:
        tc_status='S6 - For Acceptance'
        
    cursor.execute("""
    SELECT u.nnbDoc_id, nnbDoc_revisionID
     FROM [uid_matching_schema].[uid_matching] u WHERE u.[nnbDoc_datasetUID]=?
    AND u.[RowID]=(SELECT MAX(k.RowID) FROM [uid_matching_schema].[uid_matching] k WHERE k.[nnbDoc_datasetUID]=?)
    """,dataset_uid, dataset_uid)
    rows = cursor.fetchall()
    nnbDoc_id = rows[0][0]
    nnbDoc_revisionID = rows[0][1]
    cursor.execute("""
        SELECT * 
        FROM [metadata_schema].[document_metadata] m
        WHERE m.[nnbDoc_id]=?
        AND m.[nnbDoc_revisionID]=?
        AND m.[nnbDoc_status] = ?
        AND m.[RowID]=(SELECT MAX(RowID) FROM [metadata_schema].[document_metadata] k WHERE k.[nnbDoc_id]=?
        AND k.[nnbDoc_revisionID]=? AND k.[nnbDoc_status] = ?)
    """, nnbDoc_id, nnbDoc_revisionID, tc_status, nnbDoc_id, nnbDoc_revisionID, tc_status)
 
    
    
    rows = cursor.fetchall()
    logging.info(f'the metadata is as follows: {rows}')
    logging.info(f'Number of rows fetched from document_metadata table:\t{len(rows)}')
    
    if tc_status=="S6 - For Acceptance":
        # Update matching table with filename
        cursor.execute(""" 
            UPDATE [uid_matching_schema].[uid_matching]
            SET [nnbDoc_filename] = ?
            WHERE [nnbDoc_id] = ? AND [nnbDoc_revisionID] =? AND [nnbDoc_datasetUID] =?
        """,blobName, nnbDoc_id , nnbDoc_revisionID, dataset_uid)
 
        cnxn.commit()
        cnxn.close()
 
    # Create a dictionary containing metadata
    if len(rows)>1:
        raise ValueError('Multiple rows fetched with same nnbDoc_revisionID and nnbDoc_id - validate data in sql db.')
    if len(rows) == 0:
        raise ValueError('nnbDoc_datasetUID is not present in uid_matching table')
    else:
        for row in rows:
            metadata_vals = list(row)
 
    metadata_keys=['RowID',"nnbDoc_id","nnbDoc_revisionID","nnbDoc_title", "nnbDoc_contractID","nnbContract_name","nnbDoc_docType","nnbDoc_docSubType",
                   "nnbDataset_DocFileExtension","nnbDoc_modifiedDate","nnbDoc_govclassification","nnbDoc_plantId","nnbDoc_discipline","nnbDoc_LDRCLineItem",
                   "nnbDoc_LTQR","nnbDoc_ECS", "nnbDoc_FOAK","nnbDoc_status","nnbDoc_contractRevision", "nnbDoc_desc", "nnbDoc_contractorNumber", "nnbDoc_geographicLocation"]
 
    metadata_dict=dict(zip(metadata_keys,metadata_vals))
 
    # Add blobname to metadata dict so it may be used by other functions
    metadata_dict['blobName']=blobName
    metadata_dict['nnbDoc_modifiedDate']=metadata_dict['nnbDoc_modifiedDate'].strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f'metadata dictionary as follows:\t{metadata_dict}')
 
    return metadata_dict