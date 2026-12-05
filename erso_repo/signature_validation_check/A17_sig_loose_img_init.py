from PIL import Image
import fitz
import pandas as pd
import re
from signature_validation_check.A17_sig_scanned_page_init import A17_part3_operation_at_page_level
from signature_validation_check.phi3V4 import ask_phy3
from shared_code.utils import blob_download_as_bytes
import logging
import time
 
 
'''
Part II:
This part contains functions to deal with scnerio 1 of A17.
Scnerio 1 of A17: 
    1. determine if a page is "not scanned" [electronically generated]
    2. If yes, determine if there are lose images
    3. If yes, determine if any if these images contains handwitten "signature"
Note: Signature, in this context can mean anything handwritten. Signatures are anything handwritten - think about it!
The question is, what is a small image with handwritten stuff doing in an electronically generated page?
The purpose of this part to flag electronically generated pages which these characteristics.
'''
 
 
'''
Function: heuristic_1_avg_pix_value_and_tess_conf
    Input: (a) pix map & (b) PIL image of a page
    Features:
        1. find average pixel value = sum(pixel intensity) / page area ==> aggregate_pixel_value
            a. since white = 255 and black = 0; the bigger this value, the more the presence of white pixels
            b. We found the sweet spot for human writing (assuming normal pen) is 510 and 750
                < 510 is too hot (too many non white pixels); > 750 is too cold (approaching blank, white image)
        2. pix.width: if the natural width of the image is < 50 pixels, it's unlikely to be an image where handwriting is present
        3. pix.height: if the natural height of the image is < 10 pixels, it's unlikely to contain handwriting
'''
def heuristic_1_avg_pix_value_and_tess_conf(pix, pil_image):
 
    try:
        aggregate_pixel_value = 0
        for x in range(pix.width):
            for y in range(pix.height):
                pixel_value = sum(pil_image.getpixel((x,y)))
                aggregate_pixel_value += pixel_value
 
 
        avg_pixel_value = aggregate_pixel_value / (pix.width * pix.height)
    
    except: avg_pixel_value = 0
 
    
    if avg_pixel_value > 510 and avg_pixel_value < 750:
        if pix.width > 50 and pix.height > 10:
            heurestic_1 = "Signature"
            return(heurestic_1)
            #print(img_index, avg_pixel_value, str(mean_conf), pix.width, pix.height, "Signature")
 
        else: 
            heurestic_1 = "Non-Signature"
            return(heurestic_1)
            #print(img_index, avg_pixel_value, str(mean_conf), pix.width, pix.height, "Non Signature")
    else: 
        heurestic_1 = "Non-Signature"
        return(heurestic_1)
        #print(img_index, avg_pixel_value, str(mean_conf), pix.width, pix.height, "Non Signature")
 
 
 
'''
Function: GenAi_lose_image takes in the pil_image of every loose image in the page. Returns if the pil_image is a signature or not
Lev 1 interpretation: Prompts GenAi to take a first look at the image
Lev 2 interpretation: Prompts GenAi to reconsider it's previous decision
'''
def GenAi_interpretation_lose_image(pil_image, level, blobname, page_num):
    if level == 1:
        try:
            genai = ask_phy3(pil_image,   
            "Does this image represent anything written by hand, drawn by hand or pen strokes? Such writings or drawings may be over or along with digital content. Always start your answer with Yes/No.")
 
            # added on 14/08/2024 by Chaitanya and Amartya
            # this was done to avoid SSL errors thrown by phi-3-vision
            # But, here, if there is SSL error we are passing the page
        
            match = re.search(r'\\"output\\": \\"(.*?)\\"', genai.decode("utf-8"))
            match_substring = match.group(1)[:3] 
        except Exception as e:
            match_substring = 'SSL Error'
            logging.error(f'GenAi call failed for file: {blobname} at page# {page_num} for Signature validation - Loose Images. Error Message: {str(e)[:250]} ')
 
 
        if match_substring == 'Yes':
            return 'Signature'
        else: return 'Non-Signature'
 
    if level == 2:
        try:
            genai = ask_phy3(pil_image, 
                    "You previously adjudicated that this image doesn not contain anything drawn or written by hand. But other algorithms suggest that the image contains handwritten work (among other things). please reconsider your previous decision. After reconsideration, if you think there are elements of handwriting or drawing by hand, start your answer with 'Yes' - and then with your explaination; if after reconsideration, you still feel the image does not contain any element of handwriting or drawing by hand, start your answer with 'No' - and then your explaination.")                                 
 
            # added on 14/08/2024 by Chaitanya and Amartya
            # this was done to avoid SSL errors thrown by phi-3-vision
            # But, here, if there is SSL error we are passing the page
            match = re.search(r'\\"output\\": \\"(.*?)\\"', genai.decode("utf-8"))
            match_substring = match.group(1)[:3]
        except Exception as e:
            match_substring = 'SSL Error'
            logging.error(f'GenAi call failed for file: {blobname} at page# {page_num} for Signature validation - Loose Images. Error Message: {str(e)[:250]} ')
 
 
        if match_substring == 'Yes':
            return 'Signature'
        else: return 'Non-Signature'
 
 
def convert_page_to_PIL(pixmap, image_type):
    if image_type == 'DeviceRGB':
        try:
            # Convert grayscale or RGB pixmap to PIL image
            image_data = pixmap.samples
            image_mode = "L" if pixmap.n == 1 else "RGB"
        
            pil_image = Image.frombytes(image_mode,(pixmap.width, pixmap.height), image_data)
        except:
            pil_image = None
 
    else:
        try:
            # Convert CMYK pixmap to RGB and then to PIL image
            pixmap_rgb = fitz.Pixmap(fitz.csRGB, pixmap)
            image_data = pixmap_rgb.samples
        
            pil_image = Image.frombytes("RGB", (pixmap.width, pixmap.height), image_data)
        except:
            pil_image = None
    
 
    return(pil_image)
 
 
# added on 14/08/2024 by Chaitanya and Amartya
# this was done to avoid SSL errors thrown by phi-3-vision
# But, here, if there is SSL error we are passing the page
# Change: added addtional parameter blobName; GenAi_interpretation_lose_image() also has this extra parameter
def A17_part2_operation_at_page_level(doc, page, page_num, blobName):
    
    #if not is_scanned(page):
    image_marker = ''
    level_marker = 0
    image_list = page.get_images()
    if len(image_list) > 0 and len(image_list) < 11: # This is a temp provision so that pages don't get stuck
        for img_index, img in enumerate(image_list):
            xref = img[0]
            pix = fitz.Pixmap(doc, xref)
            pil_image = convert_page_to_PIL(pix, img[5]) # img[5] gives the type of image e.g. (65, 0, 4710, 790, 8, 'DeviceRGB', '', 'I0', 'DCTDecode')
            width,height = pil_image.size
            if (width > 400 and height > 190):continue # only process the image size width <200 and height < 155
            genAi_lev_1 = GenAi_interpretation_lose_image(pil_image, 1, blobName, page_num)
            if genAi_lev_1 == 'Signature':
                #output.append[file, page_num, img_index, genAi_lev_1, '', '', '']
                image_marker = image_marker + str(img_index)
                level_marker = 1
                break
            # else:
            #     heuristic_1 = heuristic_1_avg_pix_value_and_tess_conf(pix, pil_image)
            #     logging.info(f"**** Signature image check, heuristic level 2 ****")
            #     if heuristic_1 == 'Signature':
            #         genAi_lev_2 = GenAi_interpretation_lose_image(pil_image, 2, blobName, page_num)
            #         logging.info(f"**** Signature image check, {genAi_lev_2} level 3 ****")
            #         if genAi_lev_2 == 'Signature':
            #             logging.info(f"**** Signature image check,  level 4 ****")
            #             image_marker = image_marker + str(img_index)
            #             level_marker = 2
            #             break
 
        
        if level_marker > 0:
            return [page_num, 'Page has suspecious signature']
        else: return [page_num, 'Pass']
 
    else: 
    #    if no images are found or loose image count >= 11
        return [page_num, 'Pass']
 
 
 
 
def a17_part2_main(blobname, metadata, exclusion_pages, start_time,doc_timeOut,test_limit=0):
    
    byte_stream = blob_download_as_bytes(blobname)
 
    doc = fitz.open(stream=byte_stream, filetype='pdf')
    output = []
    exclusion_list = []
    exclusion_pages = [x-1 for x in exclusion_pages] # Part I passes real page numbers, not page index
    for page_num, page in enumerate(doc):
        if(metadata['is_civils'] and page_num==0): # if civils skip the first page 
            continue
        if(time.time() - start_time > doc_timeOut): break #breaks if execution time reaches to doc_timeout
        if len(exclusion_list) > 10: break # breaks if it flagged more than 10 pages
        if page_num not in exclusion_pages and (page_num+1) <=metadata['page_count']:
            # I did not receive a convincing answer about what is scanned and not scanned..
            # scan_percentage is a parameter in the metadata json which calculates the area of largest image / area of page
            scan_percentage = metadata[f'page{page_num+1}']['scan_percentage']
            if scan_percentage < 50:
 
                # I just HAD to pass the doc object because fitz.Pixmap(doc, xref) needs it.
                # This step is vital to covert loose images properly
                # xref is the reference to the lose image. I know is weird, but fitz.Pixmap needs the doc object
 
                # added on 14/08/2024 by Chaitanya and Amartya
                # this was done to avoid SSL errors thrown by phi-3-vision
                # But, here, if there is SSL error we are passing the page
                # Change: passing extra argument, blobName to A17_part2_operation_at_page_level()
                try:
                    temp_val = A17_part2_operation_at_page_level(doc, page, page_num, blobname)
 
                    output.append(temp_val)
 
                    if temp_val[1] != "Pass":
                        exclusion_list.append(page_num + 1)
                except:
                    pass
                
                
                #print("A17 - Part II ", page_num + 1, temp_val[1])
 
                #Activates for internal testing -------
                if test_limit > 0:
                    if page_num >= test_limit:
                        break
                #--------------------------------------
            else:
                # call to A17 part 3 function if the page is scanned
                ignore_pages =  metadata['illegible_pages'] 
                if(metadata['is_meh']):
                    ignore_pages.extend(metadata['meh_drawing_pages'])
                temp_val = A17_part3_operation_at_page_level(page_num, page,ignore_pages)
 
                output.append(temp_val)
 
                if temp_val[1] != "Pass":
                    exclusion_list.append(page_num + 1)
 
                #print("A17 - Part III ", page_num + 1, temp_val[1])
 
                #Activates for internal testing -------
                if test_limit > 0:
                    if page_num >= test_limit:
                        break
                #--------------------------------------
 
 
    doc.close()
 
    return exclusion_list
 