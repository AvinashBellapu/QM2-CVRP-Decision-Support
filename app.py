import csv
import io
import math
import time
from dataclasses import replace
from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from engine.cvrp_core import CVRPInstance, iterated_local_search, validate_solution, route_distance

st.set_page_config(page_title="CVRP Studio", layout="wide")
st.markdown(f"<style>{Path(__file__).with_name('studio.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

CORAL = "#f1a28e"
SAGE = "#b4c9ae"
YELLOW = "#ede1a3"
BLUE = "#b2cbd9"
COLORS = [BLUE, YELLOW, CORAL, SAGE, "#c7b5d7", "#d3b391"]
CHART_BG = "#202024"
CHART_TEXT = "#ded8cd"
PLOT_CONFIG = {"displayModeBar": False}

def csv_instance(raw,name):
    try:
        rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        if not rows: raise ValueError("The CSV is empty or has no header row.")
        keys={k.strip().lower().replace(" ","_"):k for k in rows[0] if k}
        def col(*opts): return next((keys[o] for o in opts if o in keys),None)
        idc,xc,yc,dc,cc=col("id","node_id","customer_id"),col("x","x_coord"),col("y","y_coord"),col("demand","quantity"),col("capacity","vehicle_capacity")
        depotc=col("is_depot","depot")
        if not all((idc,xc,yc,dc,cc)): raise ValueError("CSV needs id, x, y, demand, and capacity columns.")
        coords,demands,caps,depots={},{},set(),[]
        for row in rows:
            i=int(row[idc]); coords[i]=(float(row[xc]),float(row[yc])); demands[i]=int(float(row[dc]))
            if row.get(cc,"").strip(): caps.add(int(float(row[cc])))
            marked=row.get(depotc,"").strip().lower() in {"1","true","yes","depot"} if depotc else False
            if marked or (not depotc and demands[i]==0): depots.append(i)
        if len(coords)!=len(rows): raise ValueError("Every node ID must appear only once.")
        if len(caps)!=1: raise ValueError("Use one consistent vehicle capacity in the capacity column.")
        if len(set(depots))!=1: raise ValueError("Mark exactly one depot, or use one zero-demand depot row.")
        depot=depots[0]; cap=caps.pop()
        if cap<=0 or any(d<0 for d in demands.values()): raise ValueError("Capacity must be positive and demands cannot be negative.")
        if any(demands[n]>cap for n in coords if n!=depot): raise ValueError("A customer demand exceeds vehicle capacity.")
        return CVRPInstance(name,coords,demands,depot,cap)
    except ValueError: raise
    except Exception as exc: raise ValueError("Could not read this CSV. Check headers and numeric values.") from exc

def vrp_instance(raw,name):
    try:
        h,xy,d,dep,sec={},{},{},[],""
        for line in raw.decode("utf-8-sig").splitlines():
            s=line.strip()
            if not s or s=="EOF": continue
            if s in {"NODE_COORD_SECTION","DEMAND_SECTION","DEPOT_SECTION"}: sec=s; continue
            if sec=="NODE_COORD_SECTION":
                a=s.split(); xy[int(a[0])]=(float(a[1]),float(a[2]))
            elif sec=="DEMAND_SECTION":
                a=s.split(); d[int(a[0])]=int(a[1])
            elif sec=="DEPOT_SECTION":
                n=int(s)
                if n!=-1: dep.append(n)
            elif ":" in s:
                k,v=s.split(":",1); h[k.strip().upper()]=v.strip()
        if h.get("EDGE_WEIGHT_TYPE","").upper()!="EUC_2D" or len(dep)!=1 or not xy or set(xy)!=set(d): raise ValueError("Use a compatible single-depot EUC_2D CVRP file.")
        cap=int(h["CAPACITY"]); depot=dep[0]
        if len(xy)!=int(h["DIMENSION"]): raise ValueError("Declared dimension does not match the node rows.")
        if d[depot]!=0 or cap<=0 or any(v<0 or v>cap for i,v in d.items() if i!=depot): raise ValueError("Depot demand must be zero; customer demands must fit positive capacity.")
        return CVRPInstance(h.get("NAME",name),xy,d,depot,cap)
    except ValueError: raise
    except Exception as exc: raise ValueError("Could not read this VRP file. Check headers and data sections.") from exc

def map_fig(inst,routes):
    fig=go.Figure()
    for j,r in enumerate(routes):
        color = COLORS[j % len(COLORS)]
        fig.add_trace(go.Scatter(
            x=[inst.coordinates[n][0] for n in r], y=[inst.coordinates[n][1] for n in r],
            mode="lines+markers", line={"color": color, "width": 1.6},
            marker={"color": color, "size": 4}, hovertemplate="Customer stop<extra>Route</extra>",
            showlegend=False,
        ))
    x,y=inst.coordinates[inst.depot]
    fig.add_trace(go.Scatter(x=[x], y=[y], mode="markers", marker={"size": 13, "symbol": "diamond", "color": YELLOW, "line": {"color": CHART_BG, "width": 2}}, hovertemplate="Depot<extra></extra>", showlegend=False))
    fig.update_layout(height=380, margin={"l": 8, "r": 8, "t": 8, "b": 8},
                      paper_bgcolor=CHART_BG, plot_bgcolor=CHART_BG,
                      xaxis={"visible": False}, yaxis={"visible": False, "scaleanchor": "x", "scaleratio": 1})
    return fig

def conv_fig(trace):
    f=go.Figure(go.Scatter(x=[p[0] for p in trace],y=[p[1] for p in trace],mode="lines+markers",line={"color":BLUE,"shape":"hv"},marker={"color":CORAL}))
    f.update_layout(height=250,margin={"l":5,"r":5,"t":5,"b":5},paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor=CHART_BG,font_color=CHART_TEXT,xaxis_title="Time (s)",yaxis_title="Best distance")
    f.update_xaxes(gridcolor="#39383e")
    f.update_yaxes(gridcolor="#39383e")
    return f

def derive_scenario(inst, capacity, demand_scale, removed, additions):
    coords={n:xy for n,xy in inst.coordinates.items() if n not in removed}
    demands={n:d for n,d in inst.demands.items() if n not in removed}
    for n in list(demands):
        if n!=inst.depot: demands[n]=max(1,round(demands[n]*demand_scale))
    for row in additions:
        if pd.isna(row.get("X")) or pd.isna(row.get("Y")) or pd.isna(row.get("Demand")): continue
        n=max(coords)+1
        coords[n]=(float(row["X"]),float(row["Y"])); demands[n]=int(row["Demand"])
    return CVRPInstance(inst.name+" scenario",coords,demands,inst.depot,int(capacity))

def geometric_lower_bound(inst):
    """MST edge sum is a valid lower bound on any depot-connected tour network."""
    nodes=list(inst.coordinates); seen={nodes[0]}; total=0
    while len(seen)<len(nodes):
        best=None
        for a in seen:
            for b in nodes:
                if b in seen: continue
                dx=inst.coordinates[a][0]-inst.coordinates[b][0]; dy=inst.coordinates[a][1]-inst.coordinates[b][1]
                edge=int((dx*dx+dy*dy)**.5+.5)
                if best is None or edge<best[0]: best=(edge,b)
        total+=best[0]; seen.add(best[1])
    return total

def savings_replay(inst, lam=1.0):
    """Return sorted savings and a snapshot after each accepted Clarke-Wright merge."""
    depot=inst.coordinates[inst.depot]
    def d(a,b):
        x1,y1=inst.coordinates[a]; x2,y2=inst.coordinates[b]
        return int(((x1-x2)**2+(y1-y2)**2)**.5+.5)
    customers=list(inst.customers)
    ranked=sorted(((d(inst.depot,i)+d(inst.depot,j)-lam*d(i,j),i,j) for x,i in enumerate(customers) for j in customers[x+1:]),key=lambda z:(-z[0],z[1],z[2]))
    routes=[[inst.depot,n,inst.depot] for n in customers]
    loads={i:inst.demands[n] for i,n in enumerate(customers)}; owner={n:i for i,n in enumerate(customers)}
    active={i:r for i,r in enumerate(routes)}; snapshots=[[r[:] for r in routes]]; accepted=[]
    for saving,i,j in ranked:
        ri,rj=owner[i],owner[j]
        if ri==rj or ri not in active or rj not in active or loads[ri]+loads[rj]>inst.capacity: continue
        a,b=active[ri][1:-1],active[rj][1:-1]
        if i not in (a[0],a[-1]) or j not in (b[0],b[-1]): continue
        if a[-1]!=i: a.reverse()
        if b[0]!=j: b.reverse()
        joined=[inst.depot]+a+b+[inst.depot]
        active[ri]=joined; del active[rj]; loads[ri]+=loads.pop(rj)
        for n in a+b: owner[n]=ri
        accepted.append((saving,i,j)); snapshots.append([r[:] for r in active.values()])
    top=[{"Savings":round(s,2),"Customer i":i,"Customer j":j,"Merged":(s,i,j) in accepted} for s,i,j in ranked[:20]]
    return top,snapshots,accepted

for key,val in {"upload_bytes":None,"filename":None,"instance":None,"solution":None,"scenario":None,"sensitivity":None,"upload_error":None}.items():
    if key not in st.session_state: st.session_state[key]=val
st.markdown("""
<div class="studio-masthead">
  <span class="studio-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
  <span class="studio-wordmark">CVRP Studio</span>
  <span class="studio-discipline">Operations research</span>
</div>
<section class="studio-hero">
  <div>
    <div class="studio-kicker">Route planning lab</div>
    <h1>Capacitated vehicle routing</h1>
    <p>Plan deliveries from one depot, then see how changes in demand or vehicle capacity affect your routes.</p>
  </div>
  <div class="studio-illustration" aria-hidden="true">
    <i class="studio-orbit sage"></i><i class="studio-orbit blue"></i><i class="studio-orbit coral"></i>
    <i class="studio-depot"></i>
  </div>
</section>
""", unsafe_allow_html=True)
tabs=st.tabs(["Plan","Scenario Lab","Sensitivity","How it works","Data"])
with tabs[0]:
    setup, summary = st.columns([1.5, 1])
    with setup, st.container(border=True):
        st.subheader("Problem setup")
        up = st.file_uploader("Load CVRP input", help="Upload a standard EUC_2D VRP file or a CSV with id, x, y, demand and capacity.")
        if up is not None:
            raw = up.getvalue()
            if raw != st.session_state.upload_bytes or up.name != st.session_state.filename:
                st.session_state.upload_bytes = raw
                st.session_state.filename = up.name
                for key in ("instance", "solution", "scenario", "sensitivity", "upload_error", "merge_replay"):
                    st.session_state.pop(key, None)
                try:
                    if b"NODE_COORD_SECTION" in raw and b"DEPOT_SECTION" in raw:
                        instance = vrp_instance(raw, up.name)
                    else:
                        instance = csv_instance(raw, up.name)
                    if not instance.customers:
                        raise ValueError("Include at least one customer.")
                    if any(not math.isfinite(value) for xy in instance.coordinates.values() for value in xy):
                        raise ValueError("Each coordinate must be a finite number.")
                    st.session_state.instance = instance
                except (ValueError, OverflowError) as exc:
                    message = str(exc) if exc.args and not isinstance(exc, (UnicodeError, OverflowError)) else ""
                    if not message or message.startswith(("invalid literal", "could not convert")):
                        message = "Check that IDs, coordinates, demand and capacity are numbers in a supported VRP or CSV file."
                    st.session_state.upload_error = f"Couldn’t load this file. {message}"
        elif st.session_state.upload_bytes is not None:
            for key in ("upload_bytes", "filename", "instance", "solution", "scenario", "sensitivity", "upload_error", "merge_replay"):
                st.session_state.pop(key, None)
        if st.session_state.get("upload_error"):
            st.error(st.session_state.upload_error)
    inst = st.session_state.get("instance")
    sol = st.session_state.get("solution")
    with summary, st.container(border=True):
        if inst is None:
            st.markdown("#### Input format")
            st.write("Use one depot and one vehicle capacity. In a CSV, mark the depot with `is_depot` or give it the only zero demand.")
        else:
            st.markdown("#### Instance summary")
            st.caption(inst.name)
            customers, capacity = st.columns(2)
            customers.metric("Customers", len(inst.customers))
            capacity.metric("Capacity", inst.capacity)
    if inst is not None:
        if st.button("Run optimization", type="primary", key="solve-plan", help="Uses a 30 second search budget."):
            progress=st.progress(0,text="Starting route search…")
            with st.spinner("Searching for a feasible plan (up to 30 seconds)…"):
                result=iterated_local_search(inst,30,42)
            check=validate_solution(result["routes"],inst)
            if check["feasible"]: st.session_state.solution=result; sol=result
            progress.progress(100,text="Finished · solution validated")
        if sol:
            v=validate_solution(sol["routes"],inst)
            if not v["feasible"]: st.error("Saved plan failed validation.")
            else:
                rows=[]
                for j,r in enumerate(sol["routes"],1):
                    load=sum(inst.demands[n] for n in r[1:-1])
                    rows.append({"Vehicle":j,"Customers":len(r)-2,"Load":load,"Capacity":inst.capacity,"Load %":load/inst.capacity*100,"Distance":route_distance(r,inst),"Visit sequence":" → ".join(map(str,r))})
                df=pd.DataFrame(rows); cols=st.columns(4)
                cols[0].metric("Total distance","{:,}".format(v["cost"])); cols[1].metric("Vehicles",v["vehicles"])
                cols[2].metric("Average load","{:.1f}%".format(df["Load %"].mean())); cols[3].metric("Gap to best-known","N/A",help="Requirements file has no numeric reference cost.")
                a,b=st.columns([1.6,1])
                with a, st.container(border=True):
                    st.markdown("#### Route schematic")
                    st.plotly_chart(map_fig(inst, sol["routes"]), theme=None, config=PLOT_CONFIG, key="plan-map")
                    st.caption("Diamond marks the depot. Each line represents a vehicle’s route.")
                with b, st.container(border=True):
                    st.markdown("#### Search convergence")
                    st.plotly_chart(conv_fig(sol.get("best_trace", [])), theme=None, config=PLOT_CONFIG)
                    st.caption("{:.2f}s · {} recorded best points".format(sol["elapsed_seconds"],len(sol.get("best_trace",[]))))
                    under = df[df["Load %"] < 60]
                    if len(under):
                        vehicles = ", ".join(str(int(n)) for n in under["Vehicle"])
                        insight = f"{len(under)} of {len(df)} routes run under 60% capacity. Review vehicles {vehicles}."
                    else:
                        insight = "Every route is at least 60% full."
                    st.markdown(f'<div class="studio-callout"><strong>Fleet utilization</strong><p>{insight}</p></div>', unsafe_allow_html=True)
                st.markdown("#### Route roster")
                st.download_button("Download route roster CSV",df.to_csv(index=False).encode(),"route_roster.csv","text/csv")
                for _,r in df.iterrows():
                    with st.container(border=True):
                        st.markdown("**Vehicle {}** · {} distance · {} / {} load · {} customers".format(int(r.Vehicle),int(r.Distance),int(r.Load),inst.capacity,int(r.Customers)))
                        st.progress(min(1,float(r["Load %"])/100),text="{:.1f}% capacity".format(r["Load %"]))
                        st.caption(r["Visit sequence"])
                st.markdown("#### Goal seek")
                g1,g2,g3=st.columns(3)
                goal=g1.selectbox("Target",["Save vehicles","Save distance"])
                amount=g2.number_input("Target saving",min_value=1,value=1,step=1,key="goal_amount")
                limit=g3.slider("Maximum capacity increase",5,100,20,key="goal_limit")
                if st.button("Find smallest capacity increase",key="goal_seek"):
                    maxcap=math.ceil(inst.capacity*(1+limit/100)); total=sum(inst.demands[n] for n in inst.customers)
                    mst=geometric_lower_bound(inst); impossible=False
                    if goal=="Save vehicles" and v["vehicles"]-int(amount)<math.ceil(total/maxcap): impossible=True
                    if goal=="Save distance" and v["cost"]-int(amount)<mst: impossible=True
                    if impossible:
                        st.warning("Provably impossible within the limit: the requested target is below a valid lower bound at maximum capacity {}.".format(maxcap))
                    else:
                        seekbar=st.progress(0); status=st.empty(); found=None
                        candidates=range(inst.capacity+1,maxcap+1)
                        started=time.monotonic(); cap_values=list(candidates)
                        for ix,trialcap in enumerate(cap_values):
                            remaining=2.5-(time.monotonic()-started)
                            if remaining<=0: break
                            trial=replace(inst,capacity=trialcap)
                            trial_result=iterated_local_search(trial,min(0.5,remaining),42)
                            improved=(v["vehicles"]-trial_result["vehicles"]>=amount) if goal=="Save vehicles" else (v["cost"]-trial_result["cost"]>=amount)
                            status.write("Checked capacity {} · {} of {}".format(trialcap,ix+1,len(cap_values)))
                            seekbar.progress((ix+1)/max(1,len(cap_values)))
                            if improved:
                                found=(trialcap,trial_result); break
                        if found:
                            status.success("Smallest tested capacity increase: {} → {} (+{}). Distance {:,}; vehicles {}.".format(inst.capacity,found[0],found[0]-inst.capacity,found[1]["cost"],found[1]["vehicles"]))
                        else:
                            st.info("Search did not find one within the capacity range and 2.5-second search limit.")
with tabs[1]:
    st.subheader("Scenario Lab")
    if inst is None: st.info("Upload a CVRP file to explore scenarios.")
    else:
        minimum=max(1,max(inst.demands[n] for n in inst.customers))
        cap=st.number_input("Vehicle capacity",min_value=minimum,value=inst.capacity,step=1,key="scenario_capacity")
        scale=st.slider("Scale every customer demand",0.1,2.0,1.0,0.05,key="scenario_scale")
        removable=st.multiselect("Remove customers",list(inst.customers),key="scenario_remove")
        st.caption("Add customers by entering coordinates and demand. Defaults are derived from this upload.")
        meanx=sum(x for x,y in inst.coordinates.values())/len(inst.coordinates)
        meany=sum(y for x,y in inst.coordinates.values())/len(inst.coordinates)
        meand=max(1,round(sum(inst.demands[n] for n in inst.customers)/len(inst.customers)))
        add_df=st.data_editor(pd.DataFrame(columns=["X","Y","Demand"]),num_rows="dynamic",use_container_width=True,
            column_config={"X":st.column_config.NumberColumn(default=meanx),"Y":st.column_config.NumberColumn(default=meany),"Demand":st.column_config.NumberColumn(default=meand,min_value=1,max_value=int(cap))},key="scenario_add")
        if st.button("Re-solve scenario", type="primary", key="scenario_solve"):
            try:
                scenario=derive_scenario(inst,cap,scale,removable,add_df.to_dict("records"))
                if any(scenario.demands[n]>scenario.capacity for n in scenario.customers): raise ValueError("Scaled or added demand exceeds scenario capacity.")
                with st.spinner("Solving scenario (up to 30 seconds)…"): result=iterated_local_search(scenario,30,42)
                if not validate_solution(result["routes"],scenario)["feasible"]: raise ValueError("Scenario solution failed validation.")
                st.session_state.scenario=(scenario,result)
            except ValueError as exc: st.error(str(exc))
        scenario_state=st.session_state.get("scenario")
        if scenario_state and sol:
            sc,sr=scenario_state
            base=validate_solution(sol["routes"],inst)
            left,right=st.columns(2)
            with left, st.container(border=True):
                st.markdown("#### Baseline")
                st.metric("Distance", "{:,}".format(base["cost"])); st.metric("Vehicles",base["vehicles"])
                st.caption("Capacity {} · {} customers".format(inst.capacity,len(inst.customers)))
            with right, st.container(border=True):
                st.markdown("#### Scenario")
                st.metric("Distance", "{:,}".format(sr["cost"]),"{:+,}".format(sr["cost"]-base["cost"]))
                st.metric("Vehicles",sr["vehicles"],"{:+}".format(sr["vehicles"]-base["vehicles"]))
                st.caption("Capacity {} · {} customers · demand scale {:.0%}".format(sc.capacity,len(sc.customers),scale))
        elif scenario_state:
            st.info("Solve a baseline plan in the Plan tab to enable side-by-side comparison.")
            st.write("Scenario distance: {:,} · vehicles: {}".format(scenario_state[1]["cost"],scenario_state[1]["vehicles"]))
with tabs[2]:
    st.subheader("Sensitivity")
    if inst is None: st.info("Upload a CVRP file to compare settings.")
    else:
        st.caption("One factor changes at a time. Each sensitivity solve uses a 0.2-second search budget; runs start only when requested.")
        if st.button("Run ±10% / ±20% sensitivity", type="primary"):
            base=sol or iterated_local_search(inst,0.2,42)
            records=[]; cases=[("Capacity",p,1.0) for p in (-.2,-.1,.1,.2)]+[("Demand",0,1+p) for p in (-.2,-.1,.1,.2)]
            bar=st.progress(0); status=st.empty()
            for i,(factor,change,dscale) in enumerate(cases):
                cap2=round(inst.capacity*(1+change)) if factor=="Capacity" else inst.capacity
                changed=replace(inst,capacity=cap2,demands={n:(0 if n==inst.depot else max(1,round(d*dscale))) for n,d in inst.demands.items()})
                label="{} {:+.0%}".format(factor,change if factor=="Capacity" else dscale-1)
                if changed.capacity < max(changed.demands[n] for n in changed.customers) or max(changed.demands[n] for n in changed.customers)>changed.capacity:
                    records.append({"Factor":factor,"Change":label,"Cost":None,"Vehicles":None,"Cost change":None,"Time (s)":0.0})
                else:
                    result=iterated_local_search(changed,0.2,42)
                    records.append({"Factor":factor,"Change":label,"Cost":result["cost"],"Vehicles":result["vehicles"],"Cost change":result["cost"]-base["cost"],"Time (s)":result["elapsed_seconds"]})
                status.write("Completed {} of {} sensitivity runs".format(i+1,len(cases))); bar.progress((i+1)/len(cases))
            st.session_state.sensitivity={"rows":pd.DataFrame(records),"base_cost":base["cost"],"base_vehicles":base["vehicles"]}
        sensitivity=st.session_state.get("sensitivity")
        if sensitivity:
            frame=sensitivity["rows"]
            chart_cases = frame.dropna(subset=["Cost change"])
            tornado=go.Figure(go.Bar(x=chart_cases["Cost change"],y=chart_cases["Change"],orientation="h",marker_color=[SAGE if v<=0 else CORAL for v in chart_cases["Cost change"]]))
            tornado.update_layout(title="Cost swing from baseline",height=360,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor=CHART_BG,font_color=CHART_TEXT,xaxis_title="Distance change",yaxis_title="")
            tornado.update_xaxes(gridcolor="#39383e", zerolinecolor=CHART_TEXT)
            st.plotly_chart(tornado, theme=None, config=PLOT_CONFIG)
            curve=go.Figure(); curve.add_trace(go.Scatter(x=frame["Change"],y=frame["Cost"],name="Distance",mode="lines+markers",line={"color":BLUE})); curve.add_trace(go.Scatter(x=frame["Change"],y=frame["Vehicles"],name="Vehicles",mode="lines+markers",yaxis="y2",line={"color":YELLOW}))
            curve.update_layout(title="Sensitivity curves",height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor=CHART_BG,font_color=CHART_TEXT,yaxis={"title":"Distance","gridcolor":"#39383e"},yaxis2={"title":"Vehicles","overlaying":"y","side":"right","showgrid":False})
            st.plotly_chart(curve, theme=None, config=PLOT_CONFIG)
            st.markdown("#### Swing table")
            st.dataframe(frame.sort_values("Cost change",key=lambda s:s.abs(),ascending=False),use_container_width=True,hide_index=True)
with tabs[3]:
    st.subheader("How it works")
    st.markdown("""
<ol class="studio-method">
  <li><strong>Initialize</strong><span>Start with one route per customer.</span></li>
  <li><strong>Calculate</strong><span>Find the savings for each pair.</span></li>
  <li><strong>Rank</strong><span>Consider the largest savings first.</span></li>
  <li><strong>Merge</strong><span>Join eligible endpoints within capacity.</span></li>
  <li><strong>Improve</strong><span>Search for a shorter feasible plan.</span></li>
</ol>
""", unsafe_allow_html=True)
    st.markdown("**Savings formula**\n\nFor customer pair i,j, Clarke–Wright savings are **s(i,j) = d(0,i) + d(0,j) − λ·d(i,j)**. Here 0 denotes the depot, each d is the rounded EUC_2D edge distance, and λ defaults to 1. Candidate pairs are examined from largest savings down. A merge is accepted only when both customers are exposed route endpoints, they belong to different routes, and combined demand fits capacity.")
    if inst is None:
        st.info("Upload a CVRP file to see its savings and merge replay.")
    else:
        top,snapshots,accepted=savings_replay(inst)
        st.markdown("#### Highest savings pairs")
        st.dataframe(pd.DataFrame(top),use_container_width=True,hide_index=True)
        st.markdown("#### Clarke–Wright merge replay")
        step=st.slider("Accepted merge",0,len(accepted),len(accepted),key="merge_replay") if accepted else 0
        st.caption("Step {} of {} accepted merges · {} routes remain".format(step,len(accepted),len(snapshots[step])))
        if step:
            saving,i,j=accepted[step-1]
            st.write("Merged customers {} and {} at savings {:.2f}.".format(i,j,saving))
        replay_routes=snapshots[step]
        st.plotly_chart(map_fig(inst,replay_routes), theme=None, config=PLOT_CONFIG, key="savings-replay-map")
    st.markdown("#### Metric definitions")
    definitions=pd.DataFrame([
        ("Total distance / Cost","Sum of rounded EUC_2D edge distances across all route legs, including depot returns."),
        ("Vehicles","Count of nonempty routes in the returned plan."),
        ("Average load %","Arithmetic mean of each vehicle route's demand divided by capacity."),
        ("Gap to best-known","100 × (plan distance − reference distance) / reference distance; unavailable when no reference is supplied."),
        ("Route load","Sum of customer demands assigned to one route."),
        ("Load % / utilization","Route load divided by vehicle capacity, shown as a percentage."),
        ("Customers","Number of customer stops in a route, excluding its depot start and end."),
        ("Scenario distance change","Scenario distance minus baseline distance; negative is a shorter plan."),
        ("Cost change / swing","Sensitivity case distance minus baseline distance."),
        ("Vehicles change","Sensitivity/scenario vehicle count minus baseline count; negative uses fewer vehicles."),
        ("Goal-seek target saving","Requested baseline-minus-candidate reduction in vehicles or distance."),
        ("Runtime","Elapsed time reported by the engine optimization call."),
        ("Best-so-far points","Elapsed time and best feasible distance recorded when a new best is found."),
        ("Capacity","Maximum allowed total demand on one vehicle route."),
        ("Demand scale","Multiplier applied to every customer demand in a scenario."),
        ("Sensitivity change","Percentage increase or decrease applied to one factor at a time."),
        ("Savings","Depot-edge distance avoided by joining two customers, adjusted by lambda."),
        ("Feasibility","All customers appear once, route depot legs are valid, and no route exceeds capacity."),
    ],columns=["Metric","Definition"])
    st.dataframe(definitions,use_container_width=True,hide_index=True)
    st.markdown("**Search:** Clarke–Wright construction and capacity-feasible local search with ruin-and-recreate and annealing-style acceptance. Default seed 42; 30-second budget.\n\n**Input/privacy:** CVRP coordinates, demand, depot and capacity come from the uploaded file. Upload bytes stay in session state; no user-data cache or disk write.")
with tabs[4]:
    st.subheader("Data")
    if inst is None: st.info("Upload an input file to inspect its data.")
    else:
        data=[{"Node ID":n,"X":inst.coordinates[n][0],"Y":inst.coordinates[n][1],"Demand":inst.demands[n],"Role":"Depot" if n==inst.depot else "Customer"} for n in sorted(inst.coordinates)]
        st.dataframe(pd.DataFrame(data),use_container_width=True,hide_index=True)
        st.caption("{} · {} nodes · depot {} · capacity {}".format(st.session_state.filename,len(data),inst.depot,inst.capacity))

