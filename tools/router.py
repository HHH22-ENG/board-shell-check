# -*- coding: utf-8 -*-
"""双层 A* 迷宫布线器（源自 lceda-pcb-layout，适配本项目板框）。"""
import argparse, json, io, math, heapq, os, sys
from collections import defaultdict

_ap = argparse.ArgumentParser()
_ap.add_argument('--input', '-i', default=os.path.join(os.environ.get('TEMP',''), 'placed.json'))
_ap.add_argument('--output', '-o', default=os.path.join(os.environ.get('TEMP',''), 'routes.json'))
_ap.add_argument('--board', default='100,150,1300,950')
args = _ap.parse_args()

RES = 2.0
X0, Y0, X1, Y1 = [float(x) for x in args.board.split(',')]
VIA_COST = 40.0
CLEAR_CELLS = 12

data = json.load(io.open(args.input, encoding='utf-8-sig'))
v = data['value']
W = int((X1 - X0) / RES) + 1
H = int((Y1 - Y0) / RES) + 1

def gx(x): return max(0, min(W-1, int(round((x - X0) / RES))))
def gy(y): return max(0, min(H-1, int(round((y - Y0) / RES))))
def rx(i): return X0 + i * RES
def ry(j): return Y0 + j * RES

BLOCK = [[False]*H for _ in range(W)]
PADZONE = [[None]*H for _ in range(W)]
OCC = [dict(), dict()]

def fill(xa, ya, xb, yb, net=None):
    i0, i1 = gx(min(xa, xb)), gx(max(xa, xb))
    j0, j1 = gy(min(ya, yb)), gy(max(ya, yb))
    for i in range(i0, i1+1):
        for j in range(j0, j1+1):
            BLOCK[i][j] = True
            if net is not None:
                PADZONE[i][j] = net

def pad_size(p):
    return (p.get('w') or 20), (p.get('h') or 20)

comps = v['comps']
# 阻塞器件本体中心（给焊盘留足出线通道：只填中心 40% 区域）
for c in comps:
    pads = c['pads']
    if len(pads) >= 2:
        xs = [p['x'] for p in pads]; ys = [p['y'] for p in pads]
        xa, xb = min(xs), max(xs); ya, yb = min(ys), max(ys)
        cx, cy = (xa+xb)/2, (ya+yb)/2
        w, h = (xb-xa)*0.4, (yb-ya)*0.4
        if w > 8 and h > 8:
            fill(cx-w/2, cy-h/2, cx+w/2, cy+h/2)
# 阻塞焊盘（按 net 标记，允许同网穿过）
# 避让 = 半焊盘 + 半线宽 + DRC 间距(6mil) + 余量，取 14mil（与 lceda-pcb-layout 一致）
PAD_CLEAR = 9
for c in comps:
    for p in c['pads']:
        pw, ph = pad_size(p)
        fill(p['x']-pw/2-PAD_CLEAR, p['y']-ph/2-PAD_CLEAR,
             p['x']+pw/2+PAD_CLEAR, p['y']+ph/2+PAD_CLEAR, p['net'] or None)

def can(i, j, net, layer):
    if i < 0 or j < 0 or i >= W or j >= H: return False
    if BLOCK[i][j]:
        return PADZONE[i][j] == net
    n = OCC[layer].get((i, j))
    if n is not None and n != net: return False
    return True

DIRS = [(1,0),(-1,0),(0,1),(0,-1)]
TURN = 1.5

def near_obstacle(i, j):
    n = 0
    for di in (-1,0,1):
        for dj in (-1,0,1):
            ii, jj = i+di, j+dj
            if 0 <= ii < W and 0 <= jj < H and BLOCK[ii][jj]: n += 1
    return n

def astar(start, goal, net):
    si, sj = start; gi, gj = goal
    # 起点/终点所在格子无条件可通行（焊盘中心必须能起止）
    PADZONE[si][sj] = net
    PADZONE[gi][gj] = net
    pq = [(0.0, 0.0, si, sj, -1, 0)]
    best = {}; par = {}; closed = set()
    while pq:
        f, g, i, j, d, lay = heapq.heappop(pq)
        key = (i, j, d, lay)
        if key in closed: continue
        closed.add(key)
        if (i, j) == (gi, gj):
            path = []; cur = key; seen = set()
            while cur not in seen:
                seen.add(cur); path.append(cur)
                if cur not in par: break
                cur = par[cur]
            path.reverse(); return path
        for nd, (di, dj) in enumerate(DIRS):
            ni, nj = i+di, j+dj
            if not can(ni, nj, net, lay): continue
            step = RES
            pen = (TURN*RES if d >= 0 and nd != d else 0) + near_obstacle(ni,nj)*0.15*RES
            ng = g + step + pen
            h = math.hypot(gi-ni, gj-nj)*RES
            k = (ni, nj, nd, lay)
            if k not in closed and (k not in best or ng < best[k]-1e-9):
                best[k] = ng; par[k] = key
                heapq.heappush(pq, (ng+h, ng, ni, nj, nd, lay))
        # 换层过孔
        ol = 1-lay
        clear = True
        for di in (-3,-2,-1,0,1,2,3):
            for dj in (-3,-2,-1,0,1,2,3):
                ii, jj = i+di, j+dj
                if 0<=ii<W and 0<=jj<H and PADZONE[ii][jj] is not None:
                    clear = False; break
            if not clear: break
        if clear and can(i, j, net, ol):
            ng = g + VIA_COST
            h = math.hypot(gi-i, gj-j)*RES
            k = (i, j, -1, ol)
            if k not in closed and (k not in best or ng < best[k]-1e-9):
                best[k] = ng; par[k] = key
                heapq.heappush(pq, (ng+h, ng, i, j, -1, ol))
    return None

pads_by_net = defaultdict(list)
for c in comps:
    for p in c['pads']:
        if p['net']:
            pads_by_net[p['net']].append((p['x'], p['y'], f"{c['d']}.{p['n']}"))

# 线宽收窄：8mil 信号（半宽 4），配合 11mil 焊盘避让 → 满足 SMD Pad to Track ≥6mil
WIDTH = {'VBUS':8, 'VBAT':8, 'VC':8, 'OUT':6, 'GND':8}

def occupy(path, net):
    r = CLEAR_CELLS
    for (i, j, d, lay) in path:
        for di in range(-r, r+1):
            for dj in range(-r, r+1):
                ii, jj = i+di, j+dj
                if 0<=ii<W and 0<=jj<H:
                    OCC[lay].setdefault((ii,jj), net)

routes, failures = [], []
# GND 交给底层铺铜 + 缝合孔连接（符合工程实践：GND 不走主干）
SKIP_NETS = {'GND'}
for net in sorted([n for n in pads_by_net if len(pads_by_net[n])>1 and n not in SKIP_NETS],
                  key=lambda n: (len(pads_by_net[n]), 0 if n in WIDTH else 1)):
    pts = pads_by_net[net]
    remaining = pts[1:]
    cur = pts[0]
    while remaining:
        remaining.sort(key=lambda q: math.hypot(q[0]-cur[0], q[1]-cur[1]))
        nxt = remaining.pop(0)
        path = astar((gx(cur[0]),gy(cur[1])), (gx(nxt[0]),gy(nxt[1])), net)
        if path is None:
            failures.append((net, cur[2], nxt[2]))
        else:
            occupy(path, net)
            runs=[]; vias=[]; k=0
            while k < len(path):
                lay=path[k][3]; sk=k
                while k+1<len(path) and path[k+1][3]==lay: k+=1
                raw=[(rx(path[q][0]), ry(path[q][1])) for q in range(sk,k+1)]
                simp=[raw[0]]
                for kk in range(1,len(raw)-1):
                    x1,y1=simp[-1]; x2,y2=raw[kk]; x3,y3=raw[kk+1]
                    if abs((x2-x1)*(y3-y2)-(y2-y1)*(x3-x2))>1e-6: simp.append(raw[kk])
                if len(raw)>1: simp.append(raw[-1])
                runs.append({'layer':1 if lay==0 else 2, 'pts':simp})
                k+=1
            for k in range(1,len(path)):
                if path[k][3]!=path[k-1][3]: vias.append((rx(path[k][0]),ry(path[k][1])))
            routes.append({'net':net,'w':WIDTH.get(net,6),'from':cur[2],'to':nxt[2],
                           'fromXY':[cur[0],cur[1]],'toXY':[nxt[0],nxt[1]],'runs':runs,'vias':vias})
        cur = nxt

print('segments:',len(routes),'failures:',len(failures))
for f in failures: print('  FAIL',f)
tot=sum(math.hypot(run['pts'][k][0]-run['pts'][k-1][0], run['pts'][k][1]-run['pts'][k-1][1])
        for r in routes for run in r['runs'] for k in range(1,len(run['pts'])))
print('length mil:',round(tot),'vias:',sum(len(r['vias']) for r in routes))
io.open(args.output,'w',encoding='utf-8').write(json.dumps(routes,ensure_ascii=False))
print('written',args.output)
