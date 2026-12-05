import os
from pathlib import Path
from io import FileIO
from math import ceil
import io
import os
from PIL import Image
import pytesseract
import re
import fitz
import pandas as pd
import numpy as np
 
 
def getTextFromPDF(blob_data, language='eng'):
    
    '''
    The function opens all pages of the pdf, extracts text from them and converts it to a dataframe.
    
    Arguments: 
    blob_data (bytes,bytearray,BytesIO): pdf document file in memory 
    
    Returns:
    df (dataFrame) : dataframe with page numbers
    '''
    doc = fitz.open(blob_data)
 
    df = pd.DataFrame()
    for num in range(len(doc)):
        pix = doc[num].get_pixmap(dpi=300)
        # Convert the pixmap to a PIL image
        pil_bytes = pix.pil_tobytes(format='JPEG')
        img_path = io.BytesIO(pil_bytes)
        img = Image.open(img_path)
 
        if df.empty:
        # Use PyTesseract to perform OCR on the image and extract data as a dataframe which includes boxes, confidences, line and page numbers
            df = pytesseract.image_to_data(img, lang=language, output_type='data.frame')
            df['PageNumber'] = num
        else:
            df2 = pytesseract.image_to_data(img, lang=language, output_type='data.frame')
            df2['PageNumber'] = num
            df = pd.concat([df,df2])
    
    df = df.dropna(subset=['text'])
    
    return df
        
   
 