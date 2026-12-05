import fitz # don't remove fitz
from PIL import Image
import numpy as np
import re
from signature_validation_check.phi3V4 import ask_phy3
import logging
    
 
 
def A17_part3_operation_at_page_level(i, page,illegible_pages): # i => page index
    if( i+1 not in illegible_pages):
        pix = page.get_pixmap()
        pil_image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        width,height = pil_image.size
        if (width > 400 and height > 190):
            return [i, 'Pass']
 
        try:
            genai_output = ask_phy3(
                image=pil_image,
                question= "Is there a signature in this page, with a clearly visible dark background colour, as if imported as an external image? Reply yes only if you are confident, beyond doubt, that the signature, in question, is imported as an external image; otherwise, reply no. Reply no, if you can detect handwriting, which are not signatures, on this page. Reply no, if you think this page is a drawing. Make sure the page is not a drawing.")
 
        except: 
            return [i, "SSL Error"]
        
 
        try:
            match_1 = re.search(r'\\"output\\": \\"(.*?)\\"', genai_output.decode("utf-8"))
            GenAI_1_yes_no_response = match_1.group(1)[:3]
        except Exception as e:
            GenAI_1_yes_no_response = 'No'
            logging.error(f"Signature Validation for 'Scanned Page' failed at page# {i+1}. The error received from GenAI (1st prompt): {str(e)[:250]}")
 
 
        # if GenAI_1_yes_no_response == 'Yes':
        #     try:
        #         genai_output = ask_phy3(
        #         image=pil_image,
        #         question= "Is there a signature in this page, with a clearly visible dark background colour, as if imported as an external image? Reply yes only if you are confident, beyond doubt, that the signature, in question, is imported as an external image; otherwise, reply no. Reply no, if you can detect handwriting, which are not signatures, on this page. Reply no, if you think this page is a drawing. Make sure the page is not a drawing.")
        #         match_2 = re.search(r'\\"output\\": \\"(.*?)\\"', genai_output.decode("utf-8"))
        #         GenAI_2_yes_no_response = match_2.group(1)[:3]
        #     except Exception as e:
        #         GenAI_2_yes_no_response = 'No'
        #         logging.error(f"Signature Validation for 'Scanned Page' failed at page# {i+1}. The error received from GenAI (2nd prompt): {str(e)[:250]}")
 
 
        if GenAI_1_yes_no_response == 'Yes':
            #print(i, 'Yes')
            return [i, 'Fail']
        else:
            #print(i, 'No')
            return [i, 'Pass']
        # else:
        #     #print(i, 'No')
        #     return [i, 'Pass']
    else:
        return[i,'Pass']