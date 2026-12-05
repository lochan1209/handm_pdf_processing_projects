import fitz
from PIL import Image
from io import BytesIO
import os
import numpy as np
import time
 
def is_mostly_black(img, threshold=0.97, black_threshold=30):
    """
    Checks if an image is mostly black.
    :param threshold: Fraction of black pixels to consider the image as mostly black
    :param black_threshold: Intensity value below which a pixel is considered black (0-255)
    :return: True if the image is mostly black, False otherwise
    """
    # Open image and convert to grayscale
    # img = image.convert("L")  # Convert to grayscale
    # Convert image to numpy array
    img_array = np.array(img)
    # Total number of pixels
    total_pixels = img_array.size
    # Count the number of black pixels (pixels below the black_threshold)
    black_pixels = np.sum(img_array < black_threshold)
    # Fraction of black pixels
    black_fraction = black_pixels / total_pixels
    # Check if the black fraction exceeds the threshold
    # print('black_fraction', black_fraction)
    return black_fraction >= threshold
 
 
def find_digital_blacktapes(page, black_pixel_density=.97, black_threshold=30, crop_margin_shrink_prcnt=.10):
    vector_rects = {}
    cnt = -1
    boxes = []
    for p in page.get_cdrawings():  # walk through page vector graphics
        cnt = cnt +1
        if p["type"] == "s":  # ignore if “stroke” (no fill color)
            continue
        if p["fill_opacity"] != 1.0: # ignore if transparent
            continue
        if p["fill"] != (0.0, 0.0, 0.0): # ignore if not black fill color
            continue
        # if p.get('closePath') != True:
        #     continue
 
        rect2 = p['rect']
 
        width = abs(rect2[2] - rect2[0])
        height = abs(rect2[3] - rect2[1])
        if width <= 3 or height <= 3:  # ignore if small
            continue
 
        # rect4 = fitz.Rect(rect2[0] + 2, rect2[1] + 2, rect2[2]-2, rect2[3]-2)
        rect4 = fitz.Rect(rect2[0] + crop_margin_shrink_prcnt*width, rect2[1] + crop_margin_shrink_prcnt*height, rect2[2]-crop_margin_shrink_prcnt*width, rect2[3]-crop_margin_shrink_prcnt*height)
        # rect4 = rect2
        try:
            pix = page.get_pixmap(clip=rect4)
        except:
            pix = page.get_pixmap(clip=rect2)
        # pix1 = page.get_pixmap().tobytes()
 
        if rect2[3] <= page.rect[3] and rect2[2] <=page.rect[2] and rect2[0] >=0 and rect2[1] >=0:
            pil_img1 = Image.open(BytesIO(pix.tobytes())).convert("L")
            if is_mostly_black(pil_img1, threshold=black_pixel_density, black_threshold=black_threshold):
                # pix.save(f'./blk-tpe/{file_nm}-crop-{p["seqno"]}--page_{page.number}.png')
                # print(f'./blk-tpe/{file_nm}-crop-{p["seqno"]}--page_{page.number}.png')
                boxes.append([rect2[0], rect2[1], rect2[2], rect2[3]])
                vector_rects[rect2] = p["seqno"]  # this is a true candidate
                return "black-tape"
    if len(vector_rects) !=0:
        return "black-tape"
    else:
        return "NA"
 
        
 
 
def black_tape_finder(doc, start_time,doc_timeOut,illegible_pages):
    black_tape_pgs = []
    for p in range(doc.page_count):
        if(time.time() - start_time > doc_timeOut):
            break
        if p+1 not in illegible_pages:
            page = doc[p]
            found = find_digital_blacktapes(page)
            if found == 'black-tape':
                black_tape_pgs.append(p+1)
                if len(black_tape_pgs) >10:
                    return black_tape_pgs
 
    return black_tape_pgs