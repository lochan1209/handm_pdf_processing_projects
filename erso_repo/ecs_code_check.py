import re
import time
import logging
import json
 
# list of ecs codes in the document
def ecs_code(content, is_meh, page_num):
    ecs_codes = []
    words = re.split(r'\s+|[,;_|&.]',content)
    previousWord1=None 
    previousWord2 =None
    ecs_found = False
    for word in words:
        if len(word)>8:
            if re.match(r'[^\[A-Z-0-9a-z\]]',word[0]):
                word = word[1:]
            if re.match(r'[^\[A-Z-0-9a-z\]]',word[len(word)-1]):
                word = word[:len(word)-1]
        if 9 < len(word) < 20 :
            # 1HLG0111ZA
            # char 0 can be A-Z or Hypen or 0-9
            # char 1,2 must be A-Z                  # char 3 must be A-Z or Hypen
            # char 4,5,6,7 must be 0-9 or Hypen     # char 8,9 must be A-Z  
            # char 10 should be A-Z or Hypen        # From char 11 no Hypen is expected
            if re.match(r'''[A-Z0-9-]{1}[A-Z]{2}[A-Z0-9-][0-9-]{4}[A-Z]{2}''',word) and word[:4]!='NNB-':
                if len(word) > 10:
                    if re.match(r'[A-Z-]',word[10]):
                        if len(word) >11:
                            part2 = word[11:len(word)-1]
                            if len(re.findall(r'[A-Z0-9]',part2))==len(part2):
                                ecs_codes.append(word)
                        else:
                            ecs_codes.append(word)
                else:
                    # this is to ignore the ECS code if the previous words are isometric projections
                    if previousWord1 is not None and previousWord2 is not None:
                        if previousWord2.lower() == 'isometric' and previousWord1.lower() == 'handbook': 
                            ecs_found = True
                        # if in meh document, if ECS code is prepended by the word Location then ignore
                        # In some documents, it is Location or Location Room, that is why we are checking previous 2 words
                        elif (is_meh and (previousWord2 =='Location' or previousWord1 == 'Location')):
                            pass
                        else:
                            if ecs_found  == False:
                                ecs_codes.append(word)
        previousWord2 = previousWord1
        previousWord1 = word
    return ecs_codes
 
 
 
def generate_doc_ref_val(input_dict):
    doc_ref = ""
    if len(input_dict) < 10:
        doc_ref += ",".join([key.split(" ")[-1] for key in input_dict])
    else:
        keys = list(input_dict.keys())[:10]
        doc_ref += ",".join([key.split(" ")[-1] for key in keys]) 
        doc_ref += "...[X]"       
    return doc_ref
 
 
def main(metadata:dict):
    start_time = time.time()
    scenario_ecs_missing_in_metadata_present_in_doc_onsite = {
        "name": "ECS Codes",
        "comment": "ECS Codes missing in metadata but exist in document: ",
        "commentGrading": "Major",
        "documentReference" : "Page",
        "documentReferenceValue": "",
        "commentVisibility" : "Public",
        "commentStatus" : "Open"
    }
    scenario_ecs_present_in_offsite = {
        "name": "ECS Codes",
        "comment": "Possible incorrect geographical location as ECS Codes have been found in the document : ",
        "commentGrading": "Major",
        "documentReference" : "Page",
        "documentReferenceValue": "",
        "commentVisibility" : "Public",
        "commentStatus" : "Open"
    }
    scenario_ecs_missing_in_offsite = {
        "name": "ECS Codes",
        "comment": "",
        "commentGrading": "Major",
        "documentReference" : "Page",
        "documentReferenceValue": "",
        "commentVisibility" : "Public",
        "commentStatus" : "Open"
    }
    scenario_ecs_missing_in_onsite = {
        "name": "ECS Codes",
        "comment": "ECS Code located in metadata : ",
        "commentGrading": "Major",
        "documentReference" : "Page",
        "documentReferenceValue": "",
        "commentVisibility" : "Public",
        "commentStatus" : "Open"
    }
    scenario_ecs_present_in_onsite = {
        "name": "ECS Codes",
        "comment": "",
        "commentGrading": "Major",
        "documentReference" : "Page",
        "documentReferenceValue": "",
        "commentVisibility" : "Public",
        "commentStatus" : "Open"
    }
    # print(metadata)
    logging.info(f"Starting ECS code checks for file: {metadata['blobName']} & nnbdoc_id: {metadata['nnbDoc_id']}")
    # coming from metadata
    ecs_codes, site_type, total_pages = metadata['nnbDoc_ECS'], metadata['nnbDoc_geographicLocation'] if metadata['nnbDoc_geographicLocation'] else '', metadata['page_count']
    codes = ecs_codes.split(',')
    codes_from_metadata = [c for c in codes if c.strip().split(',')]
    all_ecs_codes_in_file = []
    ecs_metadata_matches, missing_codes_pagewise, codes_from_doc_pagewise = set(), {}, {}
    ignore_pages =  metadata['illegible_pages'] 
    if(metadata['is_meh']):
        ignore_pages.extend(metadata['meh_drawing_pages'])
    if metadata:
        for p in range(1, total_pages):
            if (f'page{p}' in metadata and p not in ignore_pages):
                content, missing_codes = metadata[f"page{p}"]["page_content"], []
                # print(f"content from {p}:", content)
                for code in codes_from_metadata:
                    if len(code)> 2:
                        if code not in content:
                                    # ecs_metadata_matches.add(code)
                            missing_codes.append(code)
                                    # break
                        else:
                            ecs_metadata_matches.add(code)
                if len(missing_codes) != 0:
                    missing_codes_pagewise[f'page {p}'] = missing_codes
                codes_from_doc = ecs_code(content.replace('/n',' '), metadata['is_meh'], p)
                # print("codes from doc", codes_from_doc)
                new_codes_from_doc =  [code for code in codes_from_doc if code not in codes_from_metadata]
                if len(new_codes_from_doc) != 0 :
                    codes_from_doc_pagewise[f'page {p}'] = list(set(new_codes_from_doc))
                all_ecs_codes_in_file = all_ecs_codes_in_file + codes_from_doc
    end_time = time.time()
    tot_time = end_time - start_time    
    if site_type == 'Onsite - System/Building': # ecs code is mandatory
        # ECS Missing in metadata but present in document for onsite
        if len(ecs_codes) < 1 and len(codes_from_doc_pagewise) > 0:
            comment = ""
            if len(codes_from_doc_pagewise) < 10:
                comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in codes_from_doc_pagewise])
            else:
                keys = list(codes_from_doc_pagewise.keys())[:10]
                comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in keys])
                comment +=  "...[X]"
            scenario_ecs_missing_in_metadata_present_in_doc_onsite["comment"] += comment
            # scenario_ecs_missing_in_metadata_present_in_doc_onsite["documentReferenceValue"] = generate_doc_ref_val(codes_from_doc_pagewise)
            scenario_ecs_missing_in_metadata_present_in_doc_onsite['time'] = tot_time
            
            return scenario_ecs_missing_in_metadata_present_in_doc_onsite
        else:
            #print("onsite with metadata")
            # if len(missing_codes_pagewise) == 0:
            if ecs_metadata_matches == set(codes) and len(codes_from_doc_pagewise) == 0:
                scenario_ecs_present_in_onsite['time'] = tot_time
                return scenario_ecs_present_in_onsite
            elif ecs_metadata_matches == set(codes) and len(codes_from_doc_pagewise) != 0:
                comment = ""
                if len(codes_from_doc_pagewise) < 10:
                    comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in codes_from_doc_pagewise])
                else:
                    keys = list(codes_from_doc_pagewise.keys())[:10]
                    comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in keys])
                    comment +=  "...[X]"
                scenario_ecs_missing_in_metadata_present_in_doc_onsite['comment'] += comment
                #scenario_ecs_missing_in_metadata_present_in_doc_onsite['documentReferenceValue'] += generate_doc_ref_val(codes_from_doc_pagewise)
                scenario_ecs_missing_in_metadata_present_in_doc_onsite['time'] = tot_time
                
                return scenario_ecs_missing_in_metadata_present_in_doc_onsite
            else:
                # print(all_ecs_codes_in_file)
                # ECS codes in metadata not in document
                if len(codes_from_metadata) < 10:
                    scenario_ecs_missing_in_onsite["comment"] += ", ".join(codes_from_metadata)
                    scenario_ecs_missing_in_onsite['time'] = tot_time
                else:
                    scenario_ecs_missing_in_onsite["comment"] += ", ".join(codes_from_metadata[:10]) + "...[X]"
                    scenario_ecs_missing_in_onsite['time'] = tot_time
                # print(scenario_ecs_missing_in_onsite)
                return scenario_ecs_missing_in_onsite            
    else:
 
        # no ecs codes in document for offsite being considered as pass
        # conditions on hold : and len(ecs_codes) < 1  and site_type == 'Offsite'
        if len(all_ecs_codes_in_file) == 0 :
            # scenario_ecs_missing_in_offsite["documentReferenceValue"] = ",".join([str(x) for x in [i if i < 10 else 'X' for i in range(1, min(total_pages +1, 10) )]])
            scenario_ecs_missing_in_offsite['time'] = tot_time
            return scenario_ecs_missing_in_offsite
        
        comment = ""
        if len(codes_from_doc_pagewise) < 10:
            comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in codes_from_doc_pagewise])
        else:
            keys = list(codes_from_doc_pagewise.keys())[:10]
            comment += ", ".join([", ".join(codes_from_doc_pagewise[key]) + " on " + key for key in keys])
            comment +=  "...[X]"
 
        scenario_ecs_present_in_offsite['comment'] += comment
        scenario_ecs_present_in_offsite['time'] = tot_time
        return  scenario_ecs_present_in_offsite