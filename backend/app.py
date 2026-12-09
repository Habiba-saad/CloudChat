"""CloudChat Lambda backend. Python 3.12, no third-party deployment dependencies."""
import json, os, time, uuid, re, logging
from datetime import datetime, timezone
from urllib.parse import quote
from botocore.config import Config
import boto3
from botocore.exceptions import ClientError

log = logging.getLogger()
log.setLevel(logging.INFO)
table = boto3.resource("dynamodb").Table(os.environ["TABLE"])
s3 = boto3.client("s3", config=Config(signature_version="s3v4"))
bucket = os.environ["FILES_BUCKET"]
ws = boto3.client("apigatewaymanagementapi", endpoint_url=os.environ["WS_MANAGEMENT"])
MAX_FILE = 10 * 1024 * 1024

class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

def key(pk, sk="META"):
    return {"pk": pk, "sk": sk}

def get(pk, sk="META"):
    return table.get_item(Key=key(pk, sk), ConsistentRead=True).get("Item")

def put(pk, sk, **fields):
    item = {**key(pk, sk), **fields}
    table.put_item(Item=item)
    return item

def query(pk, prefix, index=False, limit=None, reverse=False):
    p, s = ("gpk", "gsk") if index else ("pk", "sk")
    params = dict(KeyConditionExpression="#p = :p AND begins_with(#s, :s)",
                  ExpressionAttributeNames={"#p": p, "#s": s},
                  ExpressionAttributeValues={":p": pk, ":s": prefix},
                  ScanIndexForward=not reverse)
    if index:
        params["IndexName"] = "ByUser"
    else:
        params["ConsistentRead"] = True
    items = []
    while True:
        if limit:
            params["Limit"] = limit - len(items)
        r = table.query(**params)
        items.extend(r["Items"])
        if not r.get("LastEvaluatedKey") or (limit and len(items) >= limit):
            return items
        params["ExclusiveStartKey"] = r["LastEvaluatedKey"]

def valid_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
        raise Problem("Invalid ID")
    return value

def text_field(value, maxlen):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maxlen:
        raise Problem(f"Enter between 1 and {maxlen} characters")
    return value.strip()

def membership(gid, uid):
    gid = valid_id(gid)
    item = get("GROUP#" + gid, "MEMBER#" + uid)
    if not item:
        raise Problem("You are not a member of this group", 403)
    return item

def user_name(uid):
    return (get("USER#" + uid) or {}).get("name", "Member")

def group_summary(g):
    return {k:g[k] for k in ("id", "name", "owner", "createdAt")}

def public_message(m):
    return {k:m[k] for k in ("id","groupId","sender","senderName","text","createdAt","file") if k in m}

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def send_to(cid, event):
    try:
        ws.post_to_connection(ConnectionId=cid, Data=json.dumps(event, default=str).encode())
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("GoneException", "410"):
            table.delete_item(Key=key("CONN#" + cid))
        else:
            log.warning("WebSocket delivery failed: %s", exc.response["Error"]["Code"])
            raise

def broadcast(gid, event, origin_cid=None):
    delivered=set()
    for member in query("GROUP#" + gid, "MEMBER#"):
        uid = member["userId"]
        for conn in query("USER#" + uid, "CONN#", index=True):
            if int(conn["expires"]) > time.time():
                delivered.add(conn["connectionId"])
                send_to(conn["connectionId"], event)
    if origin_cid and origin_cid not in delivered:
        send_to(origin_cid,event)

def join(gid, uid):
    group = get("GROUP#" + valid_id(gid))
    if not group:
        raise Problem("Group not found. Check the invite code.", 404)
    # Joining an existing group again must not erase its read receipt.
    try:
        table.put_item(Item={**key("GROUP#" + gid,"MEMBER#" + uid), "userId":uid,
            "gpk":"USER#" + uid, "gsk":"GROUP#" + gid, "lastRead":""},
            ConditionExpression="attribute_not_exists(pk)")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return group_summary(group)

def response(data=None, status=200):
    return {"statusCode":status, "headers":{"content-type":"application/json"},
            "body":json.dumps(data or {}, default=str)}

def http(event):
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    if claims.get("token_use") != "access":
        raise Problem("Access token required", 401)
    uid = claims["sub"]
    method = event["requestContext"]["http"]["method"]
    path = event["rawPath"].strip("/").split("/")
    body = json.loads(event.get("body") or "{}")
    if method == "POST" and path == ["profile"]:
        name = text_field(body.get("name"), 40)
        put("USER#" + uid, "META", name=name)
        return response({"uid":uid,"name":name})
    if method == "GET" and path == ["profile"]:
        return response({"uid":uid,"name":user_name(uid)})
    if method == "POST" and path == ["ticket"]:
        token = uuid.uuid4().hex + uuid.uuid4().hex
        expires = min(int(claims["exp"]), int(time.time()) + 60)
        put("TICKET#" + token,"META", userId=uid, expires=expires, sessionExpiry=int(claims["exp"]))
        return response({"ticket":token})
    if path == ["groups"]:
        if method == "GET":
            groups = []
            for item in query("USER#" + uid,"GROUP#",index=True):
                g = get("GROUP#" + item["gsk"][6:])
                if g: groups.append(group_summary(g))
            return response({"groups":groups})
        if method == "POST":
            gid = uuid.uuid4().hex
            g = put("GROUP#" + gid,"META",id=gid,name=text_field(body.get("name"),60),owner=uid,createdAt=now())
            join(gid,uid)
            return response(group_summary(g),201)
    if method == "POST" and path == ["join"]:
        return response(join(body.get("code"),uid))
    if len(path)>=3 and path[0]=="groups":
        gid = valid_id(path[1])
        membership(gid,uid)
        gp = "GROUP#" + gid
        if method=="GET" and path[2]=="history":
            messages = [public_message(m) for m in reversed(query(gp,"MSG#",limit=100,reverse=True))]
            members = [{"uid":m["userId"],"name":user_name(m["userId"]),"lastRead":m.get("lastRead","")} for m in query(gp,"MEMBER#")]
            return response({"messages":messages,"members":members})
        if method=="POST" and path[2]=="upload":
            filename = text_field(body.get("name"),180)
            size = body.get("size")
            if type(size) is not int or not 1 <= size <= MAX_FILE:
                raise Problem("File size must be between 1 byte and 10 MB")
            fid = uuid.uuid4().hex
            object_key = f"groups/{gid}/{fid}"
            put(gp,"FILE#" + fid, owner=uid, name=filename, size=size, objectKey=object_key)
            post = s3.generate_presigned_post(bucket,object_key,
                Fields={"Content-Type":"application/octet-stream"},
                Conditions=[{"Content-Type":"application/octet-stream"},["content-length-range",size,size]],ExpiresIn=300)
            return response({"fileId":fid,"upload":post})
        if method=="GET" and path[2]=="download" and len(path)==4:
            f = get(gp,"FILE#" + valid_id(path[3]))
            if not f or not f.get("attached"):
                raise Problem("File not found",404)
            return response({"url":s3.generate_presigned_url("get_object",
                Params={"Bucket":bucket,"Key":f["objectKey"],"ResponseContentDisposition":"attachment; filename*=UTF-8''" + quote(f["name"], safe=""),
                        "ResponseContentType":"application/octet-stream"},ExpiresIn=300)})
    raise Problem("Route not found",404)

def websocket(event):
    ctx=event["requestContext"]
    cid=ctx["connectionId"]
    route=ctx["routeKey"]
    if route=="$connect":
        auth=ctx.get("authorizer",{})
        uid=auth.get("userId") or auth.get("principalId")
        expiry=int(auth.get("sessionExpiry",0))
        if not uid or expiry<=time.time(): return response({},401)
        put("CONN#"+cid,"META",connectionId=cid,userId=uid,expires=expiry,
            gpk="USER#"+uid,gsk="CONN#"+cid)
        return response()
    if route=="$disconnect":
        table.delete_item(Key=key("CONN#"+cid))
        return response()
    conn=get("CONN#"+cid)
    if not conn or int(conn["expires"]) <= time.time():
        try: ws.delete_connection(ConnectionId=cid)
        except ClientError: pass
        return response({},401)
    uid=conn["userId"]
    body=json.loads(event.get("body") or "{}")
    gid=valid_id(body.get("groupId"))
    membership(gid,uid)
    gp="GROUP#"+gid
    if route=="send":
        content=body.get("text","")
        if not isinstance(content,str) or len(content)>2000:
            raise Problem("Message must be at most 2000 characters")
        content=content.strip()
        fields={}
        if body.get("fileId"):
            fid=valid_id(body["fileId"])
            f=get(gp,"FILE#"+fid)
            if not f or f["owner"]!=uid:
                raise Problem("Attachment is not yours",403)
            try: meta=s3.head_object(Bucket=bucket,Key=f["objectKey"])
            except ClientError: raise Problem("Upload the file first")
            if meta["ContentLength"] != int(f["size"]): raise Problem("Wrong file size")
            fields["file"]={"id":fid,"name":f["name"],"size":int(f["size"])}
            table.update_item(Key=key(gp,"FILE#"+fid),UpdateExpression="SET attached = :yes",
                              ExpressionAttributeValues={":yes":True})
        if not content and not fields: raise Problem("Empty message")
        stamp=now()
        mid="MSG#"+stamp+"#"+uuid.uuid4().hex
        msg=put(gp,mid,id=mid,groupId=gid,sender=uid,senderName=user_name(uid),
                text=content,createdAt=stamp,**fields)
        broadcast(gid,{"type":"message","message":public_message(msg)},cid)
    elif route=="read":
        mid=body.get("messageId")
        if not isinstance(mid,str) or not mid.startswith("MSG#") or not get(gp,mid):
            raise Problem("Message not found",404)
        try:
            table.update_item(Key=key(gp,"MEMBER#"+uid),
                UpdateExpression="SET lastRead = :m",ConditionExpression="attribute_exists(pk) AND lastRead < :m",
                ExpressionAttributeValues={":m":mid})
        except ClientError as e:
            if e.response["Error"]["Code"]=="ConditionalCheckFailedException": return response()
            raise
        broadcast(gid,{"type":"read","groupId":gid,"uid":uid,"messageId":mid},cid)
    else: raise Problem("Unknown action")
    return response()

def handler(event, context):
    is_ws="routeKey" in event.get("requestContext",{}) and event["requestContext"].get("connectionId")
    try:
        return websocket(event) if is_ws else http(event)
    except (Problem, ValueError, TypeError) as exc:
        msg=str(exc) if isinstance(exc,Problem) else "Invalid request"
        if is_ws and event["requestContext"]["routeKey"] not in ("$connect","$disconnect"):
            send_to(event["requestContext"]["connectionId"],{"type":"error","message":msg})
        return response({"error":msg},getattr(exc,"status",400))
    except Exception:
        log.exception("Unexpected application error")
        if is_ws and event["requestContext"]["routeKey"] not in ("$connect","$disconnect"):
            try: send_to(event["requestContext"]["connectionId"],{"type":"error","message":"Server error. Try again."})
            except Exception: pass
        raise
