pip install torch
 
pip install transformers
 
pip install azure.mgmt.monitor
 
from mlflow.tracking import MlflowClient
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential
 
import json
import requests
import mlflow
import pandas as pd
from PIL import Image
import io
import base64
import numpy as np
from azure.mgmt.monitor import MonitorManagementClient
from azure.mgmt.monitor.models import AutoscaleProfile, ScaleRule, MetricTrigger, ScaleAction, Recurrence, RecurrentSchedule
 
import os
 
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential, ClientSecretCredential
 
credential = ClientSecretCredential(tenant_id="",
                                client_id="",
                                client_secret="")
 
 
client = ml_client = MLClient(
    credential=credential,
    subscription_id="",  
    resource_group_name="",
    workspace_name="",
)
mon_client = MonitorManagementClient(
    credential, ""
)
 
azureml_tracking_uri = ml_client.workspaces.get(
    ml_client.workspace_name
).mlflow_tracking_uri
mlflow.set_tracking_uri(azureml_tracking_uri)
 
from transformers import AutoImageProcessor, AutoModelForObjectDetection
from transformers import AutoFeatureExtractor, AutoImageProcessor, YolosFeatureExtractor
import torch
 
class YoloModelWrapper(mlflow.pyfunc.PythonModel):
  def load_context(self, context):
      self.model = AutoModelForObjectDetection.from_pretrained(context.artifacts["trained_model_dir"])
      # outputs = self.model(**inputs)
      self.model= self.model.to('cuda')
      self.image_processor = YolosFeatureExtractor.from_pretrained(context.artifacts["trained_model_dir"])
     
 
  def predict(self, context, model_input):
      with torch.no_grad():
          img = model_input['image']
          threshold = model_input['threshold']
          inputs = self.image_processor(images=img, return_tensors="pt")
          # outputs = self.model(**inputs)
          outputs = self.model(**inputs.to("cuda"))
         
          # convert outputs (bounding boxes and class logits) to Pascal VOC format (xmin, ymin, xmax, ymax)
          target_sizes = torch.tensor([img.size[::-1]])
          results = self.image_processor.post_process_object_detection(
              outputs, threshold=threshold, target_sizes=target_sizes)
          lbls = []
          for label in results[0]['labels'].tolist():
              lbls.append(self.model.config.id2label[label])
          results[0]['actual_labels'] = lbls
          return results
 
import mlflow
 
 
# Log the Hugging Face model as an artifact
# with mlflow.start_run():
#     model_info = mlflow.pyfunc.log_model(
#         artifact_path="model",
#         python_model= YoloModelWrapper(),
#         artifacts={"trained_model_dir": "./model"},
#             registered_model_name="yolo-corrections-object-detection"
#     )
 
model_name = "corrections-yolo"
tags={'yolo':'object-detect', 'gpu_enabled': 'True'}
 
# import required libraries
from azure.ai.ml import MLClient
from azure.ai.ml.entities import (
    ManagedOnlineEndpoint,
    ManagedOnlineDeployment,
    Model,
    Environment,
    CodeConfiguration,
    OnlineRequestSettings
)
from azure.identity import DefaultAzureCredential
from azure.ai.ml.constants import AssetTypes
 
# Creating a unique endpoint name
 
endpoint_name = 'corrections-a15-yolo-prod'
 
 
print(f"Endpoint name: {endpoint_name}")
 
endpoint = ManagedOnlineEndpoint(
    name=endpoint_name,
    description="corrections a15 yolo object detection endpoint",
    auth_mode="key",
    tags={"yolo": "object-detection"},
     public_network_access='disabled'
)
 
ml_client.online_endpoints.begin_create_or_update(endpoint).result()
 
from azure.ai.ml.entities import Environment, BuildContext
 
import os
custom_env_name = "yolo-obj-detection-inf"
 
# dependencies_dir = "./environment-inf"
# dockerfile_path = "Dockerfile"
# build_context = BuildContext(path=dependencies_dir, dockerfile_path=dockerfile_path)
# environment = Environment(
#     name=custom_env_name,
#     build=build_context
# )
# ml_client.environments.create_or_update(environment=environment)
 
registered_model_name = "yolo-corrections-object-detection"
latest_model_version = max(
    [int(m.version) for m in ml_client.models.list(name=registered_model_name)]
)


latest_env_version = max(
    [int(m.version) for m in ml_client.environments.list(name=custom_env_name)]
)
latest_env_version

model = ml_client.models.get(name=registered_model_name, version=latest_model_version)
 
blue_deployment = ManagedOnlineDeployment(
    name="blue",
    endpoint_name=endpoint_name,
    model=model,
    environment=ml_client.environments.get(name=custom_env_name, version=latest_env_version),
    code_configuration=CodeConfiguration(
        code="src-inf/", scoring_script="yolo-score.py"
    ),
    instance_type="Standard_NC4as_T4_v3",
    instance_count=2,
    # instance_type="Standard_NC24ads_A100_v4",
    # instance_count=3,
    egress_public_network_access='disabled',
    request_settings=OnlineRequestSettings(request_timeout_ms=180000, max_concurrent_requests_per_instance=3),
    environment_variables={'WORKER_COUNT': 3, 'STORAGE_CONN_STR':os.environ['STORAGE_CONN_STR']}
)
 
yolo_deployment = ml_client.online_deployments.begin_create_or_update(blue_deployment).result()
 
endpoint.traffic = {blue_deployment.name: 100}
ml_client.begin_create_or_update(endpoint).result()
 
import urllib.request
import json
import os
import ssl
 
def allowSelfSignedHttps(allowed):
    # bypass the server certificate verification on client side
    if allowed and not os.environ.get('PYTHONHTTPSVERIFY', '') and getattr(ssl, '_create_unverified_context', None):
        ssl._create_default_https_context = ssl._create_unverified_context
 
def yolo_predict(data):
    allowSelfSignedHttps(True) # this line is needed if you use self-signed certificate in your scoring service.
 
    # Request data goes here
    # The example below assumes JSON formatting which may be updated
    # depending on the format your endpoint expects.
    # More information can be found here:
    # https://docs.microsoft.com/azure/machine-learning/how-to-deploy-advanced-entry-script
 
 
    body = str.encode(json.dumps(data))
 
    url = 'https://corrections-a15-yolo-prod.uksouth.inference.ml.azure.com/score'
    # Replace this with the primary/secondary key, AMLToken, or Microsoft Entra ID token for the endpoint
    api_key = 'YeAv55NEJlMQ80ABFOc4PdyhkOXMe1S8'
    if not api_key:
        raise Exception("A key should be provided to invoke the endpoint")
 
    # The azureml-model-deployment header will force the request to go to a specific deployment.
    # Remove this header to have the request observe the endpoint traffic rules
    headers = {'Content-Type':'application/json', 'Authorization':('Bearer '+ api_key), 'azureml-model-deployment': 'blue' }
 
    req = urllib.request.Request(url, body, headers)
 
    try:
        response = urllib.request.urlopen(req)
 
        result = response.read()
        print(result)
        return result
    except urllib.error.HTTPError as error:
        print("The request failed with status code: " + str(error.code))
 
        # Print the headers - they include the requert ID and the timestamp, which are useful for debugging the failure
        print(error.info())
        print(error.read().decode("utf8", 'ignore'))
        return "error"
Entry scripts for advanced scenarios - Azure Machine Learning | Microsoft Learn
See how to write Azure Machine Learning entry scripts for advanced scenarios like schema generation, accepting raw data, and loading registered models.
 
from io import BytesIO
import base64
img_file = '100938486_ITPR_2DELM2_MC_03.png'
 
image = Image.open(f'./{img_file}')
# image = Image.open(f"./pred1.png")
 
buffered = BytesIO()
image.save(buffered, format='PNG')
img_str = base64.b64encode(buffered.getvalue()).decode('utf-8')
 
input = {
    "input_data":
    {
        "inputs": {
            "threshold":0.2,
            "image": img_str,
            "doc_type": 'image'
            }
       
    }
}
 
k = yolo_predict(input)
 
y=json.loads(k)
 
y['boxes']
 