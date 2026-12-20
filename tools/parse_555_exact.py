# -*- coding: utf-8 -*-
"""精确解析 yendiDev 555 开源板的 footprint / pad / 走线 / 过孔 / 网络。"""
import os, zipfile, re, json, collections

tmp = os.path.join(os.environ['TEMP'], 'gh555')
z = zipfile.ZipFile(os.path.join(tmp, '555-blinker-pcb.zip'))
pcb = '555-blinker-pcb-main/LED Blinker.kicad_pcb'
c = z.read(pcb).decode('utf-8', 'replace')

# 网络名映射
netnames = dict(re.findall(r'\(net (\d+) "([^"]+)"\)', c))

# footprint 块：用括号深度切分
def blocks(text, token):
    out = []
    for m in re.finditer(re.escape(token) + r'\b', text):
        i = m.start(); depth = 0; j = i
        while j < len(text):
            if text[j] == '(': depth += 1
            elif text[j] == ')':
                depth -= 1
                if depth == 0:
                    out.append(text[i:j+1]); break
            j += 1
    return out

fps = []
for b in blocks(c, '(footprint'):
    name = re.search(r'\(footprint\s+"([^"]+)"', b)
    at = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?', b)
    ref = re.search(r'\(property "Reference" "([^"]+)"', b)
    val = re.search(r'\(property "Value" "([^"]+)"', b)
    if not (name and at): continue
    pads = []
    for pb in blocks(b, '(pad'):
        pn = re.search(r'\(pad\s+"([^"]*)"\s+(\w+)', pb)
        pat = re.search(r'\(at ([-\d.]+) ([-\d.]+)', pb)
        net = re.search(r'\(net (\d+)', pb)
        sz = re.search(r'\(size ([-\d.]+) ([-\d.]+)\)', pb)
        dr = re.search(r'\(drill ([-\d.]+)', pb)
        if pn and pat:
            pads.append({'num': pn.group(1), 'type': pn.group(2),
                         'x': float(pat.group(1)), 'y': float(pat.group(2)),
                         'net': netnames.get(net.group(1), net.group(1) if net else '') if net else '',
                         'w': float(sz.group(1)) if sz else 1.0, 'h': float(sz.group(2)) if sz else 1.0,
                         'drill': float(dr.group(1)) if dr else 0})
    fps.append({'fp': name.group(1), 'x': float(at.group(1)), 'y': float(at.group(2)),
                'rot': float(at.group(3)) if at.group(3) else 0,
                'ref': ref.group(1) if ref else '', 'val': val.group(1) if val else '',
                'pads': pads})

segs = []
for b in blocks(c, '(segment'):
    st = re.search(r'\(start ([-\d.]+) ([-\d.]+)\)', b)
    en = re.search(r'\(end ([-\d.]+) ([-\d.]+)\)', b)
    w = re.search(r'\(width ([-\d.]+)\)', b)
    lay = re.search(r'\(layer "([^"]+)"\)', b)
    net = re.search(r'\(net (\d+)', b)
    if st and en and w and lay:
        segs.append({'x1':float(st.group(1)),'y1':float(st.group(2)),
                     'x2':float(en.group(1)),'y2':float(en.group(2)),
                     'w':float(w.group(1)),'layer':lay.group(1),
                     'net': netnames.get(net.group(1),'') if net else ''})

vias = []
for b in blocks(c, '(via'):
    at = re.search(r'\(at ([-\d.]+) ([-\d.]+)\)', b)
    sz = re.search(r'\(size ([-\d.]+)\)', b)
    dr = re.search(r'\(drill ([-\d.]+)\)', b)
    net = re.search(r'\(net (\d+)', b)
    if at:
        vias.append({'x':float(at.group(1)),'y':float(at.group(2)),
                     'size':float(sz.group(1)) if sz else 0.6,'drill':float(dr.group(1)) if dr else 0.3,
                     'net': netnames.get(net.group(1),'') if net else ''})

rect = re.search(r'\(gr_rect\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\)', c)
bb = None
if rect:
    bb = {'xmin':float(rect.group(1)),'ymin':float(rect.group(2)),
          'xmax':float(rect.group(3)),'ymax':float(rect.group(4))}

data = {'bbox':bb,'footprints':fps,'segments':segs,'vias':vias,'netnames':netnames}
out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   'fixtures','opensource_reference','yendi_555_blinker','exact_data.json')
open(out,'w',encoding='utf-8').write(json.dumps(data,ensure_ascii=False,indent=2))
print('bbox',bb,'fps',len(fps),'segs',len(segs),'vias',len(vias))
print('nets',list(netnames.items()))
for f in fps:
    if f['ref']:
        print(f['ref'],f['fp'][:40],'at',f['x'],f['y'],'rot',f['rot'],'pads',[(p['num'],p['net'],p['x'],p['y'],p['type']) for p in f['pads']])
