import os
import pyodbc
import logging
from shared_code.utils import update_sql
 
def main(inputs: dict) -> str:
    """
    Uploads results of other activity functions that conducted H+M/LC6 checks to cosmosdb and blob.
 
    Arguments:
    resultsDict {dict}: dictionary containing results of all H+M/LC6 checks conducted.
 
    """
 
    logging.info(f"ERSO Function App: Erso sql query for  file {inputs['filename']} started")
 
    sql_conn_str=os.environ["SQL_CONNECTION_STRING"] 
    cnxn = pyodbc.connect(sql_conn_str)
    cursor = cnxn.cursor()
 
    cursor.execute(inputs['sql_query'])
    evalidator_rows = cursor.fetchall()
    if len(evalidator_rows) !=0:
        evalidator_fk = evalidator_rows[0][0]
        if evalidator_rows[0][1] != None: 
            file_pdf_size_in_mb = float(evalidator_rows[0][1])
        else:
            file_pdf_size_in_mb = None
        total_pages = evalidator_rows[0][2]
    else:
        evalidator_fk = -1
        file_pdf_size_in_mb = None
        total_pages = None
    
    logging.info(f"ERSO Function App: Erso sql query for  file {inputs['filename']} completed")
     
    return {'evalidator_fk': evalidator_fk, 'file_pdf_size_in_mb ': file_pdf_size_in_mb, 'total_pages': total_pages}