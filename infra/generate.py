"""Generate a plain CloudFormation template; run from any directory."""
import json
from pathlib import Path
R={}
def ref(x): return {"Ref":x}
def get(x,a): return {"Fn::GetAtt":[x,a]}
def sub(s): return {"Fn::Sub":s}
def resource(name,t,props,**extra):
    R[name]={"Type":t,"Properties":props,**extra}
    return ref(name)
def arn(s): return sub(s)
def statement(actions,resources,condition=None):
    x={"Effect":"Allow","Action":actions,"Resource":resources}
    if condition: x["Condition"]=condition
    return x
def role(name,permissions):
    return resource(name,"AWS::IAM::Role",{
        "AssumeRolePolicyDocument":{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]},
        "Policies":[{"PolicyName":"CloudChatScopedAccess","PolicyDocument":{"Version":"2012-10-17","Statement":permissions}}]})
def lambda_fn(name,handler,role_name,env,timeout=15):
    resource(name+"Logs","AWS::Logs::LogGroup",{"LogGroupName":sub("/aws/lambda/${AWS::StackName}-"+name.lower()),"RetentionInDays":7})
    return resource(name,"AWS::Lambda::Function",{
        "FunctionName":sub("${AWS::StackName}-"+name.lower()),"Runtime":"python3.12","Handler":handler,
        "Role":get(role_name,"Arn"),"Code":{"S3Bucket":ref("CodeBucket"),"S3Key":ref("CodeKey")},
        "MemorySize":256,"Timeout":timeout,"Environment":{"Variables":env}},DependsOn=[name+"Logs"])
def bucket(name,extra=None):
    props={"PublicAccessBlockConfiguration":{k:True for k in ["BlockPublicAcls","BlockPublicPolicy","IgnorePublicAcls","RestrictPublicBuckets"]},
           "BucketEncryption":{"ServerSideEncryptionConfiguration":[{"ServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]},
           "OwnershipControls":{"Rules":[{"ObjectOwnership":"BucketOwnerEnforced"}]}}
    props.update(extra or {})
    return resource(name,"AWS::S3::Bucket",props)
bucket("WebBucket")
resource("OAC","AWS::CloudFront::OriginAccessControl",{"OriginAccessControlConfig":{"Name":sub("${AWS::StackName}-oac"),"OriginAccessControlOriginType":"s3","SigningBehavior":"always","SigningProtocol":"sigv4"}})
resource("CDN","AWS::CloudFront::Distribution",{"DistributionConfig":{"Enabled":True,"DefaultRootObject":"index.html","PriceClass":"PriceClass_100","HttpVersion":"http2","Origins":[{"Id":"website","DomainName":get("WebBucket","RegionalDomainName"),"S3OriginConfig":{"OriginAccessIdentity":""},"OriginAccessControlId":ref("OAC")}],"DefaultCacheBehavior":{"TargetOriginId":"website","ViewerProtocolPolicy":"redirect-to-https","AllowedMethods":["GET","HEAD"],"CachedMethods":["GET","HEAD"],"CachePolicyId":"4135ea2d-6df8-44a3-9df3-4b5a84be39ad","Compress":True}}})
# CachingDisabled managed policy: keeps deployment config current.
resource("WebPolicy","AWS::S3::BucketPolicy",{"Bucket":ref("WebBucket"),"PolicyDocument":{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"cloudfront.amazonaws.com"},"Action":"s3:GetObject","Resource":sub("${WebBucket.Arn}/*"),"Condition":{"StringEquals":{"AWS:SourceArn":sub("arn:${AWS::Partition}:cloudfront::${AWS::AccountId}:distribution/${CDN}")}}}]}})
origin=sub("https://${CDN.DomainName}")
bucket("Files",{"CorsConfiguration":{"CorsRules":[{"AllowedOrigins":[origin],"AllowedMethods":["POST","GET","HEAD"],"AllowedHeaders":["*"],"MaxAge":300}]},"LifecycleConfiguration":{"Rules":[{"Id":"ExpireDemoFiles","Status":"Enabled","ExpirationInDays":30,"AbortIncompleteMultipartUpload":{"DaysAfterInitiation":1}}]}})
resource("FilesPolicy","AWS::S3::BucketPolicy",{"Bucket":ref("Files"),"PolicyDocument":{"Version":"2012-10-17","Statement":[{"Effect":"Deny","Principal":"*","Action":"s3:*","Resource":[get("Files","Arn"),sub("${Files.Arn}/*")],"Condition":{"Bool":{"aws:SecureTransport":"false"}}}]}})
resource("Data","AWS::DynamoDB::Table",{"BillingMode":"PAY_PER_REQUEST","AttributeDefinitions":[{"AttributeName":k,"AttributeType":"S"} for k in ["pk","sk","gpk","gsk"]],"KeySchema":[{"AttributeName":"pk","KeyType":"HASH"},{"AttributeName":"sk","KeyType":"RANGE"}],"GlobalSecondaryIndexes":[{"IndexName":"ByUser","KeySchema":[{"AttributeName":"gpk","KeyType":"HASH"},{"AttributeName":"gsk","KeyType":"RANGE"}],"Projection":{"ProjectionType":"ALL"}}],"TimeToLiveSpecification":{"AttributeName":"expires","Enabled":True}})
resource("Pool","AWS::Cognito::UserPool",{"UserPoolName":sub("${AWS::StackName}-users"),"UsernameAttributes":["email"],"AutoVerifiedAttributes":["email"],"Policies":{"PasswordPolicy":{"MinimumLength":8,"RequireUppercase":True,"RequireLowercase":True,"RequireNumbers":True,"RequireSymbols":True}},"AccountRecoverySetting":{"RecoveryMechanisms":[{"Name":"verified_email","Priority":1}]},"UserPoolTier":"LITE"})
resource("Client","AWS::Cognito::UserPoolClient",{"UserPoolId":ref("Pool"),"ClientName":"cloudchat-web","GenerateSecret":False,"ExplicitAuthFlows":["ALLOW_USER_PASSWORD_AUTH","ALLOW_REFRESH_TOKEN_AUTH"],"PreventUserExistenceErrors":"ENABLED","AccessTokenValidity":1,"IdTokenValidity":1,"TokenValidityUnits":{"AccessToken":"hours","IdToken":"hours"},"EnableTokenRevocation":True})
resource("HttpApi","AWS::ApiGatewayV2::Api",{"Name":sub("${AWS::StackName}-http"),"ProtocolType":"HTTP","CorsConfiguration":{"AllowOrigins":[origin],"AllowMethods":["GET","POST","OPTIONS"],"AllowHeaders":["authorization","content-type"],"MaxAge":300}})
resource("Socket","AWS::ApiGatewayV2::Api",{"Name":sub("${AWS::StackName}-socket"),"ProtocolType":"WEBSOCKET","RouteSelectionExpression":"$request.body.action"})
logs=lambda n: statement(["logs:CreateLogStream","logs:PutLogEvents"],[sub("arn:${AWS::Partition}:logs:${AWS::Region}:${AWS::AccountId}:log-group:/aws/lambda/${AWS::StackName}-"+n+":*")])
role("AppRole",[logs("app"),statement(["dynamodb:GetItem","dynamodb:PutItem","dynamodb:DeleteItem","dynamodb:UpdateItem","dynamodb:Query"],[get("Data","Arn"),sub("${Data.Arn}/index/ByUser")]),statement(["s3:PutObject","s3:GetObject"],[sub("${Files.Arn}/groups/*")]),statement(["execute-api:ManageConnections"],[sub("arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Socket}/prod/*/@connections/*")])])
role("AuthRole",[logs("auth"),statement(["dynamodb:DeleteItem"],[get("Data","Arn")],{"ForAllValues:StringLike":{"dynamodb:LeadingKeys":["TICKET#*"]}})])
lambda_fn("App","app.handler","AppRole",{"TABLE":ref("Data"),"FILES_BUCKET":ref("Files"),"WS_MANAGEMENT":sub("https://${Socket}.execute-api.${AWS::Region}.${AWS::URLSuffix}/prod")},29)
lambda_fn("Auth","authorizer.handler","AuthRole",{"TABLE":ref("Data")})
resource("Jwt","AWS::ApiGatewayV2::Authorizer",{"ApiId":ref("HttpApi"),"Name":"CognitoJWT","AuthorizerType":"JWT","IdentitySource":["$request.header.Authorization"],"JwtConfiguration":{"Audience":[ref("Client")],"Issuer":sub("https://cognito-idp.${AWS::Region}.${AWS::URLSuffix}/${Pool}")}})
resource("SocketAuth","AWS::ApiGatewayV2::Authorizer",{"ApiId":ref("Socket"),"Name":"OneTimeTicket","AuthorizerType":"REQUEST","IdentitySource":["route.request.querystring.ticket"],"AuthorizerUri":sub("arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${Auth.Arn}/invocations")})
def permission(name,fun,source):
    resource(name,"AWS::Lambda::Permission",{"Action":"lambda:InvokeFunction","FunctionName":ref(fun),"Principal":"apigateway.amazonaws.com","SourceArn":sub(source)})
permission("AuthPermission","Auth","arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Socket}/authorizers/*")
permission("HttpPermission","App","arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${HttpApi}/*/*")
permission("SocketPermission","App","arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Socket}/*/*")
resource("HttpIntegration","AWS::ApiGatewayV2::Integration",{"ApiId":ref("HttpApi"),"IntegrationType":"AWS_PROXY","IntegrationUri":get("App","Arn"),"PayloadFormatVersion":"2.0"})
http_routes=[]
for i,route in enumerate(["GET /profile","POST /profile","POST /ticket","GET /groups","POST /groups","POST /join","GET /groups/{gid}/history","POST /groups/{gid}/upload","GET /groups/{gid}/download/{fid}"]):
    name="HttpRoute"+str(i)
    http_routes.append(name)
    resource(name,"AWS::ApiGatewayV2::Route",{"ApiId":ref("HttpApi"),"RouteKey":route,"AuthorizationType":"JWT","AuthorizerId":ref("Jwt"),"Target":sub("integrations/${HttpIntegration}")})
resource("HttpStage","AWS::ApiGatewayV2::Stage",{"ApiId":ref("HttpApi"),"StageName":"$default","AutoDeploy":True,"DefaultRouteSettings":{"ThrottlingBurstLimit":200,"ThrottlingRateLimit":100}},DependsOn=http_routes+["HttpPermission"])
resource("SocketIntegration","AWS::ApiGatewayV2::Integration",{"ApiId":ref("Socket"),"IntegrationType":"AWS_PROXY","IntegrationMethod":"POST","IntegrationUri":sub("arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${App.Arn}/invocations")})
routes=[]
for name,route in [("Connect","$connect"),("Disconnect","$disconnect"),("Send","send"),("Read","read"),("Default","$default")]:
    props={"ApiId":ref("Socket"),"RouteKey":route,"Target":sub("integrations/${SocketIntegration}"),"AuthorizationType":"CUSTOM" if name=="Connect" else "NONE"}
    if name=="Connect": props["AuthorizerId"]=ref("SocketAuth")
    routes.append("Route"+name)
    resource("Route"+name,"AWS::ApiGatewayV2::Route",props)
resource("SocketStage","AWS::ApiGatewayV2::Stage",{"ApiId":ref("Socket"),"StageName":"prod","AutoDeploy":True,"DefaultRouteSettings":{"ThrottlingBurstLimit":200,"ThrottlingRateLimit":100}},DependsOn=routes+["SocketPermission","AuthPermission"])
resource("Alerts","AWS::SNS::Topic",{"Subscription":[{"Protocol":"email","Endpoint":ref("AlertEmail")}]})
resource("Alarm","AWS::CloudWatch::Alarm",{"AlarmName":sub("${AWS::StackName}-lambda-errors"),"AlarmDescription":"Lambda errors: check the application logs","Namespace":"AWS/Lambda","MetricName":"Errors","Dimensions":[{"Name":"FunctionName","Value":ref("App")}],"Statistic":"Sum","Period":60,"EvaluationPeriods":1,"Threshold":1,"ComparisonOperator":"GreaterThanOrEqualToThreshold","TreatMissingData":"notBreaching","AlarmActions":[ref("Alerts")]})
widgets=[]
for i,(title,ns,metric,dim,val,stat) in enumerate([
    ("Lambda invocations","AWS/Lambda","Invocations","FunctionName",ref("App"),"Sum"),
    ("Lambda errors","AWS/Lambda","Errors","FunctionName",ref("App"),"Sum"),
    ("Lambda duration (ms)","AWS/Lambda","Duration","FunctionName",ref("App"),"p95"),
    ("Concurrent executions","AWS/Lambda","ConcurrentExecutions","FunctionName",ref("App"),"Maximum"),
    ("WebSocket messages","AWS/ApiGateway","MessageCount","ApiId",ref("Socket"),"Sum"),
    ("WebSocket connections","AWS/ApiGateway","ConnectCount","ApiId",ref("Socket"),"Sum")]):
    widgets.append({"type":"metric","x":(i%2)*12,"y":(i//2)*6,"width":12,"height":6,"properties":{"title":title,"view":"timeSeries","region":ref("AWS::Region"),"metrics":[[ns,metric,dim,val,"Stage","prod"]] if ns=="AWS/ApiGateway" else [[ns,metric,dim,val]],"period":60,"stat":stat}})
resource("Dashboard","AWS::CloudWatch::Dashboard",{"DashboardName":sub("${AWS::StackName}-monitoring"),"DashboardBody":{"Fn::ToJsonString":{"widgets":widgets}}})
output={"AWSTemplateFormatVersion":"2010-09-09","Transform":"AWS::LanguageExtensions","Description":"CloudChat: serverless real-time group messaging for SET 472","Parameters":{"CodeBucket":{"Type":"String"},"CodeKey":{"Type":"String"},"AlertEmail":{"Type":"String"}},"Resources":R,
"Outputs":{k:{"Value":v} for k,v in {"WebUrl":origin,"WebBucket":ref("WebBucket"),"FilesBucket":ref("Files"),"HttpUrl":get("HttpApi","ApiEndpoint"),"SocketUrl":sub("wss://${Socket}.execute-api.${AWS::Region}.${AWS::URLSuffix}/prod"),"CognitoClientId":ref("Client"),"PoolId":ref("Pool"),"DistributionId":ref("CDN"),"Region":ref("AWS::Region"),"AlarmName":ref("Alarm"),"DashboardName":ref("Dashboard")}.items()}}
Path(__file__).with_name("template.json").write_text(json.dumps(output,indent=2)+"\n")
