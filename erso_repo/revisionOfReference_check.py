import re
from collections import defaultdict
import time
import logging
 
'''
The code will cover reference documents in the following patterns:
TC number e.g. 100817596
contract number HPC- or UKX- pr Hk with number e.g. HPC-ETIMX-AU-ALL-SPT-000193, UKX-ETIMX-AU-ALL-SPT-000193, HK5312-DEF-DRW-AU-XXX-100001
Design and construction standards e.g. RCC-E:
BPE-19-040-NNB-SR-0073-C
International standards e.g. ISO 900:, EN 61439-1:, IEC 62208:, NFC 51 111:, BS EN 12570, NF EN 25-030-2
ECMA 142192
ENTECH060017
project plans e.g. BYES-QUA-PLA-002
CSTC 43/92/2612
PB 3.0.0.4, AA 3.0.0.4, RL 3.2.3.1
Quality management - Q.1.4.00:
D305917003416
Book of Technical Specification - BTS 74.C.014, 91.C.038
Organigram - BWC_00005.01
Procurement Specification of Temperature Bosses - BNI-PTB
Motors - ERS_009 TQ-115
Design Package Release Note - DPRN-CS-001
Handbooks ans status reports - 1HLI1031ZA
'''
# Function to filter out the contract or legacy reference number
def filter_out_legacy_ref(metadata, page_count):
    parent_ref_pattern = r'\b((:?HPC|HK\d+)-(\s?)\w*-(\s?)\w*-(\s?)\w*-(\s?)\w*-(\s?)\d*)\b|\bHOW-\w*-\w*-\d+\b|\bGNSR-\w*-\d+-\d+\b|\bBNI_\w*-\w*\b|\bBPT-\d+\b'
    reference_counts = defaultdict(int)
    for page_num in range(1, page_count+1):
        text = metadata[f"page{page_num}"]["page_content"]
        references = [(m.group(0), m.start(), m.end()) for m in re.finditer(parent_ref_pattern,text)]
 
        for ref,start, end in references:
            if ref:
                reference_counts[ref] +=1
 
    if reference_counts:
        max_count = max(reference_counts.values())
        max_references = [ref for ref,count in reference_counts.items() if count == max_count]
    else:
        max_references,max_count = [], 0
    return max_references
# Function to find out revisions within vicinity of reference documents
def find_vicinity_revisions(text, references,rev_pattern,page_num,max_vicinity=100):
    flag=True
    #revisions=[]
 
    for i,(ref,ref_start, ref_end) in enumerate(references):
        
        initial_vicinity = 25
        if i + 1 < len(references):
            next_ref_start = references[i + 1][1]
            vicinity_start = ref_end -2
            vicinity_end = next_ref_start
            # print(f'vicinity start for {ref} : {vicinity_start}')
            # print(f'vicinity end for {ref} : {vicinity_end}')
        else:
            vicinity_start =ref_end -2
            vicinity_end = min(len(text), ref_end + max_vicinity)
            # print(f'vicinity end for {ref} : {vicinity_end}')
        current_vicinity = vicinity_start + initial_vicinity+2
        while current_vicinity<=vicinity_end+initial_vicinity+2:
            incremental_end = min(current_vicinity, vicinity_end)
            vicinity_text = text[vicinity_start:incremental_end]
            # print(f'vicinity text: {vicinity_text}')
            revisions= re.findall(pattern=rev_pattern, string=vicinity_text)
            # current_vicinity+=25
            if revisions:
                # print(f'revision {revisions} found on page {page_num} for ref {ref}') 
                break
            else:
                # print(f'revision {revisions} not found for ref {ref}') 
                current_vicinity = current_vicinity + initial_vicinity
                # if current_vicinity>vicinity_end:
                #     print(f'revision {revisions} not found for ref {ref}') 
                    
            # return revisions
        if not revisions:
            # print(f'revision {revisions} not found on page {page_num} for ref {ref}') 
            flag = False
 
    return flag        
 
        
        # revisions.extend(revisions
def main(metadata: dict)->dict:
    
    start_time = time.time()
    logging.info(f"Revision Number of Referenced Document check started for file {metadata['blobName']}")
    page_count = metadata["page_count"]
    TC_ID = metadata["nnbDoc_id"]
    TC_ID = str(TC_ID)
    skipRevisionReferenceCheck = False
 
    ref_pattern = r'\b(\b1\d{8}\b|\b(?:HPC|UKX|HK\d+)-(\s?)\w*-(\s?)\w*-(\s?)\w*-(\s?)\w*-(\s?)\d*\b|\b(BYES)-\w*-\w*-\d*\b|\b((?:ISO|EN|IEC)(\s?)\d+(:?))\b|\b(?:BS|NF) EN (\s?)\d+\b|\b(E[A-Z]{4,5}(\s?))\d+|\bCSTC\s\d+|\bNNB-\d+|\bRCC-\w+|\bBNI-\w+|\b91\.[A-Z]{1}\.\b|\bD\d{12}|\bMCR \w+|\b44\.[A-Z]{1}\.\b|\b(?:AA|PB|RL) \d{1}\.\b|\bBWC_\b|\bQ\.\d+\.\d+\.\d+\b|\bERS_\d+\s*\w*-\d+\b|\bPB \d+|\bAA \d+|\bBTS\s*(-?)\d+\b|\bDIN\sEN\s\d+|\bIEEE\sStd\s\d+|\bNFC\s*\d+|\bDPRN-\w*-\d+|\b1HLI\w*\b|\bBPT-\d+\b|\bBPE-(\s*?)\d+-(\s*?)\d+-(\s*?)\w*-(\s*?)\w*-(\s*?)\d+-(\s*?)\w*\b)|\bNNB/[a-zA-Z]+/[a-zA-Z]+/\d+\b|\bSAL-[A-Z]+-[A-Z]+-[A-Z]+-\d+\b'
    rev_pattern = r'[Rr][Ee][Vv]\.?\s?(?:\d{1,3}|[A-Z])\b|\b(?<=:)\d{4}\b|\b(?<=[\s])\b[A-Z]\b(?=[\s])\b|\s\d{1,4}\s|\[[A-Z]\]|\b\s20[0-9]{2}|\bGC-\d{4}|\b[Rr]evision\s?[A-Z]\b|\b[Rr]evision\s?\d+\b|\b[Vv]ersion\s?\d+\b|\b[Vv]\s?\d+\b'
 
    meh_ref_pattern =  r'\bVer\s*No\b|\bYear|\bSAL-[A-Z]+-[A-Z]+-[A-Z]+-\d+\b'
    meh_rev_pattern = r'\b[Vv]\s?\d+\b|\b\d+\b'
 
    string_list = ["INDEX TITLE","Document Title Document Number","Reference Documents", "Documents related to this EOMR","References","TeamCenter ID Designation"
                   ,"TC Document","Supplier Document","Reference Number  Title","Document reference","ITEM  IDENTIFICATION","Reference","Ver No."]
    comment = ''
    missing_revisions_pages = []
 
    # Variables to check MPI, PI and RWI reports
    MPI_report_text = "Magnetic Particle Inspection Report"
    PI_report_text = "Penetrant Inspection Report"
    RWI_report_text = "Radiography Weld Inspection Report"
 
    legacy_reference = filter_out_legacy_ref(metadata, page_count)
    ignore_pages =  metadata['illegible_pages'] 
 
    if(metadata['is_meh']):
        ignore_pages.extend(metadata['meh_drawing_pages'])
    
    mehContractIdList = ['28596', '28597', '29817', '47894', 'HK2721', 'HK4102', 'HK4102-1', 'HK4102-2', 'HK4102-3', 'HK4102-4', 'HK4284', 'HK4286', 'HK4291-1', 'HK4297-2', 'OH3631', 'OH3631-2', 'OH3631-4', 'OH3631-5']
    if metadata['nnbDoc_contractID'] in mehContractIdList:
        skipRevisionReferenceCheck = True
    electricTemplateIds = ['HK8010-IEG-ITR','HK8010-HVAC-ITR','HK8010-ALL','HK8010-BNI-LTQR','HK8010-CI-BOP','HK8010-BNI','HK8010-PIPE-TRA','HK8010-HVAC','HK8010-IEG','HK8010-ELEC-TRA','HK8010-PIPE-TEM','HK8010-IED','HK8010-BNI-ITR','HK8010-BOP-LTQR','HK8010-ALL-LTQR','HK8010-HVAC-LTQR','HK8010-ELEC-TEM','HK8010-MISC-TEM','HK8010-HVAC-TEM','HK8010-IEG-LTQR','HK8010-I&C','HK8010-IED-LTQR','HK8010-BOP-ITR','HK8010-IED-ITR']
    if skipRevisionReferenceCheck == False:
        for page_num in range(1, page_count+1):
            if((metadata['nnbDoc_contractID'] in electricTemplateIds) and page_num ==1) or ((metadata['nnbDoc_contractID'] in ['HK8010-IEG-ITR','HK8010-HVAC-ITR']) and page_num == 7) : #skipping page 1 for revision of reference check
                continue
            if page_num not in ignore_pages:
                flag=True
                text = metadata[f"page{page_num}"]["page_content"]
                text = text.replace('\n', ' ')
                text = text.replace('A - ACCEPTED',' ')
 
                ref_documents = re.findall(pattern=ref_pattern, string=text)
                
                min_threshold = 1
                count_docs = len(ref_documents)
 
                # find reference documents and pages
                if ((any( s.lower() in text.lower() for s in string_list) and count_docs>=min_threshold)):
                    
                    # # find co-ordinates of reference documents 
                    references = [(m.group(0), m.start(), m.end()) for m in re.finditer(ref_pattern,text)]
                    meh_references = [(m.group(0), m.start(), m.end()) for m in re.finditer(meh_ref_pattern,text)]
                    if TC_ID:
                        references = [ref for ref in references if TC_ID not in ref]
                    if legacy_reference:
                        references = [ref for ref in references if ref[0] not in legacy_reference]
 
                    if references and not(metadata['is_meh'] and (MPI_report_text.lower() in text.lower() or PI_report_text.lower() in text.lower() or RWI_report_text.lower() in text.lower())):
                        flag = find_vicinity_revisions(text,references,rev_pattern,page_num,max_vicinity=100)
                    else:
                        flag = find_vicinity_revisions(text,meh_references,meh_rev_pattern,page_num,max_vicinity=20)
                                    
                if not flag:
                    missing_revisions_pages.append(page_num)
                    comment = comment + f'Page {page_num} doesn\'t have revision number \n'
 
    missing_revisions_result = {}
    if len(missing_revisions_pages) > 10:
        formatted_missing_revisions_pages = 'Page ' + ','.join(map(str, missing_revisions_pages[:11]))
        formatted_missing_revisions_pages +=f"...(X)"
    else:
        formatted_missing_revisions_pages = 'Page ' + ','.join(map(str, missing_revisions_pages[:11]))
    
    if len(missing_revisions_pages) == 0:
        missing_revisions_result={
            "name" : "Revision Number of Referenced Document",
            "comment" : "",
            "commentGrading" : "Minor",
            "documentReference" : "Page",
            "documentReferenceValue" : "",
            "commentVisibility" : "Public",
            "commentStatus" : "Open"
        }
    else:
        missing_revisions_result={
            "name" : "Revision Number of Referenced Document",
            "comment" : "No Document Revision Number found next to referenced document.",
            "commentGrading" : "Minor",
            "documentReference" : "Page",
            "documentReferenceValue" : formatted_missing_revisions_pages,
            "commentVisibility" : "Public",
            "commentStatus" : "Open"
        }
 
    end_time = time.time()
    tot_time = end_time - start_time
    logging.info(f"Revision Number of Referenced Document check completed for file {metadata['blobName']} in {tot_time} seconds")
    missing_revisions_result['time'] = tot_time
    return missing_revisions_result