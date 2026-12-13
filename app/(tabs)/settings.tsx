import {useEffect,useRef,useState} from "react";
import {ActivityIndicator,Alert,Linking,Pressable,ScrollView,StyleSheet,Text,TextInput,View,AppState} from "react-native";
import {router} from "expo-router";
import {colors,radii} from "../../src/theme";
import {Panel} from "../../src/components/Panel";
import {api} from "../../src/api";
import { useStage } from "../../src/useStage";

export default function Settings(){
  useStage("settings");
 const [account,setAccount]=useState<any>(null);
 const [health,setHealth]=useState<any>(null);
 const [ctrader,setCtrader]=useState<any>(null);
 const [ctraderAccounts,setCtraderAccounts]=useState<any[]>([]);
 const [ctraderBusy,setCtraderBusy]=useState(false);
 const [detail,setDetail]=useState<any>(null);
 const [loadError,setLoadError]=useState("");
 const [sessions,setSessions]=useState<any[]>([]);
 const [sessionsError,setSessionsError]=useState("");
 const [sessionsBusy,setSessionsBusy]=useState(false);
 const [pwCurrent,setPwCurrent]=useState("");
 const [pwNew,setPwNew]=useState("");
  const [pwConfirm,setPwConfirm]=useState("");
  const [pwBusy,setPwBusy]=useState(false);
  const [delOpen,setDelOpen]=useState(false);
  const [delPassword,setDelPassword]=useState("");
  const [delBusy,setDelBusy]=useState(false);
 const [detailError,setDetailError]=useState("");

 const loadInFlight=useRef(false);
 const refreshQueued=useRef(false);
 const screenMounted=useRef(false);
 const load=async()=>{
  // The 20-second timer and AppState resume event can fire together. Keep only
  // one broker refresh active so slow network calls cannot pile up. If a
  // refresh is requested while busy, run one follow-up after the current call.
  if(loadInFlight.current){
   refreshQueued.current=true;
   return;
  }
  loadInFlight.current=true;
  try{
   const results=await Promise.allSettled([api.me(),api.ctraderStatus(),api.ctraderConnection(),api.ctraderAccount()]);
   if(!screenMounted.current)return;
   const me=results[0],ct=results[1],conn=results[2],details=results[3];
   if(me.status==="fulfilled")setAccount(me.value.user);else setAccount(null);
   if(ct.status==="fulfilled")setCtrader(ct.value);else setCtrader({authorized:false});
   if(conn.status==="fulfilled")setHealth(conn.value);else setHealth(null);
   if(details.status==="fulfilled"){
    setDetail(details.value);
    setDetailError("");
   }else{
    // A failed refresh must not make retained account values look current.
    // Hide the previous snapshot and require a successful broker fetch again.
    setDetail(null);
    setDetailError(String(details.reason?.message??"Broker account refresh failed"));
   }
   setLoadError(ct.status==="rejected"?String(ct.reason?.message??"Unable to contact cTrader service"):"");
  }finally{
   loadInFlight.current=false;
   if(screenMounted.current&&refreshQueued.current){
    refreshQueued.current=false;
    void load();
   }else if(!screenMounted.current){
    refreshQueued.current=false;
   }
  }
 };

 useEffect(()=>{
  screenMounted.current=true;
  load();
  const timer=setInterval(load,20000);
  const sub=AppState.addEventListener("change",state=>{if(state==="active")load()});
  return()=>{
   screenMounted.current=false;
   refreshQueued.current=false;
   clearInterval(timer);
   sub.remove();
  };
 },[]);

 async function connectCTrader(){
  setCtraderBusy(true);
  try{
   const result=await api.ctraderOAuthStart();
   if(screenMounted.current)await Linking.openURL(result.authorization_url);
  }catch(e:any){if(screenMounted.current)Alert.alert("cTrader setup",e?.message||"Could not start cTrader authorization.");}
  finally{if(screenMounted.current)setCtraderBusy(false);}
 }

 async function refreshCTraderAccounts(){
  setCtraderBusy(true);
  try{
   const status=await api.ctraderStatus();
   if(!screenMounted.current)return;
   setCtrader(status);
   if(!status.authorized){Alert.alert("cTrader","Authorize cTrader first.");return;}
   const result=await api.ctraderAccounts();
   const list=Array.isArray(result.accounts)?result.accounts:[];
   if(!screenMounted.current)return;
   setCtraderAccounts(list);
   if(!list.length)Alert.alert("cTrader","No trading accounts were returned for this authorization.");
  }catch(e:any){if(screenMounted.current)Alert.alert("cTrader connection",e?.message||"Could not load cTrader accounts.");}
  finally{if(screenMounted.current)setCtraderBusy(false);}
 }

 async function selectCTraderAccount(accountId:number){
  setCtraderBusy(true);
  // Never leave the previous account's balance/positions on screen while a
  // different account is being selected or its first broker snapshot fails.
  setDetail(null);
  setDetailError("Refreshing the selected cTrader account snapshot...");
  try{
   const result=await api.ctraderSelectAccount(accountId);
   if(!screenMounted.current)return;
   setCtrader((prev:any)=>({...prev,authorized:true,account_id:result.account_id,environment:result.environment}));
   const details=await api.ctraderAccount();
   if(!screenMounted.current)return;
   // Verify the broker snapshot belongs to the account just selected. A
   // successful HTTP response alone is not proof of the account identity.
   const snapshotMatches=!!details?.connected
    &&Number(details.account_id)===Number(result.account_id)
    &&String(details.environment??"").toLowerCase()===String(result.environment??"").toLowerCase();
   if(!snapshotMatches){
    setDetail(null);
    setDetailError("The broker snapshot does not match the selected cTrader account. Refresh accounts and try again.");
    Alert.alert("cTrader account","The selected account could not be verified against the broker snapshot. Refresh accounts and try again.");
    return;
   }
   setDetail(details);
   setDetailError("");
   Alert.alert("cTrader account selected",result.environment==="demo"?"Demo account selected. In FULL AUTO mode, verified FX currency-pair entries execute automatically with broker-verified sizing; metals, indices, and crypto stay locked.":"Live account selected. Live FX entries run only inside the hard cap (2% per trade, 6% daily stop, 12% drawdown) in FULL AUTO mode; metals, indices, and crypto stay locked.");
  }catch(e:any){
   if(screenMounted.current){
    setDetailError("The selected account snapshot could not be confirmed. Refresh the broker account before relying on displayed values.");
    Alert.alert("cTrader account",e?.message||"Could not select or refresh this account.");
   }
  }
  finally{if(screenMounted.current)setCtraderBusy(false);}
 }

 const loadSessions=async()=>{
  try{
   const result=await api.sessions();
   if(!screenMounted.current)return;
   setSessions(result.sessions||[]);setSessionsError("");
  }catch(e:any){if(screenMounted.current)setSessionsError(String(e?.message||"Could not load sessions."));}
 };
 const revokeSession=async(id:string)=>{
  if(sessionsBusy)return;
  setSessionsBusy(true);
  try{
   await api.revokeSession(id);
   await loadSessions();
  }catch(e:any){Alert.alert("Session",e?.message||"Could not revoke that session.");}
  finally{setSessionsBusy(false);}
 };

 async function changePassword(){
  if(pwBusy)return;
  if(pwNew.length<8){Alert.alert("Password","Use at least 8 characters for the new password.");return;}
  if(pwNew!==pwConfirm){Alert.alert("Password","New passwords do not match.");return;}
  if(pwNew===pwCurrent){Alert.alert("Password","The new password must differ from the current one.");return;}
  setPwBusy(true);
  try{
   const result=await api.changePassword({current_password:pwCurrent,new_password:pwNew});
   await api.saveToken(result.token);
   await api.saveRefresh(result.refresh_token);
   setPwCurrent("");setPwNew("");setPwConfirm("");
   Alert.alert("Password updated","Other sessions were signed out. This device stays signed in.");
  }catch(e:any){
   Alert.alert("Password change",e?.message||"Could not change the password. Verify the current password and try again.");
  }finally{setPwBusy(false);}
 }

 async function deleteAccount(){
  if(delBusy)return;
  if(!delPassword){Alert.alert("Delete account","Confirm with your password to continue.");return;}
  setDelBusy(true);
  try{
   await api.deleteAccount(delPassword);
   await api.clearToken();
   router.replace("/auth");
  }catch(e:any){
   Alert.alert("Delete account",e?.message||"Could not delete the account. Verify your password and try again.");
  }finally{setDelBusy(false);}
 }

 function signOut(){
  Alert.alert("Sign out","Sign out of TradeGuard?",[
   {text:"Cancel",style:"cancel"},
   {text:"Sign out",style:"destructive",onPress:async()=>{
    // Revoke every session server-side first; keep going offline so the
    // local sign-out is never blocked by a network error.
    try{await api.logoutAll();}catch{}
    await api.clearToken();router.replace("/auth");
   }}
  ]);
 }

 const isLive=ctrader?.environment==="live";
 // A saved account selection is not a live broker heartbeat. Use the
 // latest successful cTrader account snapshot for the online indicator.
 const connected=!!detail?.connected;
 const currency=detail?.currency||"—";
 const fmt=(value:any)=>value==null||value===""||!Number.isFinite(Number(value))?"—":Number(value).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});

 useEffect(()=>{
  screenMounted.current=true;
  void loadSessions();
  return ()=>{screenMounted.current=false;};
 // eslint-disable-next-line react-hooks/exhaustive-deps
 },[]);

 return <ScrollView style={s.screen} contentContainerStyle={s.c}>
  <View style={s.header}>
   <View style={{flex:1}}>
    <Text style={s.eyebrow}>TRADEGUARD / SYSTEM CONTROL</Text>
    <Text style={s.title}>Account & Security</Text>
    <Text style={s.sub}>Cloud cTrader connection, account details and execution safeguards.</Text>
   </View>
   <View style={[s.healthChip,{borderColor:connected?colors.borderGlow:colors.border}]}>
    <View style={[s.healthDot,{backgroundColor:connected?colors.green:colors.red}]}/>
    <Text style={[s.healthText,{color:connected?colors.green:colors.red}]}>{connected?"ONLINE":"OFFLINE"}</Text>
   </View>
  </View>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>IDENTITY</Text><Text style={s.h}>TradeGuard Account</Text></View><Text style={s.secure}>SECURE SESSION</Text></View>
   <Text style={s.l}>Email</Text><Text style={s.v}>{account?.email??"Loading..."}</Text>
   <Pressable onPress={signOut} style={s.signOut}><Text style={s.signOutText}>SIGN OUT</Text></Pressable>
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>BROKER CONNECTION</Text><Text style={s.h}>cTrader Open API</Text></View>
    <View style={s.securePill}><Text style={s.securePillText}>{ctrader?.authorized?"AUTHORIZED":"NOT AUTHORIZED"}</Text></View>
   </View>
   <Text style={s.note}>Authorize your cTrader account through the official broker login. Automated entries run on verified FX currency pairs in FULL AUTO mode: Demo uses the full risk profile, Live stays inside the hard cap (2% per trade, 6% daily stop). Metals, indices, and crypto are never auto-traded.</Text>
   <Text style={s.l}>Authorization</Text><Text style={s.v}>{ctrader?.authorized?"Authorized":"Not authorized"}</Text>
   {ctrader?.account_id!=null&&<>
    <Text style={s.l}>Selected account</Text><Text style={s.v}>{ctrader.account_id}</Text>
    <Text style={s.l}>Environment</Text><Text style={[s.v,{color:isLive?colors.amber:detail?.automated_execution_allowed?colors.green:colors.amber}]}>{isLive?(detail?.automated_execution_allowed?"LIVE · HARD-CAP AUTO-EXECUTION ACTIVE":"LIVE · FULL AUTO REQUIRED"):detail?.automated_execution_allowed?"DEMO · AUTO-EXECUTION ACTIVE":"DEMO · FULL AUTO REQUIRED"}</Text>
    {detail?.automated_execution_allowed===false&&typeof detail?.automated_execution_reason==="string"&&detail.automated_execution_reason!==""&&<Text style={s.note}>Why: {detail.automated_execution_reason}</Text>}
   </>}
   <Pressable disabled={ctraderBusy} onPress={ctrader?.authorized?refreshCTraderAccounts:connectCTrader} style={s.connectButton}>
    {ctraderBusy?<ActivityIndicator color="#021008"/>:<Text style={s.connectText}>{ctrader?.authorized?"REFRESH ACCOUNTS":"CONNECT cTRADER"}</Text>}
   </Pressable>
   {ctraderAccounts.map((item:any)=><Pressable key={String(item.account_id)} disabled={ctraderBusy} onPress={()=>selectCTraderAccount(Number(item.account_id))} style={[s.accountChoice,Number(ctrader?.account_id)===Number(item.account_id)&&s.accountChoiceActive]}>
    <View style={{flex:1}}><Text style={s.accountChoiceTitle}>Account {item.account_id}</Text><Text style={s.accountChoiceMeta}>Login {item.trader_login||"—"}</Text></View>
    <Text style={[s.environment,{color:item.is_live?colors.amber:colors.green}]}>{item.is_live?"LIVE":"DEMO"}</Text>
   </Pressable>)}
   {loadError!==""&&<Text style={s.error}>{loadError}</Text>}
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>BROKER ACCOUNT</Text><Text style={s.h}>Actual Account Snapshot</Text></View><Text style={s.secure}>{connected?"SYNCED":"WAITING"}</Text></View>
   {detail?.connected?<>
    <View style={s.balanceCard}><Text style={s.balanceLabel}>BALANCE</Text><Text style={s.balance}>{fmt(detail.balance)} {currency}</Text>
     <View style={s.balanceStats}><View style={{flex:1}}><Text style={s.l}>Equity</Text><Text style={s.stat}>{fmt(detail.equity)} {currency}</Text></View><View style={{flex:1}}><Text style={s.l}>Unrealized P/L</Text><Text style={[s.stat,{color:detail.unrealized_pnl==null||detail.unrealized_pnl===""?colors.muted:Number(detail.unrealized_pnl)>=0?colors.green:colors.red}]}>{fmt(detail.unrealized_pnl)} {currency}</Text></View></View>
    </View>
    <View style={s.accountGrid}>
     <View style={s.accountTile}><Text style={s.l}>Free margin</Text><Text style={s.v}>{fmt(detail.free_margin)} {currency}</Text></View>
     <View style={s.accountTile}><Text style={s.l}>Used margin</Text><Text style={s.v}>{fmt(detail.used_margin)} {currency}</Text></View>
     <View style={s.accountTile}><Text style={s.l}>Open positions</Text><Text style={s.v}>{detail.positions_count!==null&&detail.positions_count!==undefined&&detail.positions_count!==""&&Number.isFinite(Number(detail.positions_count))&&Number(detail.positions_count)>=0?Math.floor(Number(detail.positions_count)):"—"}</Text></View>
     <View style={s.accountTile}><Text style={s.l}>Last broker sync</Text><Text style={s.v}>{detail.updated_at&&Number.isFinite(new Date(detail.updated_at).getTime())?new Date(detail.updated_at).toLocaleTimeString():"—"}</Text></View>
    </View>
   </>:<Text style={s.note}>Account values appear here after the selected cTrader account has synchronized successfully. No demo placeholder values are shown.</Text>}
   {detailError!==""&&<Text style={s.error}>Broker snapshot unavailable or unverified. {detailError}</Text>}
    {health?.error&&<Text style={s.error}>{health.error}</Text>}
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>AUTOMATION SAFETY</Text><Text style={s.h}>Execution Environment</Text></View><Text style={s.secure}>VERIFIED FX ONLY</Text></View>
   <Text style={s.v}>Automated entries: verified FX pairs — Demo uses the configured risk profile; Live stays inside the hard cap (2% per trade, 6% daily stop, 12% drawdown)</Text>
   <Text style={s.note}>Every automated order carries broker-verified sizing and an attached stop-loss/take-profit. Selecting a Live account enables Live FX entries only inside the hard cap, in FULL AUTO mode, and only during an enabled trading session. Metals, indices, and crypto are never auto-traded. Use Demo first to confirm fresh quotes, order sizing, broker acknowledgement and protection.</Text>
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>SECURITY</Text><Text style={s.h}>Active Sessions</Text></View><Text style={s.secure}>{sessions.length} DEVICE{sessions.length===1?"":"S"}</Text></View>
   <Text style={s.note}>Every sign-in appears here. Revoking a device signs it out immediately; use Sign out above to end this device.</Text>
   {sessionsError!==""&&<Text style={s.error}>{sessionsError}</Text>}
   {sessions.map(item=><View key={item.id} style={s.sessionRow}>
    <View style={{flex:1}}>
     <Text style={s.accountChoiceTitle}>{item.current?"This device":(item.user_agent||"Unknown device").slice(0,42)}</Text>
     <Text style={s.accountChoiceMeta}>Signed in {item.created_at?new Date(item.created_at).toLocaleString():"—"} · Last seen {item.last_seen_at?new Date(item.last_seen_at).toLocaleString():"—"}</Text>
    </View>
    {item.current?<Text style={s.sessionCurrent}>CURRENT</Text>:<Pressable disabled={sessionsBusy} onPress={()=>void revokeSession(item.id)} style={s.sessionRevoke}><Text style={s.sessionRevokeText}>REVOKE</Text></Pressable>}
   </View>)}
   {sessions.length===0&&sessionsError===""&&<Text style={s.note}>No active sessions found.</Text>}
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>SECURITY</Text><Text style={s.h}>Change Password</Text></View><Text style={s.secure}>REVOKE OTHER SESSIONS</Text></View>
   <Text style={s.note}>Changing your password signs out every other device; this device stays signed in with a fresh session.</Text>
   <Text style={s.l}>Current password</Text>
   <TextInput accessibilityLabel="Current password" secureTextEntry editable={!pwBusy} value={pwCurrent} onChangeText={setPwCurrent} autoCapitalize="none" style={s.pwInput}/>
   <Text style={s.l}>New password (min 8 characters)</Text>
   <TextInput accessibilityLabel="New password" secureTextEntry editable={!pwBusy} value={pwNew} onChangeText={setPwNew} autoCapitalize="none" style={s.pwInput}/>
   <Text style={s.l}>Confirm new password</Text>
   <TextInput accessibilityLabel="Confirm new password" secureTextEntry editable={!pwBusy} value={pwConfirm} onChangeText={setPwConfirm} autoCapitalize="none" style={s.pwInput}/>
   <Pressable disabled={pwBusy} onPress={()=>void changePassword()} style={s.connectButton}>
    {pwBusy?<ActivityIndicator color="#021008"/>:<Text style={s.connectText}>UPDATE PASSWORD</Text>}
   </Pressable>
  </Panel>

  <Panel>
   <View style={s.panelHead}><View><Text style={s.label}>DANGER ZONE</Text><Text style={s.h}>Delete account</Text></View></View>
   <Text style={s.note}>Permanently deletes your account and everything tied to it — settings, journal, trade history, sessions and linked broker connections. This cannot be undone.</Text>
   {!delOpen ? (
    <Pressable disabled={delBusy} onPress={()=>setDelOpen(true)} style={s.deleteOpen}>
     <Text style={s.deleteOpenText}>DELETE ACCOUNT…</Text>
    </Pressable>
   ) : (
    <>
     <Text style={s.l}>Confirm your password</Text>
     <TextInput accessibilityLabel="Confirm password to delete account" secureTextEntry editable={!delBusy} value={delPassword} onChangeText={setDelPassword} autoCapitalize="none" style={s.pwInput}/>
     <Pressable disabled={delBusy} onPress={()=>void deleteAccount()} style={s.deleteButton}>
      {delBusy?<ActivityIndicator color="#fff"/>:<Text style={s.deleteButtonText}>PERMANENTLY DELETE</Text>}
     </Pressable>
     <Pressable disabled={delBusy} onPress={()=>{setDelOpen(false);setDelPassword("");}} style={s.deleteCancel}>
      <Text style={s.deleteCancelText}>CANCEL</Text>
     </Pressable>
    </>
   )}
  </Panel>
 </ScrollView>
}

const s=StyleSheet.create({
 screen:{flex:1,backgroundColor:colors.background},
 c:{padding:18,paddingTop:58,gap:14,paddingBottom:112},
 header:{flexDirection:"row",justifyContent:"space-between",alignItems:"flex-start",gap:10},
 eyebrow:{color:colors.green,fontSize:8,fontWeight:"900",letterSpacing:1.5},
 title:{color:colors.text,fontSize:27,fontWeight:"900",marginTop:3},
 sub:{color:colors.muted,fontSize:10,lineHeight:15,marginTop:4},
 healthChip:{flexDirection:"row",alignItems:"center",gap:5,paddingHorizontal:9,paddingVertical:7,borderRadius:radii.pill,borderWidth:1,backgroundColor:colors.surface2},
 healthDot:{width:6,height:6,borderRadius:6},healthText:{fontSize:7,fontWeight:"900",letterSpacing:.8},
 panelHead:{flexDirection:"row",justifyContent:"space-between",alignItems:"center",marginBottom:10},
 label:{color:colors.muted,fontSize:8,fontWeight:"900",letterSpacing:1.1},
 secure:{color:colors.green,fontSize:7,fontWeight:"900",letterSpacing:.8},
 securePill:{paddingHorizontal:7,paddingVertical:5,borderRadius:radii.pill,backgroundColor:colors.surface2,borderWidth:1,borderColor:colors.borderGlow},
 securePillText:{color:colors.green,fontSize:6,fontWeight:"900",letterSpacing:.7},
 h:{color:colors.text,fontWeight:"900",fontSize:15,marginBottom:10},
 l:{color:colors.muted,fontSize:11,marginTop:7},
 v:{color:colors.text,fontSize:13,fontWeight:"700",marginTop:2},
 connectButton:{backgroundColor:colors.green,borderRadius:10,padding:13,alignItems:"center",marginTop:16},
 connectText:{color:"#021008",fontWeight:"900",fontSize:12},
 note:{color:colors.muted,fontSize:11,lineHeight:17,marginTop:12},
 deleteOpen:{borderColor:colors.red,borderWidth:1,borderRadius:10,padding:13,alignItems:"center",marginTop:14,backgroundColor:colors.redDeep+"22"},
 deleteOpenText:{color:colors.red,fontWeight:"900",fontSize:11,letterSpacing:.6},
 deleteButton:{backgroundColor:"#c0182f",borderRadius:10,padding:13,alignItems:"center",marginTop:14},
 deleteButtonText:{color:"#fff",fontWeight:"900",fontSize:12,letterSpacing:.6},
 deleteCancel:{borderColor:colors.border,borderWidth:1,borderRadius:10,padding:12,alignItems:"center",marginTop:8},
 deleteCancelText:{color:colors.muted,fontWeight:"700",fontSize:11},
 accountChoice:{flexDirection:"row",alignItems:"center",marginTop:9,padding:12,borderRadius:10,borderWidth:1,borderColor:colors.border,backgroundColor:colors.surface2},
 accountChoiceActive:{borderColor:colors.green,backgroundColor:"#0d271d"},
 accountChoiceTitle:{color:colors.text,fontWeight:"900",fontSize:12},accountChoiceMeta:{color:colors.muted,fontSize:9,marginTop:4},
 environment:{fontSize:9,fontWeight:"900",marginLeft:12},
 balanceCard:{padding:14,borderRadius:12,backgroundColor:colors.surface2,borderWidth:1,borderColor:colors.borderGlow,marginTop:6},
 balanceLabel:{color:colors.muted,fontSize:8,fontWeight:"900",letterSpacing:1.3},
 balance:{color:colors.text,fontSize:27,fontWeight:"900",marginTop:6},
 balanceStats:{flexDirection:"row",gap:12,marginTop:14},
 stat:{color:colors.text,fontSize:13,fontWeight:"800",marginTop:3},
 accountGrid:{flexDirection:"row",flexWrap:"wrap",gap:10,marginTop:12},
 accountTile:{width:"47%",padding:10,borderRadius:9,backgroundColor:colors.surface2},
 error:{color:colors.red,fontSize:10,marginTop:10},
 sessionRow:{flexDirection:"row",alignItems:"center",gap:10,paddingTop:10,marginTop:8,borderTopWidth:1,borderTopColor:colors.border},
 sessionCurrent:{color:colors.green,fontSize:7,fontWeight:"900",letterSpacing:.8},
 sessionRevoke:{borderWidth:1,borderColor:"#7f1d1d",borderRadius:8,paddingHorizontal:10,paddingVertical:7},
 sessionRevokeText:{color:"#fca5a5",fontSize:8,fontWeight:"900"},
 pwInput:{borderWidth:1,borderColor:colors.border,borderRadius:9,color:colors.text,paddingHorizontal:12,paddingVertical:11,marginTop:5,backgroundColor:colors.surface2},
 signOut:{marginTop:14,borderWidth:1,borderColor:"#7f1d1d",borderRadius:10,padding:12,alignItems:"center"},
 signOutText:{color:"#fca5a5",fontWeight:"900",fontSize:12}
});
