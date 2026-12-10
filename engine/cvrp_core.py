"""Pure-Python CVRP input, distance, validation, and Clarke-Wright tools."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from math import floor, hypot
from time import perf_counter
from typing import Iterable, Sequence
import random


@dataclass(frozen=True)
class CVRPInstance:
    name: str
    coordinates: dict[int, tuple[float, float]]
    demands: dict[int, int]
    depot: int
    capacity: int
    edge_weight_type: str = "EUC_2D"

    @property
    def customers(self) -> tuple[int, ...]:
        return tuple(sorted(set(self.coordinates) - {self.depot}))


def read_vrp(source: str | Path) -> CVRPInstance:
    """Read a standard sectioned .vrp file, raising actionable plain-English errors."""
    try:
        raw = Path(source).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Could not read '{source}'. Check that the file exists and is readable.") from exc
    header: dict[str, str] = {}
    coords: dict[int, tuple[float, float]] = {}
    demands: dict[int, int] = {}
    depots: list[int] = []
    section = ""
    try:
        for line_no, line in enumerate(raw.splitlines(), 1):
            row = line.strip()
            if not row or row == "EOF":
                continue
            if row in {"NODE_COORD_SECTION", "DEMAND_SECTION", "DEPOT_SECTION"}:
                section = row
                continue
            if section == "NODE_COORD_SECTION":
                fields = row.split()
                if len(fields) < 3: raise ValueError(f"Line {line_no}: expected node ID and two coordinates.")
                node = int(fields[0]); xy = (float(fields[1]), float(fields[2]))
                if node in coords: raise ValueError(f"Line {line_no}: node ID {node} appears more than once in coordinates.")
                coords[node] = xy
            elif section == "DEMAND_SECTION":
                fields = row.split()
                if len(fields) < 2: raise ValueError(f"Line {line_no}: expected node ID and demand.")
                node = int(fields[0]); amount = int(fields[1])
                if node in demands: raise ValueError(f"Line {line_no}: node ID {node} appears more than once in demands.")
                demands[node] = amount
            elif section == "DEPOT_SECTION":
                node = int(row)
                if node != -1: depots.append(node)
            else:
                if ":" in row:
                    key, value = row.split(":", 1); header[key.strip().upper()] = value.strip()
        for required in ("DIMENSION", "CAPACITY", "EDGE_WEIGHT_TYPE"):
            if required not in header: raise ValueError(f"The file is missing the required {required} header.")
        if header["EDGE_WEIGHT_TYPE"].upper() != "EUC_2D":
            raise ValueError("Only EUC_2D edge weights are supported.")
        dimension = int(header["DIMENSION"]); capacity = int(header["CAPACITY"])
        if capacity <= 0: raise ValueError("Vehicle capacity must be a positive integer.")
        if len(depots) != 1: raise ValueError("The file must specify exactly one depot in DEPOT_SECTION.")
        depot = depots[0]
        if len(coords) != dimension or len(demands) != dimension:
            raise ValueError(f"DIMENSION is {dimension}, but found {len(coords)} coordinate rows and {len(demands)} demand rows.")
        if set(coords) != set(demands): raise ValueError("Coordinate and demand sections must contain the same node IDs.")
        if depot not in coords: raise ValueError(f"Depot ID {depot} has no coordinate row.")
        if any(d < 0 for d in demands.values()): raise ValueError("Demands cannot be negative.")
        if demands[depot] != 0: raise ValueError("The depot demand must be zero.")
        too_large = [str(i) for i in coords if i != depot and demands[i] > capacity]
        if too_large: raise ValueError("Customer demand exceeds vehicle capacity for node(s): " + ", ".join(too_large))
        return CVRPInstance(header.get("NAME", Path(source).stem), coords, demands, depot, capacity)
    except (ValueError, KeyError, IndexError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("Line ", "The ", "Only ", "Vehicle ", "DIMENSION ", "Coordinate ", "Depot ", "Demands ", "Customer ")):
            raise
        raise ValueError(f"Could not understand the .vrp file: {exc}") from exc


def distance_matrix(instance: CVRPInstance) -> tuple[tuple[int, ...], ...]:
    """Return distances in sorted node-ID order, rounded per EUC_2D edge rule."""
    ids = sorted(instance.coordinates)
    return tuple(tuple(floor(hypot(instance.coordinates[i][0]-instance.coordinates[j][0], instance.coordinates[i][1]-instance.coordinates[j][1]) + 0.5) for j in ids) for i in ids)


def route_distance(route: Sequence[int], instance: CVRPInstance) -> int:
    return sum(floor(hypot(instance.coordinates[a][0]-instance.coordinates[b][0], instance.coordinates[a][1]-instance.coordinates[b][1]) + 0.5) for a, b in zip(route, route[1:]))


def validate_solution(routes: Iterable[Sequence[int]], instance: CVRPInstance) -> dict:
    """Validate route coverage, depot legs, capacities, and recompute distance from coordinates."""
    routes = [list(r) for r in routes]
    errors: list[str] = []
    seen: list[int] = []
    total = 0
    for k, route in enumerate(routes, 1):
        if len(route) < 3 or route[0] != instance.depot or route[-1] != instance.depot:
            errors.append(f"Route {k} must start and end at depot {instance.depot} and serve a customer.")
            continue
        unknown = [n for n in route if n not in instance.coordinates]
        if unknown: errors.append(f"Route {k} contains unknown node ID(s): {unknown}."); continue
        customers = route[1:-1]
        if instance.depot in customers: errors.append(f"Route {k} visits the depot before its final stop.")
        seen.extend(customers)
        load = sum(instance.demands[n] for n in customers)
        if load > instance.capacity: errors.append(f"Route {k} load {load} exceeds capacity {instance.capacity}.")
        total += route_distance(route, instance)
    expected = set(instance.customers)
    repeated = sorted(n for n in set(seen) if seen.count(n) > 1)
    missing = sorted(expected - set(seen)); unexpected = sorted(set(seen) - expected)
    if repeated: errors.append(f"Customer(s) served more than once: {repeated}.")
    if missing: errors.append(f"Customer(s) not served: {missing}.")
    if unexpected: errors.append(f"Unexpected customer IDs: {unexpected}.")
    return {"feasible": not errors, "errors": errors, "cost": total, "vehicles": len(routes), "routes": routes}


def clarke_wright(instance: CVRPInstance, lam: float = 1.0) -> dict:
    """Construct routes with endpoint-only Clarke-Wright savings; lambda generalizes savings."""
    if lam < 0: raise ValueError("lambda must be non-negative.")
    customers = instance.customers
    d0 = {i: floor(hypot(instance.coordinates[i][0]-instance.coordinates[instance.depot][0], instance.coordinates[i][1]-instance.coordinates[instance.depot][1]) + .5) for i in customers}
    d = {(i,j): floor(hypot(instance.coordinates[i][0]-instance.coordinates[j][0], instance.coordinates[i][1]-instance.coordinates[j][1]) + .5) for i in customers for j in customers if i != j}
    savings = sorted(((d0[i]+d0[j]-lam*d[i,j], i, j) for i in customers for j in customers if i < j), key=lambda x: (-x[0], x[1], x[2]))
    routes: list[list[int]] = [[instance.depot, i, instance.depot] for i in customers]
    loads = {index: instance.demands[i] for index, i in enumerate(customers)}
    owner = {i: index for index, i in enumerate(customers)}
    for _, i, j in savings:
        ri, rj = owner[i], owner[j]
        if ri == rj: continue
        a, b = routes[ri], routes[rj]
        if loads[ri] + loads[rj] > instance.capacity: continue
        # Only the exposed endpoints of each route may be joined (either orientation).
        left = a[1:-1]; right = b[1:-1]
        if i not in (left[0], left[-1]) or j not in (right[0], right[-1]): continue
        if left[-1] != i: left.reverse()
        if right[0] != j: right.reverse()
        merged = left + right
        routes[ri] = [instance.depot] + merged + [instance.depot]
        routes[rj] = []
        loads[ri] += loads.pop(rj)
        for n in merged: owner[n] = ri
    result = validate_solution((r for r in routes if r), instance)
    result["lambda"] = lam
    return result


def solve(source: str | Path, lam: float = 1.0) -> dict:
    instance = read_vrp(source)
    start = perf_counter(); result = clarke_wright(instance, lam); elapsed = perf_counter() - start
    result["elapsed_seconds"] = elapsed
    return result


def neighbour_lists(instance: CVRPInstance, k: int = 20) -> dict[int, tuple[int, ...]]:
    """Return each customer's k closest other customers (ties by node ID)."""
    ids = instance.customers
    return {i: tuple(sorted((j for j in ids if j != i), key=lambda j: (_edge(instance, i, j), j))[:k]) for i in ids}


def _edge(instance: CVRPInstance, a: int, b: int) -> int:
    x1, y1 = instance.coordinates[a]; x2, y2 = instance.coordinates[b]
    return floor(hypot(x1-x2, y1-y2) + .5)


def _loads(routes, instance):
    return [sum(instance.demands[n] for n in r[1:-1]) for r in routes]


def _improve(routes, instance, neighbors, matrix, deadline):
    """Best-improvement descent over 2-opt, or-opt, relocate, swap, 2-opt*, cross-exchange."""
    # matrix row ordering follows sorted IDs; dictionary access avoids assumptions about contiguous IDs.
    dist = lambda a,b: matrix[a][b]
    routes = [list(r) for r in routes]
    while perf_counter() < deadline:
        best_delta = 0; best = None
        loads = _loads(routes, instance)
        # Moves limited by nearest-neighbour endpoints to avoid a quadratic all-pairs search.
        for ri, r in enumerate(routes):
            if perf_counter() >= deadline: return routes
            n = len(r)-2
            for a in range(1,n+1):
                u = r[a]
                # intra-route 2-opt
                for v in neighbors[u]:
                    if v not in r[a+1:-1]: continue
                    b = r.index(v, a+1, len(r)-1)
                    cand = r[:a] + list(reversed(r[a:b+1])) + r[b+1:]
                    delta = sum(dist(x,y) for x,y in zip(cand,cand[1:]))-sum(dist(x,y) for x,y in zip(r,r[1:]))
                    if delta < best_delta: best_delta,best=delta,(ri,ri,cand,None)
                # relocate / or-opt chains of 1..3 customers within the route
                for length in (1,2,3):
                    if a+length-1>n: continue
                    chain=r[a:a+length]
                    for pos in range(1,n+2):
                        if a <= pos <= a+length: continue
                        reduced=r[:a]+r[a+length:]
                        ins=pos if pos<a else pos-length
                        cand=reduced[:ins]+chain+reduced[ins:]
                        delta=sum(dist(x,y) for x,y in zip(cand,cand[1:]))-sum(dist(x,y) for x,y in zip(r,r[1:]))
                        if delta<best_delta: best_delta,best=delta,(ri,ri,cand,None)
            # inter-route relocate, swap, 2-opt*, cross-exchange
            for rj in range(ri+1,len(routes)):
                if perf_counter() >= deadline: return routes
                q=routes[rj]; m=len(q)-2
                old=sum(dist(x,y) for x,y in zip(r,r[1:]))+sum(dist(x,y) for x,y in zip(q,q[1:]))
                for ai in range(1,n+1):
                    if perf_counter() >= deadline: return routes
                    x=r[ai]
                    for bj in range(1,m+1):
                        y=q[bj]
                        if y not in neighbors[x] and x not in neighbors[y]: continue
                        # relocate x into q, and symmetric relocate y into r
                        for pos in range(1,m+2):
                            nr=r[:ai]+r[ai+1:]; nq=q[:pos]+[x]+q[pos:]
                            if loads[rj]+instance.demands[x] <= instance.capacity and loads[ri]-instance.demands[x] > 0:
                                delta=sum(dist(a,b) for a,b in zip(nr,nr[1:]))+sum(dist(a,b) for a,b in zip(nq,nq[1:]))-old
                                if delta<best_delta: best_delta,best=delta,(ri,rj,nr,nq)
                        # swap
                        if loads[ri]-instance.demands[x]+instance.demands[y] <= instance.capacity and loads[rj]-instance.demands[y]+instance.demands[x] <= instance.capacity:
                            nr=r.copy(); nq=q.copy(); nr[ai],nq[bj]=y,x
                            delta=sum(dist(a,b) for a,b in zip(nr,nr[1:]))+sum(dist(a,b) for a,b in zip(nq,nq[1:]))-old
                            if delta<best_delta: best_delta,best=delta,(ri,rj,nr,nq)
                # 2-opt*: exchange route tails at every cut; cross-exchange swaps short segments
                for ai in range(1,n+1):
                    if perf_counter() >= deadline: return routes
                    for bj in range(1,m+1):
                        if perf_counter() >= deadline: return routes
                        nr=r[:ai]+q[bj:-1]+[instance.depot]; nq=q[:bj]+r[ai:-1]+[instance.depot]
                        if nr[1:-1] and nq[1:-1] and sum(instance.demands[t] for t in nr[1:-1])<=instance.capacity and sum(instance.demands[t] for t in nq[1:-1])<=instance.capacity:
                            delta=sum(dist(a,b) for a,b in zip(nr,nr[1:]))+sum(dist(a,b) for a,b in zip(nq,nq[1:]))-old
                            if delta<best_delta: best_delta,best=delta,(ri,rj,nr,nq)
                        for la in (1,2,3):
                            for lb in (1,2,3):
                                if ai+la>n+1 or bj+lb>m+1: continue
                                nr=r[:ai]+q[bj:bj+lb]+r[ai+la:]; nq=q[:bj]+r[ai:ai+la]+q[bj+lb:]
                                if not nr[1:-1] or not nq[1:-1]: continue
                                if sum(instance.demands[t] for t in nr[1:-1])>instance.capacity or sum(instance.demands[t] for t in nq[1:-1])>instance.capacity: continue
                                delta=sum(dist(a,b) for a,b in zip(nr,nr[1:]))+sum(dist(a,b) for a,b in zip(nq,nq[1:]))-old
                                if delta<best_delta: best_delta,best=delta,(ri,rj,nr,nq)
        if best is None: break
        i,j,ra,rb=best
        routes[i]=ra
        if i==j: continue
        routes[j]=rb
        routes=[r for r in routes if len(r)>2]
    return routes


def iterated_local_search(instance: CVRPInstance, budget_seconds: float = 30.0, seed: int = 42, k: int = 20) -> dict:
    """Clarke-Wright seed, neighborhood descent, ruin/recreate ILS with SA acceptance."""
    if budget_seconds <= 0: raise ValueError("Time budget must be positive.")
    start=perf_counter(); deadline=start+budget_seconds; rng=random.Random(seed)
    ids=sorted(instance.coordinates); matrix={i:dict(zip(ids,row)) for i,row in zip(ids,distance_matrix(instance))}
    neighbors=neighbour_lists(instance,k)
    current=clarke_wright(instance)["routes"]
    current=_improve(current,instance,neighbors,matrix,deadline)
    current_eval=validate_solution(current,instance)
    best=[list(r) for r in current]; best_cost=current_eval["cost"]
    trace=[(perf_counter()-start,best_cost)]
    temp=max(1.0,best_cost*.015)
    while perf_counter()<deadline:
        candidate=[list(r) for r in current]
        if candidate and rng.random()<.5:
            route=candidate.pop(rng.randrange(len(candidate))); removed=route[1:-1]
        else:
            pool=[n for r in candidate for n in r[1:-1]]
            if not pool: break
            anchor=rng.choice(pool); nearby=list(neighbors[anchor])
            removed=set([anchor]+[n for n in nearby if rng.random()<.12][:max(2,len(pool)//30)])
            candidate=[[n for n in r[1:-1] if n not in removed] for r in candidate]
            candidate=[[instance.depot]+r+[instance.depot] for r in candidate if r]
            removed=list(removed)
        rng.shuffle(removed)
        for node in removed:
            choices=[]
            for ri,r in enumerate(candidate):
                load=sum(instance.demands[x] for x in r[1:-1])
                if load+instance.demands[node]>instance.capacity: continue
                for pos in range(1,len(r)):
                    delta=_edge(instance,r[pos-1],node)+_edge(instance,node,r[pos])-_edge(instance,r[pos-1],r[pos])
                    choices.append((delta,ri,pos))
            if choices:
                _,ri,pos=min(choices); candidate[ri].insert(pos,node)
            else: candidate.append([instance.depot,node,instance.depot])
        candidate=_improve(candidate,instance,neighbors,matrix,deadline)
        checked=validate_solution(candidate,instance)
        if not checked["feasible"]: continue
        delta=checked["cost"]-current_eval["cost"]
        if delta<=0 or rng.random()<__import__('math').exp(-delta/max(temp,1e-9)):
            current=candidate; current_eval=checked
        temp=max(.2,temp*.9995)
        if checked["cost"]<best_cost:
            best=[list(r) for r in candidate]; best_cost=checked["cost"]
            trace.append((perf_counter()-start,best_cost))
    final=validate_solution(best,instance)
    if not final["feasible"]: raise RuntimeError("Internal error: returned best solution failed validation.")
    final.update(elapsed_seconds=perf_counter()-start, best_trace=trace, seed=seed)
    return final
