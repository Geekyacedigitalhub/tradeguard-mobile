import {useEffect, useState} from "react";
import {ActivityIndicator, Pressable, Text, TextInput, View} from "react-native";
import {api, TradingSession} from "../api";
import {colors} from "../theme";
import {Panel} from "./Panel";

export function TradingSessionPanel() {
  const [settings, setSettings] = useState<TradingSession | null>(null);
  const [start, setStart] = useState("7");
  const [end, setEnd] = useState("20");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    api.tradingSession().then(value => {
      if (!active) return;
      setSettings(value); setStart(String(value.start_hour_utc)); setEnd(String(value.end_hour_utc)); setMessage("");
    }).catch(() => {if (active) setMessage("Session settings unavailable. Deploy the updated API and retry; no settings have been changed.");});
    return () => {active = false;};
  }, [retry]);
  const button = (label:string, onPress:()=>void, selected=false) => <Pressable key={label} disabled={busy} accessibilityRole="button" accessibilityState={{selected, disabled:busy}} onPress={onPress} style={{padding:10,borderWidth:1,borderColor:selected?colors.green:colors.border,borderRadius:8,opacity:busy?0.5:1}}><Text style={{color:selected?colors.green:colors.text}}>{label}</Text></Pressable>;
  async function save() {
    if (!settings || busy) return;
    if (!/^\d{1,2}$/.test(start) || !/^\d{1,2}$/.test(end) || Number(start)>23 || Number(end)>23 || Number(start)===Number(end) || !settings.weekdays.length || !settings.environments.length) {
      setMessage("Choose distinct hours from 0–23, at least one starting weekday, and an account environment."); return;
    }
    setBusy(true); setMessage("");
    try {
      const value = await api.updateTradingSession({...settings,start_hour_utc:Number(start),end_hour_utc:Number(end)});
      setSettings(value); setMessage("Saved. Applies to new automated entries only; existing positions remain open.");
    } catch (error:any) {setMessage(String(error?.message || "Save not confirmed. Reload settings before retrying."));}
    finally {setBusy(false);}
  }
  return <Panel>
    <View style={{gap:12}}>
      <Text style={{color:colors.text,fontSize:18,fontWeight:"700"}}>Trading session · UTC</Text>
      <Text style={{color:colors.muted}}>Schedule new automated FX entries for Demo, Live, or both. This does not start the bot, change execution mode, bypass risk checks, or close positions. Disabled means unrestricted hours.</Text>
      {!settings ? <>{!message && <ActivityIndicator color={colors.green}/ >}{button("Reload settings",()=>setRetry(value=>value+1))}</> : <>
        {button(settings.enabled?"Window enabled":"Window disabled",()=>setSettings({...settings,enabled:!settings.enabled}),settings.enabled)}
        <View style={{flexDirection:"row",gap:16}}>{[["Start hour",start,setStart],["End hour (exclusive)",end,setEnd]].map(([label,value,setter])=><View key={String(label)} style={{flex:1,gap:6}}><Text style={{color:colors.muted}}>{String(label)}</Text><TextInput accessibilityLabel={String(label)+" UTC"} editable={!busy} keyboardType="number-pad" maxLength={2} value={String(value)} onChangeText={setter as (value:string)=>void} style={{padding:12,color:colors.text,borderWidth:1,borderColor:colors.border,borderRadius:8}}/></View>)}</View>
        <Text style={{color:colors.muted}}>Starting weekdays (overnight windows continue into the next day)</Text>
        <View style={{flexDirection:"row",flexWrap:"wrap",gap:6}}>{["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((day,index)=>button(day,()=>setSettings({...settings,weekdays:settings.weekdays.includes(index)?settings.weekdays.filter(d=>d!==index):[...settings.weekdays,index]}),settings.weekdays.includes(index)))}</View>
        <Text style={{color:colors.muted}}>When enabled, allow entries only on selected environments</Text>
        <View style={{flexDirection:"row",gap:8}}>{(["demo","live"] as const).map(environment=>button(environment.toUpperCase(),()=>setSettings({...settings,environments:settings.environments.includes(environment)?settings.environments.filter(e=>e!==environment):[...settings.environments,environment]}),settings.environments.includes(environment)))}</View>
        {button(busy?"Saving…":"Save session",()=>void save())}
      </>}
      {!!message && <Text accessibilityLiveRegion="polite" style={{color:colors.muted}}>{message}</Text>}
      <Text style={{color:colors.muted}}>Trading can lose money. Indicator scores are rules-based evidence, not profit probabilities. Manual closes and emergency stop remain available outside the entry window.</Text>
    </View>
  </Panel>;
}
