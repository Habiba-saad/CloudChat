// Node.js >= 22. Run only against your own deployed CloudChat stack.
// Simulates multiple sessions using one verified, dedicated test account.
import fs from "node:fs";
const config=JSON.parse(fs.readFileSync("deployment-outputs.json","utf8"));
const outputs=Object.fromEntries(config.map(x=>[x.OutputKey,x.OutputValue]));
const [email, sizeArg="10"]=process.argv.slice(2),password=process.env.CHAT_TEST_PASSWORD;
const n=Number(sizeArg);
if(!email||!password||!Number.isInteger(n)||n<1||n>100)throw Error("Usage: CHAT_TEST_PASSWORD set securely; node scripts/load-test.mjs EMAIL 10 (1–100 sessions)");
const response=await fetch("https://cognito-idp."+outputs.Region+".amazonaws.com/",{method:"POST",headers:{"Content-Type":"application/x-amz-json-1.1","X-Amz-Target":"AWSCognitoIdentityProviderService.InitiateAuth"},body:JSON.stringify({ClientId:outputs.CognitoClientId,AuthFlow:"USER_PASSWORD_AUTH",AuthParameters:{USERNAME:email,PASSWORD:password}})});
const auth=await response.json();if(!auth.AuthenticationResult)throw Error(auth.message||"Login failed");
const token=auth.AuthenticationResult.AccessToken;
async function api(path,data){const r=await fetch(outputs.HttpUrl+path,{method:"POST",headers:{"Authorization":"Bearer "+token,"Content-Type":"application/json"},body:JSON.stringify(data)});const b=await r.json();if(!r.ok)throw Error(b.error||b.message);return b}
const runId=Date.now(),g=await api("/groups",{name:"Load test "+runId}),sockets=[],latencies=[],seen=new Set(),sendTimes=new Map();let errors=0;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function connect(i){
 try{
 const {ticket}=await api("/ticket",{});
 const socket=new WebSocket(outputs.SocketUrl+"?ticket="+encodeURIComponent(ticket));sockets.push(socket);
 await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error("Connect timeout")),10000);socket.addEventListener("open",()=>{clearTimeout(timer);resolve()},{once:true});socket.addEventListener("error",()=>{clearTimeout(timer);reject(Error("Socket error"))},{once:true})});
 socket.addEventListener("message",e=>{try{const body=JSON.parse(e.data);if(body.type==="error"){errors++;return}const text=body.message?.text;if(sendTimes.has(text)&&!seen.has(i+":"+text)){seen.add(i+":"+text);latencies.push(Date.now()-sendTimes.get(text));}}catch{errors++}});
 return socket;
 }catch(e){errors++;console.error("Connect",i,e.message);return null;}
}
const started=new Date().toISOString();
try{
 for(let i=0;i<n;i+=10){await Promise.all(Array.from({length:Math.min(10,n-i)},(_,j)=>connect(i+j)));await sleep(250);}
 const active=sockets.filter(s=>s.readyState===WebSocket.OPEN);
 await sleep(3000); // allow the DynamoDB user-connection index to converge
 const sentCount=Math.min(5,active.length);
 for(let i=0;i<sentCount;i++){const text="load-"+runId+"-"+i;sendTimes.set(text,Date.now());active[i].send(JSON.stringify({action:"send",groupId:g.id,text}));}
 const expected=sentCount*active.length,deadline=Date.now()+15000;
 while(latencies.length<expected&&Date.now()<deadline)await sleep(250);
 latencies.sort((a,b)=>a-b);
 const percentile=p=>latencies.length?latencies[Math.ceil(latencies.length*p)-1]:null;
 const result={started,finished:new Date().toISOString(),requestedConcurrentSessions:n,connected:active.length,sendCount:sentCount,expectedDeliveries:expected,receivedDeliveries:latencies.length,deliveryRatePercent:expected?100*latencies.length/expected:0,p50Ms:percentile(.5),p95Ms:percentile(.95),maxMs:latencies.at(-1)??null,errors,passed:active.length===n&&latencies.length===expected&&errors===0,method:"One authenticated test account with multiple independent WebSocket sessions. Five concurrent sends, expected delivery to each session."};
 const file="load-results-"+n+"-"+runId+".json";fs.writeFileSync(file,JSON.stringify(result,null,2));console.log(result);console.log("Saved "+file);
 if(!result.passed)process.exitCode=1;
}finally{for(const socket of sockets)socket.close();}
