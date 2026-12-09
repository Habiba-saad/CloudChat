"""Dependency-free offline Lambda contract tests with in-memory AWS test doubles."""
import importlib, json, os, sys, time, types, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
os.environ.update(TABLE="test",FILES_BUCKET="test",WS_MANAGEMENT="https://example.invalid")
class ClientError(Exception):
    def __init__(self,code): self.response={"Error":{"Code":code}}
class FakeTable:
    def __init__(self): self.items={}
    def get_item(self,Key,**kwargs): return {"Item":self.items.get((Key["pk"],Key["sk"]))}
    def put_item(self,Item,ConditionExpression=None):
        k=(Item["pk"],Item["sk"])
        if ConditionExpression and k in self.items: raise ClientError("ConditionalCheckFailedException")
        self.items[k]=dict(Item)
    def delete_item(self,Key,ConditionExpression=None,ExpressionAttributeValues=None,ReturnValues=None):
        k=(Key["pk"],Key["sk"]);item=self.items.get(k)
        if ConditionExpression and (not item or item["expires"]<=ExpressionAttributeValues[":now"]): raise ClientError("ConditionalCheckFailedException")
        self.items.pop(k,None)
        return {"Attributes":item}
    def query(self,ExpressionAttributeNames,ExpressionAttributeValues,ScanIndexForward,**kwargs):
        p,s=ExpressionAttributeNames["#p"],ExpressionAttributeNames["#s"]
        items=[i for i in self.items.values() if i.get(p)==ExpressionAttributeValues[":p"] and i.get(s,"").startswith(ExpressionAttributeValues[":s"])]
        return {"Items":sorted(items,key=lambda x:x[s],reverse=not ScanIndexForward)[:kwargs.get("Limit",len(items))]}
    def update_item(self,Key,UpdateExpression,ExpressionAttributeValues,ConditionExpression=None):
        item=self.items[(Key["pk"],Key["sk"])]
        if ConditionExpression and item["lastRead"]>=ExpressionAttributeValues[":m"]:raise ClientError("ConditionalCheckFailedException")
        k=UpdateExpression.split()[1];item[k]=next(iter(ExpressionAttributeValues.values()))
class FakeS3:
    objects={}
    def generate_presigned_post(self,bucket,key,**kwargs): return {"url":"https://example.invalid","fields":{"key":key}}
    def head_object(self,Bucket,Key):
        if Key not in self.objects: raise ClientError("404")
        return {"ContentLength":self.objects[Key]}
    def generate_presigned_url(self,*args,**kwargs): return "https://example.invalid/download"
class FakeWS:
    sent=[]
    def post_to_connection(self,ConnectionId,Data): self.sent.append((ConnectionId,json.loads(Data)))
    def delete_connection(self,**kwargs): pass
table=FakeTable();s3=FakeS3();ws=FakeWS()
boto=types.ModuleType("boto3");boto.resource=lambda *args:types.SimpleNamespace(Table=lambda _:table);boto.client=lambda svc,**kwargs: s3 if svc=="s3" else ws
botocore=types.ModuleType("botocore");exceptions=types.ModuleType("botocore.exceptions");exceptions.ClientError=ClientError
config=types.ModuleType("botocore.config");config.Config=lambda **kwargs:kwargs
sys.modules.update({"botocore.config":config,"boto3":boto,"botocore":botocore,"botocore.exceptions":exceptions})
app=importlib.import_module("app");auth=importlib.import_module("authorizer")
def http(uid,method,path,body=None,token_use="access"):
    e={"requestContext":{"authorizer":{"jwt":{"claims":{"sub":uid,"exp":str(int(time.time())+3600),"token_use":token_use}}},"http":{"method":method}},"rawPath":path,"body":json.dumps(body or {})}
    r=app.handler(e,None);return r["statusCode"],json.loads(r["body"])
def socket(cid,route,body=None,authorizer=None):
    return app.handler({"requestContext":{"connectionId":cid,"routeKey":route,"authorizer":authorizer or {}},"body":json.dumps(body or {})},None)
def connect(uid,cid):
    _,r=http(uid,"POST","/ticket")
    e={"methodArn":"arn:aws:execute-api:region:account:api/prod/$connect","queryStringParameters":{"ticket":r["ticket"]}}
    p=auth.handler(e,None)
    assert p["policyDocument"]["Statement"][0]["Effect"]=="Allow"
    assert socket(cid,"$connect",authorizer=p["context"])["statusCode"]==200
    return e
class CloudChatTests(unittest.TestCase):
    def setUp(self):
        table.items.clear();ws.sent.clear();s3.objects.clear()
        http("a","POST","/profile",{"name":"Alice"})
        http("b","POST","/profile",{"name":"Bob"})
        _,g=http("a","POST","/groups",{"name":"Team"})
        self.gid=g["id"]
    def test_group_and_history_authorization(self):
        self.assertEqual(http("b","GET",f"/groups/{self.gid}/history")[0],403)
        self.assertEqual(http("b","POST","/join",{"code":self.gid})[0],200)
        self.assertEqual(http("b","GET","/groups")[1]["groups"][0]["name"],"Team")
        self.assertEqual(http("b","GET",f"/groups/{self.gid}/history")[0],200)
    def test_ticket_single_use_and_expiry(self):
        ticket=connect("a","ca")
        self.assertEqual(auth.handler(ticket,None)["policyDocument"]["Statement"][0]["Effect"],"Deny")
        _,r=http("b","POST","/ticket")
        table.items[("TICKET#"+r["ticket"],"META")]["expires"]=0
        self.assertEqual(auth.handler({"methodArn":"arn","queryStringParameters":{"ticket":r["ticket"]}},None)["policyDocument"]["Statement"][0]["Effect"],"Deny")
    def test_message_and_read_receipt(self):
        http("b","POST","/join",{"code":self.gid});connect("a","ca");connect("b","cb")
        self.assertEqual(socket("ca","send",{"groupId":self.gid,"text":"Hello"})["statusCode"],200)
        deliveries=[x for x in ws.sent if x[1]["type"]=="message"]
        self.assertEqual({x[0] for x in deliveries},{"ca","cb"})
        mid=deliveries[0][1]["message"]["id"]
        self.assertEqual(socket("cb","read",{"groupId":self.gid,"messageId":mid})["statusCode"],200)
        self.assertEqual({c for c,p in ws.sent if p["type"]=="read"},{"ca","cb"})
        _,r=http("a","GET",f"/groups/{self.gid}/history")
        self.assertEqual(r["messages"][0]["text"],"Hello")
        self.assertEqual(next(m["lastRead"] for m in r["members"] if m["uid"]=="b"),mid)
        http("b","POST","/join",{"code":self.gid})
        self.assertEqual(table.items[("GROUP#"+self.gid,"MEMBER#b")]["lastRead"],mid)
    def test_reject_nonmember_and_spoof(self):
        connect("b","cb");self.assertEqual(socket("cb","send",{"groupId":self.gid,"text":"Forbidden","sender":"a"})["statusCode"],403)
        self.assertTrue(any(p["type"]=="error" for _,p in ws.sent))
        self.assertEqual(http("a","GET","/groups",token_use="id")[0],401)
    def test_file_flow_and_limit(self):
        connect("a","ca");http("b","POST","/join",{"code":self.gid})
        self.assertEqual(http("a","POST",f"/groups/{self.gid}/upload",{"name":"bad","size":100000000})[0],400)
        status,r=http("a","POST",f"/groups/{self.gid}/upload",{"name":"notes.pdf","size":12})
        self.assertEqual(status,200)
        fid=r["fileId"];s3.objects[r["upload"]["fields"]["key"]]=12
        self.assertEqual(http("b","GET",f"/groups/{self.gid}/download/{fid}")[0],404)
        self.assertEqual(socket("ca","send",{"groupId":self.gid,"fileId":fid})["statusCode"],200)
        self.assertEqual(http("b","GET",f"/groups/{self.gid}/download/{fid}")[0],200)
        self.assertEqual(http("c","GET",f"/groups/{self.gid}/download/{fid}")[0],403)
    def test_disconnect_and_validation(self):
        connect("a","ca")
        self.assertEqual(socket("ca","send",{"groupId":self.gid,"text":""})["statusCode"],400)
        self.assertEqual(socket("ca","$disconnect")["statusCode"],200)
        self.assertIsNone(app.get("CONN#ca"))
    def test_template_references(self):
        t=json.loads((Path(__file__).resolve().parents[1]/"infra/template.json").read_text())
        self.assertGreater(len(t["Resources"]),30)
        self.assertEqual(t["Resources"]["Socket"]["Properties"]["ProtocolType"],"WEBSOCKET")
        self.assertEqual(t["Resources"]["RouteConnect"]["Properties"]["AuthorizationType"],"CUSTOM")
        self.assertEqual(t["Resources"]["Data"]["Properties"]["BillingMode"],"PAY_PER_REQUEST")
        self.assertTrue(t["Resources"]["Files"]["Properties"]["PublicAccessBlockConfiguration"]["BlockPublicAcls"])
if __name__=="__main__":unittest.main(verbosity=2)
