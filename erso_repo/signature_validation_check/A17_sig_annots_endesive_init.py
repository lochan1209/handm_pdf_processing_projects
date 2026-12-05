from signature_validation_check.endesive_small.verify import verify
from PyPDF2 import PdfFileReader # Version: PyPDF2-2.10.0
from PyPDF2.generic import NullObject
from shared_code.utils import blob_download_as_bytes
import tempfile
import os
import io
import time
 
 
def flatten_tuple_into_list(sig_validation_list_of_tuple):
    sig_validation_list = []
    for sig_val in sig_validation_list_of_tuple:
        hash, sign, cert = sig_val
 
        #We can ask the client the logic which entails, failure of a certificate
        if hash and sign: #and cert:
            sig_validation_list.append('Pass')
        else: sig_validation_list.append('Fail')
    #print(sig_validation_list)
    return sig_validation_list
 
 
 
def join_validation_tuple_and_discovered_signatures(sig_validation_list_of_tuple, signature_name_page_no_list, ink_annot_info):
 
    sig_validation_list = flatten_tuple_into_list(sig_validation_list_of_tuple)
    
    #sig_validation_list = ['Pass', 'Pass', 'Pass', 'Pass']
    #print(len(sig_validation_list))
    #print(ink_annot_info)
 
    # if endesive.validate() is able to verify each discovered signature
    list_sig_name_page_result = []
    if len(signature_name_page_no_list) == len(sig_validation_list):
        for index in range(len(signature_name_page_no_list)):
            x = signature_name_page_no_list[index]
            #print(x)
            x.append(sig_validation_list[index])
            list_sig_name_page_result.append(x)
        
        # Inject the annotations
        #if len(ink_annot_info) > 0:
        #    for ink in ink_annot_info:
        #        list_sig_name_page_result.append(ink)
        
        return list_sig_name_page_result
 
 
    # When the entire body of meta-data (at document level) is found to be corrupt by the validate function,
    # we have no option by to exit via error handling and call every signature, "fail"
    if len(signature_name_page_no_list) != len(sig_validation_list) and len(sig_validation_list) == 1:
        # If the entire body is corrupt, we will have just one "fail"
        if sig_validation_list[0] == 'Fail':
            for index in range(len(signature_name_page_no_list)):
                x = signature_name_page_no_list[index]
                x.append('Fail')
                list_sig_name_page_result.append(x)
            
            # Inject the annotations
            #if len(ink_annot_info) > 0:
            #    for ink in ink_annot_info:
            #        list_sig_name_page_result.append(ink)
                
            return list_sig_name_page_result
 
        #if the entire body is not currupt, we may have a "Pass"
        elif sig_validation_list[0] == 'Pass':
            x = signature_name_page_no_list[0]
            x.append('Pass')
            list_sig_name_page_result.append(x)
            for index in range(len(signature_name_page_no_list)-1):
                x = signature_name_page_no_list[index+1]
                x.append('Undetermined validation"')
                list_sig_name_page_result.append(x)
 
            # Inject the annotations
            #if len(ink_annot_info) > 0:
            #    for ink in ink_annot_info:
            #        list_sig_name_page_result.append(ink)
 
            return list_sig_name_page_result
 
    
    # When not all detected signatures could be verified
    if len(signature_name_page_no_list) != len(sig_validation_list) and len(sig_validation_list) > 1:
        if len(signature_name_page_no_list) > len(sig_validation_list):
            for index in range(len(sig_validation_list)):
                x = signature_name_page_no_list[index]
                x.append(sig_validation_list[index])
                list_sig_name_page_result.append(x)
            for item in signature_name_page_no_list[len(sig_validation_list):len(signature_name_page_no_list)]:
                x = item
                x.append('Undetermined validation')
                list_sig_name_page_result.append(x)
 
            # Inject the annotations
            #if len(ink_annot_info) > 0:
            #    for ink in ink_annot_info:
            #        list_sig_name_page_result.append(ink)
            
            return list_sig_name_page_result
        
        # Should is when the number of validated signatures are more than discovered signatures
        # This will be a weird situation and should be tested manually
        else:
            for index in range(len(signature_name_page_no_list)):
                x = signature_name_page_no_list[index]
                #print(x)
                x.append("Validated signatures are more than discovered signatures. Check manually")
                list_sig_name_page_result.append(x)
            
            #print(list_sig_name_page_result)
            # Inject the annotations
            #if len(ink_annot_info) > 0:
            #    for ink in ink_annot_info:
            #        list_sig_name_page_result.append(ink)
            
            return list_sig_name_page_result
 
    
# Later during stitching together A17 part - presence of /Ink and signature validation:
#   1. call to this function should include an extra parameter "ink_annot_info" (search the code with this name)
#   2. the format of "list_sig_name_and_result" & "ink_annot_info" and the same
#   3. Therfore, after list_sig_name_and_result variable creation, join the lists mentioned in point 2
#   4. and simply replace "validation_result == "Fail":" with "validation_result == "Fail" or validation_result == "/Ink present":"
def compile_demo_results(sig_validation_list_of_tuple, signature_name_page_no_list, ink_annot_info):
    list_sig_name_and_result = join_validation_tuple_and_discovered_signatures(sig_validation_list_of_tuple, signature_name_page_no_list, ink_annot_info)
    #print(list_sig_name_and_result)
 
    # Initialize dictionaries to store results
    pass_results = {}
    fail_results = {}
    Undetermined_validation_results = {}
    weird_result = {}
    ink_results = []
 
 
    for item in ink_annot_info:
        signature_name, page_number, validation_result = item
        #print(validation_result)
        if validation_result == '/Ink present':
            ink_results.append((page_number, True))
 
    ink_results = list(set(ink_results))
 
    # Group data by page number
    for item in list_sig_name_and_result:
        signature_name, page_number, validation_result = item
 
        if page_number not in pass_results:
            pass_results[page_number] = True
            fail_results[page_number] = True
            Undetermined_validation_results[page_number] = True
            weird_result[page_number] = True
 
        if validation_result == "Pass":
            fail_results[page_number] = False
            Undetermined_validation_results[page_number] = False
            weird_result[page_number] = False
        elif validation_result == "Fail":
            pass_results[page_number] = False
            Undetermined_validation_results[page_number] = False
            weird_result[page_number] = False
        elif validation_result == 'Undetermined validation':
            pass_results[page_number] = False
            fail_results[page_number] = False
            weird_result[page_number] = False
        elif validation_result == 'Validated signatures are more than discovered signatures. Check manually':
            pass_results[page_number] = False
            fail_results[page_number] = False
            Undetermined_validation_results[page_number] = False
 
 
    # Create result lists
    result = []
    for page_number in pass_results:
        if pass_results[page_number]:
            result.append([page_number, "Pass"])
        elif fail_results[page_number]:
            result.append([page_number, "Fail"])
        elif Undetermined_validation_results[page_number]:
            result.append([page_number, "Undetermined Validation"])
        elif weird_result[page_number]:
            result.append([page_number, "Document has suspicious signature footprints"])
    
    #print(ink_results)
    exclusion_pages =[]
    if len(ink_results) > 0:
        for i, item_ink in enumerate(ink_results):
            proof_of_change = 0
            for j, item_sig in enumerate(result):
                #print(item_ink[0], item_sig[0])
                #print(item_ink[0] == item_sig[0])
                exclusion_pages.append(item_sig[0])
                if item_ink[0] == item_sig[0]:
                    result[j] = [item_sig[0], "Ink"]
                    proof_of_change = 1
 
            if proof_of_change == 0: 
                result.append([item_ink[0], "Ink"])
                exclusion_pages.append(item_ink[0])
 
    return result, exclusion_pages
    print(result)
 
 
 
def extract_certified_signatures(pdf_bytes,start_time,doc_timeOut):
    # Open the PDF file
    # with open(pdf_path, 'rb') as file:
    reader = PdfFileReader(io.BytesIO(pdf_bytes), strict=False) # strict=False ignores Broken xref table error
    num_pages = reader.numPages
    signature_info = []
    ink_annot_info = []
 
    # Iterate through each page
    for i in range(num_pages):
        if(time.time() - start_time > doc_timeOut):
            break
        page = reader.getPage(i)
        # Check for annotations in the page
        if '/Annots' in page:
            annotations = page['/Annots']
            # Iterate through each annotation
            for annot in annotations:
                annot_obj = annot.getObject()
                # This handles NullObject errors if file is corrupt [added by Amartya on Jan 6, 2025]
                if annot_obj is not None and not isinstance(annot_obj, NullObject):
                    # Check if the annotation is a signature
                    if annot_obj.get('/Subtype') == '/Widget' and annot_obj.get('/FT') == '/Sig':
                        # Extract the name of the certified signature
                        signature_name = annot_obj.get('/T')
                        # Append the signature name and page number to the list
                        signature_info.append([signature_name, i+1])
                    
                    if annot_obj.get('/Subtype') == '/Ink':
                        ink_annot_info.append(["_", i+1, "/Ink present"])
    #print(signature_info)
    return signature_info, ink_annot_info
 
 
 
#print(asn1crypto.__version__)
 
def a17_part1_main(blobname,start_time,doc_timeOut):
 
    # this is different from the original code and is not tested
    # I can find this to be the only way to handle it because of complicatione between
    # endisive.pdf.verify() and PyPDF2.PdfFileReader [see: extract_certified_signatures]
    file_bytes = blob_download_as_bytes(blobname)
    # with tempfile.NamedTemporaryFile(delete=False) as temp_file:
    #     temp_file.write(byte_stream)    
    #     temp_file_path = temp_file.name
 
    # with open(temp_file_path, 'rb') as f:
    #     data = f.read()
    
    
    # Verify the signature in the PDF file
    result = verify(file_bytes)
    #print(result)
    signature_info, ink_annot_info = extract_certified_signatures(file_bytes,start_time,doc_timeOut)
    # Normalize signature_info, ink_annot_info
    signature_info = signature_info or []
    ink_annot_info = ink_annot_info or []
 
    # os.remove(temp_file_path) # Make sure we remove the temp file in the end
 
    # If the result is None, the signature is valid
    if result is None:
        return []
        #print("The signature is valid.")
    elif result == []:
        return []
        #print("Certified Signature not present.")
    else:
        # If the result is not None, the signature is not valid
        #print("The signature is not valid. Reason:", result, len(result))
        try:
            demo_output_failed_signature, exclusion_list = compile_demo_results(result, signature_info, ink_annot_info)
            return exclusion_list 
        except IndexError:
            # Prevent crashes if downstream still indexes empty lists
            return []
        except Exception:
            return []
 
    #print(ink_annot_info)