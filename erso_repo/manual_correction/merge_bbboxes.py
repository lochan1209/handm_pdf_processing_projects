import numpy as np
 
 
def bb_intersection_over_union(boxA, boxB):
    # determine the (x, y)-coordinates of the intersection rectangle
    # print('boxa', boxA)
    # print('boxb', boxB)
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[2], boxB[2])
    yB = min(boxA[3], boxB[3])
 
    # compute the area of intersection rectangle
    interArea = max(0, xB - xA + 1) * max(0, yB - yA + 1)
 
    # compute the area of both the prediction and ground-truth
    # rectangles
    boxAArea = (boxA[2] - boxA[0] + 1) * (boxA[3] - boxA[1] + 1)
    boxBArea = (boxB[2] - boxB[0] + 1) * (boxB[3] - boxB[1] + 1)
 
    # compute the intersection over union by taking the intersection
    # area and dividing it by the sum of prediction + ground-truth
    # areas - the interesection area
    iou = interArea / float(boxAArea + boxBArea - interArea)
 
    # return the intersection over union value
    return iou
 
 
 
 
def merge_recur(boxes, current_box, iou_threshold):
 
    to_merge = [current_box]
    remove_boxes = []
    # Compare current box with all other boxes
    for other_box in boxes[:]:
        # print('otherbox', other_box)
        # print('current', current_box)
        if bb_intersection_over_union(current_box, other_box) > iou_threshold:
            # print('otherbox merge', other_box)
            to_merge.append(other_box)
            boxes.remove(other_box)
            remove_boxes.append(other_box)
    # Merge all boxes in to_merge by calculating the union of their coordinates
    merged_x1 = min([b[0] for b in to_merge])
    merged_y1 = min([b[1] for b in to_merge])
    merged_x2 = max([b[2] for b in to_merge])
    merged_y2 = max([b[3] for b in to_merge])
    merged_boxes = [merged_x1, merged_y1, merged_x2, merged_y2]
 
 
    return merged_boxes, remove_boxes    
def merge_boxes(boxes, iou_threshold=0.5):
    """
    Merge boxes based on IoU threshold.
    Args:
        boxes: List of bounding boxes [(x1, y1, x2, y2), ...]
        iou_threshold: Threshold above which boxes will be merged
    Returns:
        Merged list of boxes.
    """
    merged_boxes = []
    while boxes:
        current_box = boxes.pop(0)
        # print('current', current_box)
        to_merge = [current_box]
        boxes2 = []
        # Compare current box with all other boxes
        for other_box in boxes[:]:
            # print('otherbox', other_box)
            if bb_intersection_over_union(current_box, other_box) > iou_threshold:
                # print('otherbox merge', other_box)
                to_merge.append(other_box)
                # Merge all boxes in to_merge by calculating the union of their coordinates
                merged_x1 = min([b[0] for b in to_merge])
                merged_y1 = min([b[1] for b in to_merge])
                merged_x2 = max([b[2] for b in to_merge])
                merged_y2 = max([b[3] for b in to_merge])
                current_box = [merged_x1, merged_y1, merged_x2, merged_y2]
                try:
                    boxes.remove(other_box)
                except:
                    pass
                # print('BOXES', other_box)
                # boxes.remove(other_box)
                import copy
                current_box, remove_boxes = merge_recur(copy.deepcopy(boxes), current_box, iou_threshold)
                for bb in remove_boxes:
                    # print('bb', bb)
                    boxes.remove(bb)
                    # print('bb boxes', boxes)
 
        # Merge all boxes in to_merge by calculating the union of their coordinates
        # merged_x1 = min([b[0] for b in to_merge])
        # merged_y1 = min([b[1] for b in to_merge])
        # merged_x2 = max([b[2] for b in to_merge])
        # merged_y2 = max([b[3] for b in to_merge])
        # merged_boxes.append([merged_x1, merged_y1, merged_x2, merged_y2])
        merged_boxes.append(current_box)
    return merged_boxes
 
 
 
def box_center(box):
    """
    Calculate the center (cx, cy) of a bounding box.
    Args:
        box: (x1, y1, x2, y2) coordinates of the box
    Returns:
        (cx, cy): Center of the box
    """
    x1, y1, x2, y2 = box
    cx = (x1 + x2) / 2
    cy = (y1 + y2) / 2
    return cx, cy
 
def distance(box1, box2):
    """
    Calculate the Euclidean distance between the centers of two boxes.
    Args:
        box1: (x1, y1, x2, y2) coordinates of the first box
        box2: (x1, y1, x2, y2) coordinates of the second box
    Returns:
        Distance between the centers of the two boxes
    """
    cx1, cy1 = box_center(box1)
    cx2, cy2 = box_center(box2)
    return np.sqrt((cx1 - cx2) ** 2 + (cy1 - cy2) ** 2)
 
 
 
def merge_recur_dist(boxes, current_box, distance_threshold):
 
    to_merge = [current_box]
    remove_boxes = []
    # Compare current box with all other boxes
    for other_box in boxes[:]:
        # print('otherbox', other_box)
        # print('current', current_box)
        if distance(current_box, other_box) < distance_threshold:
            # print('otherbox merge', other_box)
            to_merge.append(other_box)
            boxes.remove(other_box)
            remove_boxes.append(other_box)
    # Merge all boxes in to_merge by calculating the union of their coordinates
    merged_x1 = min([b[0] for b in to_merge])
    merged_y1 = min([b[1] for b in to_merge])
    merged_x2 = max([b[2] for b in to_merge])
    merged_y2 = max([b[3] for b in to_merge])
    merged_boxes = [merged_x1, merged_y1, merged_x2, merged_y2]
 
 
    return merged_boxes, remove_boxes   
 
def merge_boxes_dist(boxes, distance_threshold=50):
    """
    Merge boxes based on distance threshold.
    Args:
        boxes: List of bounding boxes [(x1, y1, x2, y2), ...]
        distance_threshold: Threshold for distance between boxes to consider them close enough to merge
    Returns:
        Merged list of boxes.
    """
 
    merged_boxes = []
    while boxes:
        current_box = boxes.pop(0)
        # print('current', current_box)
        to_merge = [current_box]
        boxes2 = []
        # Compare current box with all other boxes
        for other_box in boxes[:]:
            # print('otherbox', other_box)
            # print(distance(current_box, other_box))
            if distance(current_box, other_box) < distance_threshold:
                # print('otherbox merge dist', other_box)
                to_merge.append(other_box)
                # Merge all boxes in to_merge by calculating the union of their coordinates
                merged_x1 = min([b[0] for b in to_merge])
                merged_y1 = min([b[1] for b in to_merge])
                merged_x2 = max([b[2] for b in to_merge])
                merged_y2 = max([b[3] for b in to_merge])
                current_box = [merged_x1, merged_y1, merged_x2, merged_y2]
                try:
                    boxes.remove(other_box)
                except:
                    pass
                # print('BOXES', other_box)
                # boxes.remove(other_box)
                import copy
                current_box, remove_boxes = merge_recur_dist(copy.deepcopy(boxes), current_box, distance_threshold)
                for bb in remove_boxes:
                    # print('bb', bb)
                    boxes.remove(bb)
                    # print('bb boxes', boxes)
 
        # Merge all boxes in to_merge by calculating the union of their coordinates
        # merged_x1 = min([b[0] for b in to_merge])
        # merged_y1 = min([b[1] for b in to_merge])
        # merged_x2 = max([b[2] for b in to_merge])
        # merged_y2 = max([b[3] for b in to_merge])
        # merged_boxes.append([merged_x1, merged_y1, merged_x2, merged_y2])
        merged_boxes.append(current_box)
    return merged_boxes