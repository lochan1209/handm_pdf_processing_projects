%pip install azure-mgmt.-monitor
 
from azure.ai.ml.entities import (
    AmlCompute,
    CodeConfiguration,
    Environment,
)
 
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential
from azure.mgmt.monitor import MonitorManagementClient
from azure.mgmt.monitor.models import AutoscaleProfile, ScaleRule, MetricTrigger, ScaleAction, Recurrence, RecurrentSchedule
import random
import datetime
 
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential, ClientSecretCredential
 
credential = ClientSecretCredential(tenant_id="",
                                client_id="",
                                client_secret="")
 
 
client = ml_client = MLClient(
    credential=credential,
    subscription_id="",  
    resource_group_name="A-PRD-HAM-RG",
    workspace_name="",
)
mon_client = MonitorManagementClient(
    credential, ""
)
 
import string,random
from azure.ai.ml.entities import ManagedOnlineEndpoint
online_endpoint_name = "ocr-endpoint-erso-app-prod"
# Creating a unique endpoint name by including a random suffix
# allowed_chars = string.ascii_lowercase + string.digits
# endpoint_suffix = "".join(random.choice(allowed_chars) for x in range(5))
# online_endpoint_name = f"{online_endpoint_name}-{endpoint_suffix}"
 
print(f"Endpoint name: {online_endpoint_name}")
# define an online endpoint
endpoint = ManagedOnlineEndpoint(
    name=online_endpoint_name,
    description="opensource-ocr erso endpoint",
    auth_mode="key",
    public_network_access="disabled"
)
print(f'Endpoint "{endpoint.name}" with provisioning state "{endpoint.provisioning_state}" is retrieved')
endpoint = client.online_endpoints.begin_create_or_update(endpoint).result()
 
import os
from azure.ai.ml.entities import ManagedOnlineDeployment, OnlineRequestSettings
deployment = ManagedOnlineDeployment(
    name="tesseract-ocr-erso",
    endpoint_name=online_endpoint_name,
    environment=ml_client.environments.get(name="ocr-online-pipeline",label='latest'),
    code_configuration=CodeConfiguration(
        code=os.path.join('tesseract/', "scoring_scripts"), scoring_script="ocr_online_erso.py"
    ),
    instance_type="Standard_E8s_v3",
    instance_count=1,
    environment_variables={'STORAGE_CONN_STR':''},
    egress_public_network_access="disabled",
    request_settings = OnlineRequestSettings(request_timeout_ms=180000)
)
 
ocr_deployment = ml_client.online_deployments.begin_create_or_update(deployment).result()
 
endpoint.traffic = {deployment.name: 100}
ml_client.begin_create_or_update(endpoint).result()
 
print(ocr_deployment.id)
 
mon_client.autoscale_settings.create_or_update(
    "A-PRD-HAM-RG",
    "autoscale-ocr-endpoint-erso-app-prod",
    parameters = {
        "location" : endpoint.location,
        "target_resource_uri" : ocr_deployment.id,
        "enabled": True,
        "profiles" : [
            AutoscaleProfile(
                name="ScheduleStart",
                capacity={
                    "minimum" : 5,
                    "maximum" : 5,
                    "default" : 5
                },
                rules=[],
                recurrence = Recurrence(
                    frequency = "Week",
                    schedule = RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [6],
                        minutes = [0]
                    )
                )
            ),
            AutoscaleProfile(
                name= "{\"name\":\"Profile 2\",\"for\":\"ScheduleStart\"}",
                capacity= {
                    "minimum": 3,
                    "maximum": 3,
                    "default": 3
                },
                rules= [],
                recurrence= Recurrence(
                    frequency= "Week",
                    schedule= RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [18],
                        minutes = [0]
                    )
                )
            )
        ]
    }
)
 
mon_client.autoscale_settings.delete(
    "A-PRD-HAM-RG",
    "autoscale-ocr-endpoint-erso-app-prod",
)
mon_client.autoscale_settings.create_or_update(
    "A-PRD-HAM-RG",
    "autoscale-ocr-endpoint-erso-app-prod",
    parameters = {
        "location" : endpoint.location,
        "target_resource_uri" : ocr_deployment.id,
        "enabled": True,
        "profiles" : [
            AutoscaleProfile(
                name="ScheduleStart",
                capacity={
                    "minimum" : 5,
                    "maximum" : 5,
                    "default" : 5
                },
                rules=[],
                recurrence = Recurrence(
                    frequency = "Week",
                    schedule = RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [5],
                        minutes = [30]
                    )
                )
            ),
            AutoscaleProfile(
                name= "{\"name\":\"Profile 2\",\"for\":\"ScheduleStart\"}",
                capacity= {
                    "minimum": 1,
                    "maximum": 1,
                    "default": 1
                },
                rules= [],
                recurrence= Recurrence(
                    frequency= "Week",
                    schedule= RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [18],
                        minutes = [0]
                    )
                )
            ),
            AutoscaleProfile(
                name="Profile3",
                capacity={
                    "minimum" : 2,
                    "maximum" : 2,
                    "default" : 2
                },
                rules=[],
                recurrence = Recurrence(
                    frequency = "Week",
                    schedule = RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [18],
                        minutes = [1]
                    )
                )
            ),
            AutoscaleProfile(
                name= "{\"name\":\"Profile 2\",\"for\":\"Profile3\"}",
                capacity= {
                    "minimum": 1,
                    "maximum": 1,
                    "default": 1
                },
                rules= [],
                recurrence= Recurrence(
                    frequency= "Week",
                    schedule= RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Monday", "Tuesday","Wednesday","Thursday","Friday"],
                        hours = [22],
                        minutes = [0]
                    )
                )
            ),
            AutoscaleProfile(
                name="Profile4",
                capacity={
                    "minimum" : 1,
                    "maximum" : 1,
                    "default" : 1
                },
                rules=[],
                recurrence = Recurrence(
                    frequency = "Week",
                    schedule = RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Saturday", "Sunday"],
                        hours = [0],
                        minutes = [0]
                    )
                )
            ),
            AutoscaleProfile(
                name= "{\"name\":\"Profile 2\",\"for\":\"Profile4\"}",
                capacity= {
                    "minimum": 1,
                    "maximum": 1,
                    "default": 1
                },
                rules= [],
                recurrence= Recurrence(
                    frequency= "Week",
                    schedule= RecurrentSchedule(
                        time_zone = "UTC",
                        days = ["Saturday", "Sunday"],
                        hours = [23],
                        minutes = [59]
                    )
                )
            ),
        ]
    }
)
 
import urllib
import logging
import os, ssl, json
import requests, base64
def mlOnlineEndpointReq(endpoint_url:str, request_json: json, bearer_token:str, deployment_name=None, allowSelfSignedHttps=True):
 
    logging.info(f"Online Endpoint Inference Function Initiated")
   
    # this line is needed if you use self-signed certificate in your scoring service.
    if allowSelfSignedHttps and not os.environ.get('PYTHONHTTPSVERIFY', '') and getattr(ssl, '_create_unverified_context', None):
        ssl._create_default_https_context = ssl._create_unverified_context
 
    body = str.encode(json.dumps(request_json))
 
    if not bearer_token:
        raise Exception("A key should be provided to invoke the endpoint")
 
    # The azureml-model-deployment header will force the request to go to a specific deployment.
    # Remove this header to have the request observe the endpoint traffic rules
    headers = {'Content-Type':'application/json',#'multipart/form-data',
               'Authorization':('Bearer '+ bearer_token)}
    if deployment_name:
        headers['azureml-model-deployment'] = deployment_name
 
    #req = urllib.request.Request(endpoint_url, body, headers)
    response = requests.post(url=endpoint_url,data=body,headers=headers,)
                  #files={'file1':('samplepdf.pdf',open('samplepdf.pdf','rb'),'2')})
    try:
        # response = urllib.request.urlopen(req)
        # print(response)
        # result = str(response.read().decode())
        # print(result)
       
        logging.info(f"Online Endpoint  result {response}")
        logging.info(f"Online Endpoint  Inference Function Completed")
        return response
    except urllib.error.HTTPError as error:
        logging.info(f"The request failed with status code: {error.code}")
 
        # Print the headers - they include the requert ID and the timestamp, which are useful for debugging the failure
        logging.info(f"{error.info()}")
        error = error.read().decode("utf8", 'ignore')
        logging.info(f"{error}")
 
import base64
resp = mlOnlineEndpointReq(endpoint_url='https://ocr-endpoint-ehi5b.uksouth.inference.ml.azure.com/score',
request_json={'file_name':'Test_200624- Copy.pdf','bounding_boxes':False, 'start_page':1, 'time_out':120, 'nnbDoc_LTQR': 'True', 'nnbDoc_docType': 'Document'},
bearer_token='W0VN1kYgcr6luOGw5nSaRKUcJnh3ZNkC',deployment_name='tesseract-ocr')
 
print(resp.json())
 