"use strict";
const $=id=>document.getElementById(id), cfg=window.CLOUDCHAT_CONFIG;
const state={tokens:null,uid:null,name:"",groups:[],group:null,messages:[],members:[],socket:null,ready:false,file:null,mode:"signin",epoch:0,retry:null};
const show=(id,visible)=>$(id).hidden=!visible;
const err=(id,e)=>$(id).textContent=e?.message||String(e||"");
const el=(tag,cls,text)=>{const node=document.createElement(tag);if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node;};
const authCall=async(action,payload)=>{
 if(!cfg.clientId)throw Error("This site has not been deployed yet. Follow README.md to connect AWS.");
 const r=await fetch("https://cognito-idp."+cfg.region+".amazonaws.com/",{method:"POST",headers:{"Content-Type":"application/x-amz-json-1.1","X-Amz-Target":"AWSCognitoIdentityProviderService."+action},body:JSON.stringify(payload)});
 const data=await r.json();if(!r.ok)throw Error(data.message||data.Message||data.__type||"Authentication failed");return data;
};
const api=async(path,method="GET",data)=>{
 const r=await fetch(cfg.httpUrl+path,{method,headers:{"Authorization":"Bearer "+state.tokens.AccessToken,"Content-Type":"application/json"},...(data?{body:JSON.stringify(data)}:{})});
 const body=await r.json();if(!r.ok)throw Error(body.error||body.message||"Request failed");return body;
};
function switchAuth(mode){
 state.mode=mode; const titles={signin:"Welcome back",signup:"Create your account",verify:"Verify your email",forgot:"Reset your password",reset:"Enter your new password"};
 $("authTitle").textContent=titles[mode];$("authSubtitle").textContent=mode==="signup"?"Use 8+ characters including upper/lowercase, a number and a symbol.":mode==="verify"||mode==="reset"?"Check your email for a verification code.":"Sign in to your CloudChat account.";
 const needsPassword=["signin","signup","reset"].includes(mode),needsCode=["verify","reset"].includes(mode);
 show("passwordLabel",needsPassword);$("password").required=needsPassword;
 show("codeLabel",needsCode);$("code").required=needsCode;
 $("authSubmit").textContent={signin:"Sign in",signup:"Register",verify:"Verify",forgot:"Send reset code",reset:"Reset password"}[mode];$("authSwitch").textContent=mode==="signin"?"Create an account":"Back to sign in";err("authError","");
}
$("authSwitch").onclick=()=>switchAuth(state.mode==="signin"?"signup":"signin");
$("verifySwitch").onclick=()=>switchAuth("verify");$("forgotSwitch").onclick=()=>switchAuth("forgot");
$("authForm").onsubmit=async e=>{
 e.preventDefault();err("authError","");$("authSubmit").disabled=true;
 const email=$("email").value.trim(),pass=$("password").value,code=$("code").value.trim(),ClientId=cfg.clientId;
 try{
 if(state.mode==="signup"){await authCall("SignUp",{ClientId,Username:email,Password:pass,UserAttributes:[{Name:"email",Value:email}]});switchAuth("verify");err("authError","Verification code sent. Check your email.");}
 else if(state.mode==="verify"){await authCall("ConfirmSignUp",{ClientId,Username:email,ConfirmationCode:code});switchAuth("signin");err("authError","Verified! Sign in now.");}
 else if(state.mode==="forgot"){await authCall("ForgotPassword",{ClientId,Username:email});switchAuth("reset");}
 else if(state.mode==="reset"){await authCall("ConfirmForgotPassword",{ClientId,Username:email,ConfirmationCode:code,Password:pass});switchAuth("signin");err("authError","Password changed. Sign in.");}
 else{const r=await authCall("InitiateAuth",{ClientId,AuthFlow:"USER_PASSWORD_AUTH",AuthParameters:{USERNAME:email,PASSWORD:pass}});if(!r.AuthenticationResult)throw Error("Unexpected login challenge. Finish account verification.");state.tokens=r.AuthenticationResult;$("password").value="";await enter();}
 }catch(e){err("authError",e)}finally{$("authSubmit").disabled=false}
};
function setConnected(ready,label){state.ready=ready;$("connection").textContent=label;$("connection").classList.toggle("live",ready);controls();}
function controls(){for(const id of ["attach","messageInput","send"])$(id).disabled=!state.group||!state.ready;}
async function enter(){
 const p=await api("/profile");state.uid=p.uid;state.name=p.name;
 $("identity").textContent=state.name;show("auth",false);show("workspace",true);
 await refreshGroups();connect();
 if(p.name==="Member")ask("Your display name","Choose a name other members can see.","Display name",40,async value=>{await api("/profile","POST",{name:value});state.name=value;$("identity").textContent=value;});
}
function logout(){state.epoch++;clearTimeout(state.retry);if(state.socket)state.socket.close();state.tokens=null;state.uid=null;state.group=null;state.groups=[];state.messages=[];state.members=[];state.file=null;$("identity").textContent="";show("auth",true);show("workspace",false);show("invite",false);$("groupTitle").textContent="Select a conversation";$("groupInfo").textContent="Create or join a group to get started.";$("memberList").textContent="";render();renderGroups();renderFile();switchAuth("signin");}
$("logout").onclick=logout;
async function connect(){
 const epoch=++state.epoch;setConnected(false,"Connecting…");
 try{
 const data=await api("/ticket","POST",{});if(epoch!==state.epoch||!state.tokens)return;
 const socket=new WebSocket(cfg.socketUrl+"?ticket="+encodeURIComponent(data.ticket));state.socket=socket;
 socket.onopen=()=>{if(epoch!==state.epoch)return;setConnected(true,"● Connected");if(state.group)loadHistory(state.group.id).catch(e=>err("chatError",e));};
 socket.onmessage=e=>{if(epoch!==state.epoch)return;try{const data=JSON.parse(e.data);if(data.type==="message"&&data.message.groupId===state.group?.id){merge([data.message]);render();markRead();}if(data.type==="read"&&data.groupId===state.group?.id){const member=state.members.find(m=>m.uid===data.uid);if(member&&data.messageId>member.lastRead){member.lastRead=data.messageId;render();}else if(!member)loadHistory(state.group.id).catch(()=>{});}if(data.type==="error")err("chatError",data.message);}catch(e){err("chatError",e)}};
 socket.onerror=()=>setConnected(false,"Connection error");
 socket.onclose=()=>{if(epoch!==state.epoch||!state.tokens)return;setConnected(false,"Reconnecting…");state.retry=setTimeout(connect,2500);};
 }catch(e){if(epoch!==state.epoch)return;setConnected(false,"Offline");err("chatError",e);if(/401|unauthorized|expired/i.test(e.message)){logout();err("authError","Session expired. Sign in again.");}else state.retry=setTimeout(connect,4000);}
}
function emit(action,data){if(!state.ready||state.socket?.readyState!==WebSocket.OPEN)throw Error("Not connected. Try again shortly.");state.socket.send(JSON.stringify({action,...data}));}
async function refreshGroups(){const data=await api("/groups");state.groups=data.groups;renderGroups();}
$("refreshGroups").onclick=()=>refreshGroups().catch(e=>err("chatError",e));
function renderGroups(){const list=$("groupList");list.replaceChildren();if(!state.groups.length)list.append(el("p","empty","No groups yet."));for(const g of state.groups){let b=el("button","group"+(g.id===state.group?.id?" active":""));b.append(el("span","group-icon","#"),el("span","group-name",g.name));b.onclick=()=>selectGroup(g);list.append(b);}}
function selectGroup(g){state.group=g;state.messages=[];state.members=[];state.file=null;renderFile();$("groupTitle").textContent=g.name;$("groupInfo").textContent="Group conversation";show("invite",true);renderGroups();render();controls();loadHistory(g.id).catch(e=>err("chatError",e));}
function merge(messages){const map=new Map(state.messages.map(m=>[m.id,m]));for(const m of messages)map.set(m.id,m);state.messages=[...map.values()].sort((a,b)=>a.id.localeCompare(b.id)).slice(-200);}
async function loadHistory(gid){const data=await api("/groups/"+gid+"/history");if(state.group?.id!==gid)return;merge(data.messages);for(const member of data.members){const old=state.members.find(m=>m.uid===member.uid);if(old&&old.lastRead>member.lastRead)member.lastRead=old.lastRead;}state.members=data.members;render();markRead();}
let lastMarked="";
function markRead(){if(document.hidden||!state.group||!state.ready)return;const m=state.messages.at(-1);if(m&&lastMarked!==m.id){try{emit("read",{groupId:state.group.id,messageId:m.id});lastMarked=m.id;}catch{}}}
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&state.group)loadHistory(state.group.id).catch(()=>{});});
function render(){
 const list=$("messages"),nearBottom=list.scrollHeight-list.scrollTop-list.clientHeight<100;list.replaceChildren();
 if(!state.messages.length)list.append(el("div","empty",state.group?"No messages yet. Say hello!":"Your conversations will appear here."));
 for(const m of state.messages){const mine=m.sender===state.uid,wrap=el("article","msg"+(mine?" mine":"")),bubble=el("div","bubble",m.text||"");wrap.append(el("span","meta",(mine?"You":m.senderName)+" · "+new Date(m.createdAt).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})));
 if(m.file){const b=el("button","download","📎 "+m.file.name+" · "+Math.ceil(m.file.size/1024)+" KB");b.onclick=async()=>{try{const data=await api("/groups/"+m.groupId+"/download/"+m.file.id);const a=document.createElement("a");a.href=data.url;a.rel="noopener noreferrer";a.click();}catch(e){err("chatError",e)}};bubble.append(b);}
 wrap.append(bubble);if(mine){const names=state.members.filter(x=>x.uid!==state.uid&&x.lastRead>=m.id).map(x=>x.name);wrap.append(el("span","receipt",names.length?"✓✓ Read by "+names.join(", "):"✓ Saved"));}list.append(wrap);}
 if(nearBottom||state.messages.length<3)list.scrollTop=list.scrollHeight;
 $("memberList").textContent=state.group?"Members: "+state.members.map(m=>m.name).join(", "):"";
 $("groupInfo").textContent=state.group?state.members.length+" member"+(state.members.length===1?"":"s"):"Create or join a group to get started.";
}
let modalCallback;
function ask(title,description,label,max,callback){$("modalTitle").textContent=title;$("modalDescription").textContent=description;$("modalLabel").firstChild.textContent=label;$("modalInput").value="";$("modalInput").maxLength=max;err("modalError","");modalCallback=callback;$("modal").showModal();}
$("modalCancel").onclick=()=>$("modal").close();$("modalForm").onsubmit=async e=>{e.preventDefault();const submit=$("modalForm").querySelector('[type="submit"]');submit.disabled=true;try{await modalCallback($("modalInput").value.trim());$("modal").close();}catch(e){err("modalError",e)}finally{submit.disabled=false}};
function addGroup(g){if(!state.groups.some(x=>x.id===g.id))state.groups.push(g);selectGroup(g);}
$("createGroup").onclick=()=>ask("Create a group","Share your invite code with your teammates.","Group name",60,async name=>addGroup(await api("/groups","POST",{name})));
$("joinGroup").onclick=()=>ask("Join a group","Paste the invite code given by a group member.","Invite code",100,async code=>addGroup(await api("/join","POST",{code})));
$("profile").onclick=()=>ask("Edit display name","This name appears alongside new messages.","Name",40,async name=>{await api("/profile","POST",{name});state.name=name;$("identity").textContent=name;});
$("invite").onclick=async()=>{try{await navigator.clipboard.writeText(state.group.id);$("invite").textContent="Copied!";setTimeout(()=>$("invite").textContent="Copy invite",1500);}catch{ask("Invite code","Copy the code from the field below.","Code",100,async()=>{});$("modalInput").value=state.group.id;$("modalInput").select();}};
$("attach").onclick=()=>$("file").click();$("file").onchange=()=>{const f=$("file").files[0];if(f&&f.size>0&&f.size<=10*1024*1024){state.file=f;renderFile();}else err("chatError","Choose a file from 1 byte to 10 MB.");$("file").value="";};
function renderFile(){const host=$("attachment");host.replaceChildren();show("attachment",!!state.file);if(state.file){host.append(el("span","",state.file.name));const b=el("button","","Remove");b.onclick=()=>{state.file=null;renderFile()};host.append(b);}}
$("messageForm").onsubmit=async e=>{e.preventDefault();err("chatError","");const text=$("messageInput").value.trim(),file=state.file,gid=state.group?.id;if(!text&&!file)return;$("send").disabled=true;
 try{let fileId;if(file){const data=await api("/groups/"+gid+"/upload","POST",{name:file.name,size:file.size});const form=new FormData();for(const [key,value] of Object.entries(data.upload.fields))form.append(key,value);form.append("file",file);const r=await fetch(data.upload.url,{method:"POST",body:form});if(!r.ok)throw Error("Upload failed");fileId=data.fileId;}
 if(state.group?.id!==gid)throw Error("Conversation changed. Please send again.");
 emit("send",{groupId:gid,text,...(fileId?{fileId}:{})});$("messageInput").value="";state.file=null;renderFile();
 }catch(e){err("chatError",e)}finally{controls()}
};
switchAuth("signin");
