"""Consume an opaque, single-use ticket at WebSocket connect time."""
import os,time,re
import boto3
from botocore.exceptions import ClientError
table=boto3.resource("dynamodb").Table(os.environ["TABLE"])

def handler(event,context):
    token=(event.get("queryStringParameters") or {}).get("ticket","")
    def policy(effect, uid="anonymous", expiry=0):
        return {"principalId":uid,"policyDocument":{"Version":"2012-10-17","Statement":[
            {"Action":"execute-api:Invoke","Effect":effect,"Resource":event["methodArn"]}]},
            "context":{"userId":uid,"sessionExpiry":str(expiry)}}
    if not re.fullmatch(r"[0-9a-f]{64}",token): return policy("Deny")
    try:
        item=table.delete_item(Key={"pk":"TICKET#"+token,"sk":"META"},
            ConditionExpression="expires > :now",ExpressionAttributeValues={":now":int(time.time())},
            ReturnValues="ALL_OLD").get("Attributes")
    except ClientError as exc:
        if exc.response["Error"]["Code"]=="ConditionalCheckFailedException": return policy("Deny")
        raise
    if not item: return policy("Deny")
    return policy("Allow",item["userId"],int(item["sessionExpiry"]))
