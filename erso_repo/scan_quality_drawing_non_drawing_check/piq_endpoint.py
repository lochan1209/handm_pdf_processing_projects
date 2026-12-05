from PIL import Image
import base64
from io import BytesIO
import urllib.request
import json
import os
import ssl
 
def allowSelfSignedHttps(allowed):
    # bypass the server certificate verification on client side
    if allowed and not os.environ.get('PYTHONHTTPSVERIFY', '') and getattr(ssl, '_create_unverified_context', None):
        ssl._create_default_https_context = ssl._create_unverified_context
 
def piq_inf(data):
    allowSelfSignedHttps(True) # this line is needed if you use self-signed certificate in your scoring service.
 
    # Request data goes here
    # The example below assumes JSON formatting which may be updated
    # depending on the format your endpoint expects.
    # More information can be found here:
    # https://docs.microsoft.com/azure/machine-learning/how-to-deploy-advanced-entry-script
 
    body = str.encode(json.dumps(data))
 
    url = os.environ["PIQ_ENDPOINT_URL"]
    # Replace this with the primary/secondary key, AMLToken, or Microsoft Entra ID token for the endpoint
    api_key = os.environ["PIQ_ENDPOINT_KEY"]
    if not api_key:
        raise Exception("A key should be provided to invoke the BRISQUE endpoint")
 
    # The azureml-model-deployment header will force the request to go to a specific deployment.
    # Remove this header to have the request observe the endpoint traffic rules
    headers = {'Content-Type':'application/json', 'Authorization':('Bearer '+ api_key), 'azureml-model-deployment': 'blue' }
 
    req = urllib.request.Request(url, body, headers)
 
    try:
        response = urllib.request.urlopen(req)
 
        result = response.read()
        result = json.loads(result)
        # print(k)
        return result
        #print("------------------")
    except urllib.error.HTTPError as error:
        print("The request failed with status code: " + str(error.code))
 
        # Print the headers - they include the requert ID and the timestamp, which are useful for debugging the failure
        print(error.info())
        print(error.read().decode("utf8", 'ignore'))
 
 
 
def ask_brisque(filename, pgs_lst, container_name) -> dict:
    #filename = '101130534_GDQ230007_A_PROTECT.pdf'
    #pgs_lst = 'all'
    #container_name= 'h-m-dev-vik'
    input = {
        "input_data": 
        {
            "inputs": {
                "doc_type": 'pdf',
                "file_name": filename,
                "pgs_lst": pgs_lst,
                "container_name": container_name,
            }
        }
    }
 
    result = piq_inf(input)
    return result