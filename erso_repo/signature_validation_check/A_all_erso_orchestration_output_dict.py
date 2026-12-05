def convert_page_numbers_to_op_string_ (list_pages):
 
    if len(list_pages) == 0:
        return ''
 
    # Convert the list of pages to a string with comma separated values
    pages_str = ', '.join(map(str, list_pages))
    
    # Check the length of the list
    if len(list_pages) <= 10:
        output_str = f"Pages {pages_str}"
    else:
        # Get the first 10 pages
        first_10_pages = ', '.join(map(str, list_pages[:10]))
        #output_str = f"Pages {first_10_pages}...({len(list_pages) - 10})"
        output_str = f"Pages {first_10_pages}...(X)"
    
    # Print the output string
    return output_str
 
 
 
def print_orchestration_output(name, comment, commentGrading, documentReference, defective_page_list, commentVisibility, commentStatus):
    
    return {
        "name": name,
        "comment": comment,
        "commentGrading": commentGrading,
        "documentReference": documentReference,
        "documentReferenceValue": convert_page_numbers_to_op_string_(defective_page_list),
        "commentVisibility": commentVisibility,
        "commentStatus": commentStatus
    }