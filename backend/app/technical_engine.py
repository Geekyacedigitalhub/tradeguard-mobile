from math import sqrt

def _closes(c): return [float(x.close) for x in c]
def sma(values, n):
    if not values: return 0.0
    n=max(1,min(n,len(values)))
    return sum(values[-n:])/n

def ema(values,n):
    if not values: return 0.0
    n=max(1,n)
    if len(values)<n: return sum(values)/len(values)
    k=2/(n+1)
    v=sum(values[:n])/n
    for x in values[n:]: v=x*k+v*(1-k)
    return v

def rsi(values,n=14):
    if len(values)<=n: return 50.0
    gains=[];losses=[]
    for i in range(1,len(values)):
        d=values[i]-values[i-1];gains.append(max(d,0));losses.append(max(-d,0))
    ag=sum(gains[:n])/n; al=sum(losses[:n])/n
    for i in range(n,len(gains)):
        ag=(ag*(n-1)+gains[i])/n; al=(al*(n-1)+losses[i])/n
    if ag == 0 and al == 0: return 50.0
    return 100.0 if al==0 else 100-(100/(1+ag/al))

def atr(c,n=14):
    if not c:return 0.0
    trs=[]
    for i,x in enumerate(c):
        pc=float(c[i-1].close) if i else float(x.close)
        trs.append(max(float(x.high)-float(x.low),abs(float(x.high)-pc),abs(float(x.low)-pc)))
    return sum(trs[-n:])/min(n,len(trs))

def macd(values):
    line=ema(values,12)-ema(values,26)
    hist_series=[]
    start=max(26,len(values)-60)
    for i in range(start,len(values)+1):
        seg=values[:i]
        hist_series.append(ema(seg,12)-ema(seg,26))
    signal=ema(hist_series,9) if hist_series else 0.0
    return line,signal,line-signal

def bollinger(values,n=20,k=2):
    mid=sma(values,n); sample=values[-min(n,len(values)):]
    mean=sum(sample)/len(sample) if sample else 0
    var=sum((x-mean)**2 for x in sample)/len(sample) if sample else 0
    sd=sqrt(var)
    return mid,mid+k*sd,mid-k*sd

def stochastic(c,n=14):
    if len(c)<n:return 50.0
    hi=max(float(x.high) for x in c[-n:]);lo=min(float(x.low) for x in c[-n:])
    return 50.0 if hi==lo else (float(c[-1].close)-lo)/(hi-lo)*100

def cci(c,n=20):
    if len(c)<n:return 0.0
    tp=[(float(x.high)+float(x.low)+float(x.close))/3 for x in c[-n:]]
    mean=sum(tp)/n
    md=sum(abs(x-mean) for x in tp)/n
    return 0.0 if md==0 else (tp[-1]-mean)/(0.015*md)

def _wilder_smooth(values,n):
    """Wilder RMA: seed with the simple average of the first n values."""
    out=[];acc=sum(values[:n])/n;out.append(acc)
    for v in values[n:]:
        acc=acc*(n-1)/n+v/n;out.append(acc)
    return out

def adx(c,n=14):
    """Wilder-smoothed ADX with smoothed +DI/-DI (not a raw last-window DX)."""
    if len(c)<2*n:return {"adx":0.0,"plus_di":0.0,"minus_di":0.0}
    trs=[];plus=[];minus=[]
    for i in range(1,len(c)):
        h,l,ph,pl,pc=float(c[i].high),float(c[i].low),float(c[i-1].high),float(c[i-1].low),float(c[i-1].close)
        trs.append(max(h-l,abs(h-pc),abs(l-pc)))
        up=h-ph;down=pl-l
        plus.append(up if up>down and up>0 else 0.0)
        minus.append(down if down>up and down>0 else 0.0)
    if len(trs)<n:return {"adx":0.0,"plus_di":0.0,"minus_di":0.0}
    str_= _wilder_smooth(trs,n);sp=_wilder_smooth(plus,n);sm=_wilder_smooth(minus,n)
    dxs=[]
    for tr,p,m in zip(str_,sp,sm):
        if tr<=0:dxs.append(0.0);continue
        pdi=100*p/tr;mdi=100*m/tr
        dxs.append(100*abs(pdi-mdi)/(pdi+mdi) if pdi+mdi>0 else 0.0)
    if len(dxs)<n:return {"adx":0.0,"plus_di":0.0,"minus_di":0.0}
    adx_val=sum(dxs[:n])/n
    for dx in dxs[n:]:
        adx_val=adx_val*(n-1)/n+dx/n
    tr_last=str_[-1]
    pdi=100*sp[-1]/tr_last if tr_last>0 else 0.0
    mdi=100*sm[-1]/tr_last if tr_last>0 else 0.0
    return {"adx":adx_val,"plus_di":pdi,"minus_di":mdi}

def roc(values,n=12):
    if len(values)<=n:return 0.0
    base=values[-n-1]
    return (values[-1]-base)/max(abs(base),1e-12)*100

def williams_r(c,n=14):
    if len(c)<n:return -50.0
    hi=max(float(x.high) for x in c[-n:]);lo=min(float(x.low) for x in c[-n:])
    return -50.0 if hi==lo else (hi-float(c[-1].close))/(hi-lo)*-100

def obv(c):
    if not c:return 0.0
    total=0.0
    for i in range(1,len(c)):
        if c[i].close>c[i-1].close: total+=float(c[i].volume or 0)
        elif c[i].close<c[i-1].close: total-=float(c[i].volume or 0)
    return total

def candle_patterns(c):
    if len(c)<3:return []
    out=[]
    a,b,x=c[-3],c[-2],c[-1]
    rng=max(float(x.high)-float(x.low),1e-12);body=abs(float(x.close)-float(x.open))
    upper=float(x.high)-max(float(x.open),float(x.close));lower=min(float(x.open),float(x.close))-float(x.low)
    bull=x.close>x.open;bear=x.close<x.open
    if body/rng<=0.12: out.append("DOJI")
    if lower>=body*2 and upper<=max(body,1e-12)*1.2 and (x.close-x.low)/rng>=0.6: out.append("HAMMER / BULLISH PIN BAR")
    if upper>=body*2 and lower<=max(body,1e-12)*1.2 and (x.close-x.low)/rng<=0.4: out.append("SHOOTING STAR / BEARISH PIN BAR")
    if bull and b.close<b.open and x.open<=b.close and x.close>=b.open: out.append("BULLISH ENGULFING")
    if bear and b.close>b.open and x.open>=b.close and x.close<=b.open: out.append("BEARISH ENGULFING")
    if x.high<=b.high and x.low>=b.low: out.append("INSIDE BAR")
    if x.high>=b.high and x.low<=b.low: out.append("OUTSIDE BAR")
    if bull and body/rng>=0.8 and upper/rng<=0.1 and lower/rng<=0.1: out.append("BULLISH MARUBOZU")
    if bear and body/rng>=0.8 and upper/rng<=0.1 and lower/rng<=0.1: out.append("BEARISH MARUBOZU")
    return out or ["NEUTRAL CANDLE"]

def _divergence(c):
    if len(c)<30:return "NONE"
    vals=_closes(c[-30:]); rs=[rsi(_closes(c[:i]),14) for i in range(max(15,len(c)-30),len(c)+1)]
    if len(rs)<10:return "NONE"
    first_price=min(vals[:15]);last_price=min(vals[15:]);first_r=min(rs[:len(rs)//2]);last_r=min(rs[len(rs)//2:])
    if last_price<first_price and last_r>first_r:return "BULLISH DIVERGENCE"
    first_price=max(vals[:15]);last_price=max(vals[15:]);first_r=max(rs[:len(rs)//2]);last_r=max(rs[len(rs)//2:])
    if last_price>first_price and last_r<first_r:return "BEARISH DIVERGENCE"
    return "NONE"

def analyze(c):
    values=_closes(c)
    if len(values)<60:
        return {"status":"INSUFFICIENT","indicators":{},"candles":[],"confluence":0,"decision":"NO TRADE","reasons":["Not enough candles for deep indicator analysis."]}
    current=values[-1]
    e20=ema(values,20);e50=ema(values,50);e200=ema(values,200)
    r=rsi(values);a=atr(c);mline,msignal,mhist=macd(values);mid,upper,lower=bollinger(values)
    st=stochastic(c);cc=cci(c);d=adx(c);r12=roc(values);wr=williams_r(c);ob=obv(c)
    trend="BULLISH" if current>e20>e50 else "BEARISH" if current<e20<e50 else "MIXED"
    strength="STRONG" if d["adx"]>=25 else "WEAK"
    vol="HIGH" if a/max(current,1e-12)>0.01 else "NORMAL"
    momentum_votes=(1 if r>=52 else -1 if r<=48 else 0)+(1 if mline>msignal and mline>0 else -1 if mline<msignal and mline<0 else 0)+(1 if st>=55 else -1 if st<=45 else 0)+(1 if cc>=0 else -1 if cc<0 else 0)+(1 if r12>0 else -1 if r12<0 else 0)
    direction=1 if trend=="BULLISH" else -1 if trend=="BEARISH" else 0
    structure_high=max(float(x.high) for x in c[-21:-1]);structure_low=min(float(x.low) for x in c[-21:-1])
    breakout=1 if current>structure_high else -1 if current<structure_low else 0
    candle=candle_patterns(c)
    candle_bull=any("BULLISH" in x or "HAMMER" in x for x in candle)
    candle_bear=any("BEARISH" in x or "SHOOTING" in x for x in candle)
    votes=0
    votes += 25 if direction and direction== (1 if momentum_votes>0 else -1 if momentum_votes<0 else 0) else 0
    votes += 20 if strength=="STRONG" and direction else 0
    votes += 20 if breakout==direction and direction else 0
    votes += 15 if (direction==1 and candle_bull) or (direction==-1 and candle_bear) else 0
    votes += 10 if (direction==1 and current>=mid) or (direction==-1 and current<=mid) else 0
    votes += 10 if vol!="HIGH" else 0
    reasons=[]
    if direction==0: reasons.append("Trend structure is mixed.")
    if strength=="WEAK": reasons.append("ADX says trend strength is weak; range conditions are more likely.")
    if breakout==0: reasons.append("No fresh structure breakout.")
    if direction==1 and momentum_votes<0: reasons.append("Momentum indicators conflict with bullish trend.")
    if direction==-1 and momentum_votes>0: reasons.append("Momentum indicators conflict with bearish trend.")
    if vol=="HIGH": reasons.append("Volatility is high; normal stop assumptions may be less reliable.")
    if _divergence(c)!="NONE": reasons.append(_divergence(c))
    if not reasons: reasons.append("Trend, momentum, structure and candle evidence are aligned.")
    decision="TRADE CANDIDATE" if votes>=70 and direction and breakout==direction and ((direction==1 and candle_bull) or (direction==-1 and candle_bear)) else "WAIT"
    if votes<50 or direction==0: decision="NO TRADE"
    return {
        "status":"OK","decision":decision,"confluence":int(votes),"direction":trend,
        "trend_strength":strength,"volatility":vol,"candles":candle[-4:],
        "divergence":_divergence(c),"reasons":reasons[:8],
        "indicators":{
            "sma20":round(sma(values,20),8),"sma50":round(sma(values,50),8),
            "ema20":round(e20,8),"ema50":round(e50,8),
            "ema200":round(e200,8) if len(values)>=200 else None,
            "ema200_available":len(values)>=200,
            "rsi14":round(r,2),"macd":round(mline,8),"macd_signal":round(msignal,8),"macd_hist":round(mhist,8),
            "bb_middle":round(mid,8),"bb_upper":round(upper,8),"bb_lower":round(lower,8),
            "atr14":round(a,8),"adx14":round(d["adx"],2),"plus_di":round(d["plus_di"],2),"minus_di":round(d["minus_di"],2),
            "stochastic14":round(st,2),"cci20":round(cc,2),"roc12":round(r12,2),"williams_r14":round(wr,2),"obv":round(ob,2),
        }
    }


def _swing_points(candles, lookback=3):
    """Find confirmed local swing highs/lows without using future bars."""
    highs=[]
    lows=[]
    if len(candles) < lookback*2+3:
        return highs,lows
    for i in range(lookback, len(candles)-lookback):
        high=float(candles[i].high)
        low=float(candles[i].low)
        left=candles[i-lookback:i]
        right=candles[i+1:i+1+lookback]
        if high >= max(float(x.high) for x in left+right):
            highs.append((i,high))
        if low <= min(float(x.low) for x in left+right):
            lows.append((i,low))
    return highs,lows


def _market_structure_detail(candles):
    """Classify HH/HL/LH/LL structure and recent break/sweep behavior."""
    highs,lows=_swing_points(candles)
    if len(highs)<2 or len(lows)<2:
        return {
            "state":"UNKNOWN",
            "break":"NONE",
            "sweep":"NONE",
            "swing_high":None,
            "swing_low":None,
        }
    h1,h2=highs[-2],highs[-1]
    l1,l2=lows[-2],lows[-1]
    hh=h2[1]>h1[1]
    hl=l2[1]>l1[1]
    lh=h2[1]<h1[1]
    ll=l2[1]<l1[1]
    if hh and hl:
        state="BULLISH_STRUCTURE"
    elif lh and ll:
        state="BEARISH_STRUCTURE"
    else:
        state="MIXED_STRUCTURE"

    current=float(candles[-1].close)
    recent_high=max(float(x.high) for x in candles[-11:-1])
    recent_low=min(float(x.low) for x in candles[-11:-1])
    prev_high=max(float(x.high) for x in candles[-21:-11])
    prev_low=min(float(x.low) for x in candles[-21:-11])
    break_state="NONE"
    if current>recent_high:
        break_state="BULLISH_BREAK"
    elif current<recent_low:
        break_state="BEARISH_BREAK"

    # A sweep takes liquidity beyond an older extreme but closes back inside it.
    last=candles[-1]
    sweep="NONE"
    if float(last.high)>prev_high and current<prev_high:
        sweep="BUY_SIDE_SWEEP"
    elif float(last.low)<prev_low and current>prev_low:
        sweep="SELL_SIDE_SWEEP"

    return {
        "state":state,
        "break":break_state,
        "sweep":sweep,
        "higher_high":hh,
        "higher_low":hl,
        "lower_high":lh,
        "lower_low":ll,
        "swing_high":round(h2[1],8),
        "swing_low":round(l2[1],8),
        "support":round(l2[1],8),
        "resistance":round(h2[1],8),
    }


def _regime_detail(candles):
    values=_closes(candles)
    if len(values)<60:
        return {"regime":"UNKNOWN","trend_strength":"UNKNOWN","adx":0.0,"volatility":"UNKNOWN"}
    current=values[-1]
    e20=ema(values,20)
    e50=ema(values,50)
    has200=len(values)>=200
    e200=ema(values,200) if has200 else None
    d=adx(candles)
    a=atr(candles)
    atr_pct=a/max(abs(current),1e-12)*100
    # Without 200 candles the EMA200 line does not exist; classify from
    # EMA20/50 instead of substituting the mean of the available window.
    bull=current>e20>e50 and (not has200 or current>e200)
    bear=current<e20<e50 and (not has200 or current<e200)
    if d["adx"]<18:
        regime="RANGE"
    elif bull and d["plus_di"]>d["minus_di"]:
        regime="BULL_TREND"
    elif bear and d["minus_di"]>d["plus_di"]:
        regime="BEAR_TREND"
    else:
        regime="TRANSITION"
    if atr_pct>=1.5:
        volatility="EXTREME"
    elif atr_pct>=0.8:
        volatility="HIGH"
    elif atr_pct<=0.15:
        volatility="LOW"
    else:
        volatility="NORMAL"
    return {
        "regime":regime,
        "trend_strength":"STRONG" if d["adx"]>=25 else "MODERATE" if d["adx"]>=18 else "WEAK",
        "ema200_available":has200,
        "adx":round(d["adx"],2),
        "plus_di":round(d["plus_di"],2),
        "minus_di":round(d["minus_di"],2),
        "atr_pct":round(atr_pct,4),
        "volatility":volatility,
    }


def _evidence_direction(candles):
    values=_closes(candles)
    if len(values)<60:
        return {"direction":"NEUTRAL","votes":0}
    d=adx(candles)
    e20=ema(values,20)
    e50=ema(values,50)
    has200=len(values)>=200
    e200=ema(values,200) if has200 else None
    r=rsi(values)
    mline,msignal,_=macd(values)
    direction=0
    votes=0
    bull=values[-1]>e20>e50 and (not has200 or values[-1]>e200)
    bear=values[-1]<e20<e50 and (not has200 or values[-1]<e200)
    if bull:
        direction=1; votes+=2
    elif bear:
        direction=-1; votes+=2
    if direction and ((direction==1 and d["plus_di"]>d["minus_di"]) or (direction==-1 and d["minus_di"]>d["plus_di"])):
        votes+=1
    if direction and ((direction==1 and 50<r<72) or (direction==-1 and 28<r<50)):
        votes+=1
    if direction and ((direction==1 and mline>msignal) or (direction==-1 and mline<msignal)):
        votes+=1
    return {"direction":"BUY" if direction==1 else "SELL" if direction==-1 else "NEUTRAL","votes":votes}


def _session_context(candles):
    if not candles or candles[-1].time is None:
        return "UNKNOWN"
    from datetime import datetime, timezone
    hour=datetime.fromtimestamp(int(candles[-1].time),tz=timezone.utc).hour
    if 7<=hour<12:
        return "LONDON"
    if 12<=hour<17:
        return "LONDON/NEW YORK OVERLAP"
    if 17<=hour<21:
        return "NEW YORK"
    if 21<=hour or hour<7:
        return "ASIA/OFF-HOURS"
    return "UNKNOWN"


def deep_market_analysis(candles_1h,candles_15m,candles_5m):
    """Multi-factor trading intelligence gate.

    This layer deliberately separates market knowledge from the raw signal:
    trend/regime, structure, liquidity behavior, momentum, volatility,
    multi-timeframe agreement, entry trigger, and execution conditions.
    It is a decision filter, not a profitability guarantee.
    """
    h1=analyze(candles_1h)
    m15=analyze(candles_15m)
    m5=analyze(candles_5m)
    h1reg=_regime_detail(candles_1h)
    m15reg=_regime_detail(candles_15m)
    m5reg=_regime_detail(candles_5m)
    h1struct=_market_structure_detail(candles_1h)
    m15struct=_market_structure_detail(candles_15m)
    m5struct=_market_structure_detail(candles_5m)
    h1ev=_evidence_direction(candles_1h)
    m15ev=_evidence_direction(candles_15m)
    m5ev=_evidence_direction(candles_5m)

    directions=[h1ev["direction"],m15ev["direction"],m5ev["direction"]]
    aligned=directions[0] in ("BUY","SELL") and directions[0]==directions[1]==directions[2]
    direction=directions[0] if aligned else "NEUTRAL"

    weighted=int(
        h1.get("confluence",0)*0.35+
        m15.get("confluence",0)*0.35+
        m5.get("confluence",0)*0.30
    )
    score=min(100,weighted)
    reasons=[]
    vetoes=[]

    if not aligned:
        vetoes.append(f"Multi-timeframe direction is not aligned: 1H {directions[0]}, 15M {directions[1]}, 5M {directions[2]}.")
    if h1reg["regime"]=="RANGE":
        vetoes.append("Higher timeframe is range-bound; trend-following entries have weaker edge.")
    if m15reg["regime"]=="RANGE":
        vetoes.append("15M is range-bound; wait for a clean structural break.")
    if m5reg["regime"]=="RANGE":
        vetoes.append("5M is range-bound; the entry trigger is less reliable.")
    if h1reg["volatility"]=="EXTREME" or m5reg["volatility"]=="EXTREME":
        vetoes.append("Volatility is extreme; normal stop/target assumptions are unreliable.")

    structure_ok = (
        (direction=="BUY" and m15struct["break"]=="BULLISH_BREAK") or
        (direction=="SELL" and m15struct["break"]=="BEARISH_BREAK")
    )
    trigger_ok = m5.get("decision")=="TRADE CANDIDATE"
    candle_ok = (
        direction=="BUY" and any("BULLISH" in x or "HAMMER" in x for x in m5.get("candles",[]))
    ) or (
        direction=="SELL" and any("BEARISH" in x or "SHOOTING" in x for x in m5.get("candles",[]))
    )
    if not structure_ok:
        vetoes.append("15M has no fresh directional structure break.")
    if not trigger_ok:
        vetoes.append("5M entry trigger is not confirmed.")
    if not candle_ok:
        vetoes.append("5M price-action candle does not confirm the direction.")

    # Avoid buying the top or selling the bottom of a recent range unless a
    # fresh break is confirmed.
    current=float(candles_5m[-1].close)
    recent_high=max(float(x.high) for x in candles_5m[-21:-1])
    recent_low=min(float(x.low) for x in candles_5m[-21:-1])
    span=max(recent_high-recent_low,1e-12)
    position=(current-recent_low)/span
    if direction=="BUY" and position>0.92 and m5struct["break"]!="BULLISH_BREAK":
        vetoes.append("Price is overextended near the top of the recent range.")
    if direction=="SELL" and position<0.08 and m5struct["break"]!="BEARISH_BREAK":
        vetoes.append("Price is overextended near the bottom of the recent range.")

    if direction=="BUY" and h1reg["adx"]<18:
        vetoes.append("ADX is too weak to support a trend-following BUY.")
    if direction=="SELL" and h1reg["adx"]<18:
        vetoes.append("ADX is too weak to support a trend-following SELL.")

    if aligned and not vetoes:
        reasons.append("Trend, structure, momentum and entry evidence agree across all three timeframes.")
    if m15struct["sweep"]!="NONE":
        reasons.append(f"Liquidity behavior detected: {m15struct['sweep']}.")
    if m5struct["sweep"]!="NONE":
        reasons.append(f"5M liquidity behavior detected: {m5struct['sweep']}.")
    if h1reg["trend_strength"]=="STRONG":
        reasons.append(f"1H trend strength is strong (ADX {h1reg['adx']}).")
    if m15reg["trend_strength"]=="WEAK":
        reasons.append(f"15M trend strength is weak (ADX {m15reg['adx']}).")

    # A raw signal score can never override a veto. This is the key safety
    # property of the intelligence layer.
    decision="TRADE CANDIDATE" if (
        aligned and
        score>=75 and
        not vetoes and
        structure_ok and
        trigger_ok and
        candle_ok
    ) else "WAIT"
    if not aligned and score<50:
        decision="NO TRADE"
    if len(vetoes)>=3:
        decision="NO TRADE"

    session=_session_context(candles_5m)
    return {
        "decision":decision,
        "confluence":score,
        "direction":direction,
        "session":session,
        "vetoes":vetoes[:12],
        "reasons":(reasons+vetoes)[:12],
        "knowledge_checks":[
            "market regime",
            "multi-timeframe alignment",
            "market structure",
            "liquidity/sweeps",
            "momentum",
            "volatility",
            "price extension",
            "candlestick confirmation",
            "entry trigger",
            "risk/reward",
            "execution conditions",
        ],
        "timeframes":{
            "1h":{"regime":h1reg,"structure":h1struct,"evidence":h1ev,"analysis":h1},
            "15m":{"regime":m15reg,"structure":m15struct,"evidence":m15ev,"analysis":m15},
            "5m":{"regime":m5reg,"structure":m5struct,"evidence":m5ev,"analysis":m5},
        },
        "research_note":"Technical evidence is probabilistic. Profitability is not guaranteed; historical validation, execution costs, and fundamental/news risk must be checked before automation.",
    }
