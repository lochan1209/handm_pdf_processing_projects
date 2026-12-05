import cv2
import numpy as np
import io
# from pathlib import Path
import base64
from PIL import Image
from io import BytesIO
import os
import cv2
# import copy
import statistics
from manual_correction.intersect import *
import time
 
def crossed_out(img_arr):
   
    # try:
    # image = Image.open(f'{dir}/{file}')
    # Load the image
    # image = cv2.imread(f'{dir}/{file}')
    # image = cv2.imread(img_arr)
    # Convert the image to grayscale
    gray = cv2.cvtColor(img_arr, cv2.COLOR_BGR2GRAY)
    
    # Apply Canny edge detection
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    # cv2.imwrite(f".//{val_yolo_phi3_iou}//crossed_out_pgs//{file}_1.png", edges)
    # Apply Hough Line Transform
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=100, minLineLength=100, maxLineGap=10)
    # print(lines)
    # mask = np.zeros_like(image)
    diag_lines = []
    opp_diag_lines = []
    angles = []
    diagonal_lines = []
    positive_angles = []
    negative_angles= []
    angle_diff = 2
    diff_diag_length = 300
    min_diag_length = 200
    positive_negative_angle_diff =4
    single_diag_thresh = .70
    h, w = gray.shape
    diagonal  =  np.sqrt((w) ** 2 + (h) ** 2)
    # print('length of diagonal', diagonal)
    flg = 0
    # Iterate over the detected lines
    if lines is not None:
        for line in lines:
            x1, y1, x2, y2 = line[0]
            # Calculate the angle of the line in degrees
            angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            # print('ANGLE', angle)
            
            # Check if the angle corresponds to a diagonal line (45° or 135°)
            if 22 < abs(angle) < 60:  #or 130 < abs(angle) < 140:
                # cv2.line(image, (x1, y1), (x2, y2), (0, 255, 0), 5)
                # Draw the line on the image (for visualization)
                #cv2.line(mask, (x1, y1), (x2, y2), (0, 255, 0), 1)
                # Calculate the length of the line using the Euclidean distance formula
                length = np.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
                # Print the coordinates, angle, and length of the diagonal line
                # print(f"Diagonal Line: Start({x1}, {y1}), End({x2}, {y2}), Angle: {angle:.2f} degrees, Length: {length:.2f} pixels")
                if length >= .01 * diagonal:
                    diagonal_lines.append([(x1,y1), (x2,y2), angle, length])
                    angles.append(angle)
    # cv2.imwrite(f"{val_yolo_phi3_iou}//crossed_out_pgs//{file}.png", image)
            
    
    for ll in diagonal_lines:
        if ll[2] > 0:
            diag_lines.append(ll)
            positive_angles.append(int(ll[2]))
        else:
            opp_diag_lines.append(ll)
            negative_angles.append(int(ll[2]))
    
 
   
    def diag_calc(act_lines, act_angles, pos='diag'):
        # sorted_with_indices = sorted(enumerate(act_lines), key=lambda x: x[1][0]) 
        # act_lines = [x[1] for x in sorted_with_indices] 
        # sorted_positive_indices = [x[0] for x in sorted_with_indices]
        # act_angles = [act_angles[i] for i in sorted_positive_indices] 
        angles_mode = statistics.mode(act_angles)
        start_x, start_y = 0, 0
        end_x, end_y = 0, 0
        cnt = 0
        if pos == 'diag':
            for ll in act_lines:
                if abs(abs(angles_mode) - abs(ll[2])) <=angle_diff:
                    if cnt == 0:
                        start_x, start_y = ll[0][0], ll[0][1]
                        end_x, end_y = ll[1][0], ll[1][1]
                        cnt = cnt +1
                    else:
                        start_x = min(start_x, ll[0][0])
                        start_y = min(start_y, ll[0][1])
                        end_x = max(end_x, ll[1][0])
                        # end_y = max(end_y, ll[1][1])
                        # if abs(start_x - ll[0][0]) <=10:
                        #     start_x = min(start_x, ll[0][0])
                        #     start_y = min(start_y, ll[0][1])
                        #     end_x = max(end_x, ll[1][0])
                        #     end_y = max(end_y, ll[1][1])
                        # else:
                        #     start_x, start_y = ll[0][0], ll[0][1]
                        #     end_x, end_y = ll[1][0], ll[1][1]
                           
 
                        
                            
        else:
            for ll in act_lines:
                if abs(abs(angles_mode) - abs(ll[2])) <=angle_diff:
                    if cnt == 0:
                        start_x, start_y = ll[0][0], ll[0][1]
                        end_x, end_y = ll[1][0], ll[1][1]
                        cnt = cnt +1
                    else:
                        start_x = min(start_x, ll[0][0])
                        start_y = max(start_y, ll[0][1])
                        end_x = max(end_x, ll[1][0])
                        end_y = min(end_y, ll[1][1])
                        # if abs(start_x - ll[0][0]) <=20:
                        #     start_x = min(start_x, ll[0][0])
                        #     start_y = max(start_y, ll[0][1])
                        #     end_x = max(end_x, ll[1][0])
                        #     end_y = min(end_y, ll[1][1])
                        # else:
                        #     start_x, start_y = ll[0][0], ll[0][1]
                        #     end_x, end_y = ll[1][0], ll[1][1]
 
        length = np.sqrt((end_x - start_x) ** 2 + (end_y - start_y) ** 2)
        #if angles_mode < 0:
        #    angles_mode = abs(angles_mode) + 180
        angle_radians = np.radians(angles_mode)
        print(angle_radians)
    #    if angle_radians < 0:
    #        angle_radians = 360 - abs(angle_radians)
        x22 = start_x + length * np.cos(angle_radians)
        y22 = start_y + length * np.sin(angle_radians)
        print('--->',start_x, start_y, x22, y22, length, angles_mode, pos)
    # return start_x, start_y, int(x22), int(y22)
        #if pos == 'no':
        #    print('--', end_x, end_y, start_x, start_y)
            #return start_x, start_y, end_x, end_y
        #    return start_x, start_y, int(x22), int(y22)
        return start_x, start_y, int(x22), int(y22), length, angles_mode
    
 
    if len(diag_lines) !=0:
        start_x, start_y, x22, y22, positive_length, angles_mode_pos = diag_calc(diag_lines, positive_angles)
        print('positive length', positive_length)    
 
    if len(opp_diag_lines) !=0:
        start_xx, start_yy, x222, y222, negative_length, angles_mode_neg = diag_calc(opp_diag_lines, negative_angles, 'opp_diag')
        print(start_xx, start_yy, x222, y222)
        # print('negative length', negative_length)
        # print('length of diagonal', diagonal)
        
    if len(diag_lines) !=0 and len(opp_diag_lines) !=0:
        if abs(positive_length - negative_length) < diff_diag_length and abs(angles_mode_pos) - abs(angles_mode_neg) <=positive_negative_angle_diff and positive_length >=min_diag_length and negative_length >=min_diag_length:
            
 
            p1 = Point(start_x, start_y) 
            q1 = Point(x22, y22) 
            p2 = Point(start_xx, start_yy) 
            q2 = Point(x222, y222)
            
            if doIntersect(p1, q1, p2, q2): 
                # cv2.line(mask, (start_x, start_y), (x22, y22), (0, 255, 0), 1)
                # cv2.line(mask, (start_xx, start_yy), (x222, y222), (0, 255, 0), 1)
                # cv2.line(image, (start_x, start_y), (x22, y22), (0, 255, 0), 3)
                # cv2.line(image, (start_xx, start_yy), (x222, y222), (0, 255, 0), 3)
                # cv2.imwrite(f"{val_yolo_phi3_iou}//crossed_out_pgs//{file}.png", image)
            
                flg =1
                # print('crossed-out page')
 
        # cv2.line(image, (start_x, start_y), (x22, y22), (0, 255, 0), 3)
        # cv2.line(image, (start_xx, start_yy), (x222, y222), (0, 255, 0), 3)
        # cv2.imwrite(f"{val_yolo_phi3_iou}//crossed_out_pgs//{file}.png", image)
 
 
    if len(diag_lines) !=0 and positive_length >= single_diag_thresh *(diagonal):
        # cv2.line(image, (start_x, start_y), (x22, y22), (0, 255, 0), 3)
        flg = 1
 
 
    if len(opp_diag_lines) !=0 and negative_length >= single_diag_thresh *(diagonal):
        # cv2.line(image, (start_xx, start_yy), (x222, y222), (0, 255, 0), 3)
        flg = 1
        # cv2.imwrite(f"./{val_yolo_phi3_iou}//crossed_out_pgs//{file}.png", image)
 
    if flg ==1:
        # print(f'crossed-out {file}')
        # print(val_yolo_phi3_iou)
        # cv2.imwrite(f".//{val_yolo_phi3_iou}//crossed_out_pgs//{file}.png", image)
        return 'crossed_out'
    else:
        return 'not_crossed_out'
    
 
def crossed_out_finder(doc, flagged_pages, illegible_pages,start_time,doc_timeOut,):
    for p in range(doc.page_count):
        if(time.time() - start_time > doc_timeOut):
            break
        if p+1 not in illegible_pages:
            pix = doc[p].get_pixmap()
            # actual_dpi = pix.xres
            pix = doc[p].get_pixmap() #dpi=300
            image = np.asarray(Image.frombytes('RGB',[pix.width,pix.height],pix.samples).convert("RGB"))
            if crossed_out(image) == 'crossed_out':
                flagged_pages.append(p+1)
                if len(flagged_pages) >10:
                    return flagged_pages
 
    return flagged_pages
 