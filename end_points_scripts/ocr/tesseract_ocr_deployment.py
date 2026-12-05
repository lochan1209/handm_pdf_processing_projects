from azure.ai.ml import MLClient
from azure.identity import ClientSecretCredential, DefaultAzureCredential
import argparse
 
from azure.ai.ml.entities import (
    ManagedOnlineEndpoint,
    CodeConfiguration,
    Environment,
)
 
import string,random, os
 
def deployment(args):
    credential = ClientSecretCredential(tenant_id=args.tenant_id,
                                client_id=args.client_id,
                                client_secret=args.client_secret)
    ml_client = MLClient(
        credential=credential,
        subscription_id=args.subscription_id,  
        resource_group_name=args.resource_group,
        workspace_name=args.workspace_name,
    )
 
    #Environment creation 
    # custom_env_name = "ocr-online"
 
    # pipeline_job_env = Environment(
    #     name=custom_env_name,
    #     description="ocr online environment",
    #     conda_file=os.path.join('tesseract/', "custom_envs/ocr_online.yml"),
    #     image="mcr.microsoft.com/azureml/openmpi4.1.0-ubuntu20.04:latest",
    # )
    # pipeline_job_env = ml_client.environments.create_or_update(pipeline_job_env)
 
    # # define an online endpoint
    # endpoint = ManagedOnlineEndpoint(
    #     name=args.ocr_endpoint_name,
    #     description="tesseract ocr online endpoint pipeline",
    #     auth_mode="key",
    #     public_network_access="disabled"
    # )
    # endpoint = ml_client.online_endpoints.begin_create_or_update(endpoint).result()
 
    # Online endpoint deployment bundle 
    from azure.ai.ml.entities import ManagedOnlineDeployment, OnlineRequestSettings 
    deployment = ManagedOnlineDeployment(
        name="tesseract-ocr",
        endpoint_name=args.ocr_endpoint_name,
        environment=ml_client.environments.get(name="ocr-online-pipeline",label='latest'),
        code_configuration=CodeConfiguration(
            code=os.path.join('tesseract/', "scoring_scripts"), scoring_script="ocr_online.py"
        ),
        instance_type="Standard_DS3_v2",
        instance_count=2,
        egress_public_network_access="disabled",
        environment_variables={'STORAGE_CONN_STR':args.conn_str},
        request_settings = OnlineRequestSettings(request_timeout_ms=180000)
    )
 
    # Online endpoint deployment bundle trigger
    test_deployment = ml_client.online_deployments.begin_create_or_update(deployment).result()
 
 
if __name__=='__main__':
    parser  = argparse.ArgumentParser()
    parser.add_argument('--client_id')
    parser.add_argument('--client_secret')
    parser.add_argument('--conn_str')
    parser.add_argument('--tenant_id')
    parser.add_argument('--subscription_id')
    parser.add_argument('--resource_group')
    parser.add_argument('--workspace_name')
    parser.add_argument('--ocr_endpoint_name')
    args = parser.parse_args()
    deployment(args)
 
 