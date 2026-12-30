"""Builds index.html from data.py, page.html, mocks.html and the two documents. No dependencies."""
import base64, html, json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import data as D

SRC = pathlib.Path(__file__).parent
ROOT = SRC.parent
e = html.escape

# ---- geometry of the full view (px at 100%) ----
LANE_W, HEAD_H, BOX_W, PAD = 136, 70, 184, 16
GUT = [38, 44, 38, 34, 36, 48, 58, 46]          # gutter before each column, then the right margin
ROW = [112, 122, 84, 112, 112, 196, 112, 112]        # box heights per lane
colx, x = [], LANE_W
for g in GUT[:-1]:
    x += g; colx.append(x); x += BOX_W
W = x + GUT[-1]
laney, y = [], HEAD_H
for h in ROW:
    laney.append(y); y += h + 2 * PAD
H = y
LI = {l[0]: i for i, l in enumerate(D.LANES)}

boxes = {}
for b in D.BOXES:
    i = LI[b["lane"]]
    b["id"] = f'{b["lane"]}.{b["c"]}'
    assert b["id"] not in boxes, b["id"]
    b["x"], b["y"] = colx[b["c"]], laney[i] + PAD
    b["w"], b["h"] = colx[b["c1"]] + BOX_W - colx[b["c"]], ROW[i]
    b["time"] = b["time"] or D.COLS[b["c"]][0]
    boxes[b["id"]] = b

for n, (name, ids) in enumerate(D.STEPS, 1):
    for k in ids.split(): boxes[k]["step"] = n
# ---- checks: every arrow has both ends, key path runs unbroken from announcement to payout ----
for a in D.ARROWS:
    for k in a["frm"] + a["to"]:
        assert k in boxes, f"arrow {a['label']}: no box {k}"
nxt = {}
for a in D.ARROWS:
    if a["key"]:
        for f in a["frm"]:
            nxt.setdefault(f, set()).update(a["to"])
for f, t in D.LINKS:
    nxt.setdefault(f, set()).add(t)
seen, todo = set(), ["teslo.0"]
while todo:
    k = todo.pop()
    if k not in seen:
        seen.add(k); todo += nxt.get(k, ())
assert "investor.6" in seen, "key path broken"
keyed = {k for k, b in boxes.items() if b["key"]}
assert seen <= keyed, f"on key path but not marked: {seen - keyed}"
assert {k for k, b in boxes.items() if "step" in b} == keyed, "numbered steps and key boxes differ"
assert keyed - seen <= {"agent.6", "teslo.6"}, keyed - seen   # the two confirmations join at the payout gate

# ---- arrows ----
def at_y(v):
    i = int(v)
    if v == i: return laney[i] + PAD + ROW[i] / 2           # middle of an (empty) lane
    return laney[i + 1]                                      # gap between two lanes
svg = []
def path(d, key, head=True):
    m = f' marker-end="url(#{"hk" if key else "h"})"' if head else ""
    svg.append(f'<path class="{"ek" if key else "e"}" d="{d}"{m}/>')
labels = []
for a in D.ARROWS:
    k = a["key"]
    F, T = [boxes[i] for i in a["frm"]], [boxes[i] for i in a["to"]]
    fy = lambda b: b["y"] + b["h"] * a["y"].get(b["id"], .5)
    if a["side"] == "V":
        f, t = F[0], T[0]
        vx = f["x"] + 14 + a["dx"]
        up = t["y"] < f["y"]
        path(f'M{vx} {f["y"] if up else f["y"]+f["h"]}V{t["y"]+t["h"]+1 if up else t["y"]-1}', k)
        lx, anchor = vx + 7, "start"
    elif a["side"] == "U":
        f, t = F[0], T[0]
        gy, sx, ex = at_y(a["at"]), f["x"] + 40, t["x"] + 40
        path(f'M{sx} {f["y"]+f["h"]}V{gy}H{ex}V{t["y"]+t["h"]+1}', k)
        lx, anchor = (f["x"] + f["w"] + t["x"]) / 2, "middle"
    else:
        R = a["side"] == "R"
        edge = (lambda b: b["x"] + b["w"]) if R else (lambda b: b["x"])
        tx = (max if R else min)(edge(b) for b in F + T) + (a["off"] if R else -a["off"])
        tip = 1 if R else -1
        if not a["tap"]:
            ys = [fy(b) for b in F + T]
            for b in F: path(f'M{edge(b)} {fy(b)}H{tx}', k, False)
            path(f'M{tx} {min(ys)}V{max(ys)}', k, False)
        else:                                   # branches off the arrow into the investor box
            v = boxes["investor.6"]
            path(f'M{tx} {v["y"]+v["h"]/2}V{fy(T[0])}', k, False)
        for b in T: path(f'M{tx} {fy(b)}H{edge(b)+tip}', k)
        lx, anchor = (tx - 6, "end") if R else (tx + 6, "start")
    labels.append(f'<text class="al{" k" if k else ""}" x="{lx}" y="{at_y(a["at"])+(15 if a["side"] == "U" else 4)}" text-anchor="{anchor}">{e(a["label"])}</text>')
for f, t in D.LINKS:
    f, t = boxes[f], boxes[t]
    yy = f["y"] + f["h"] * .55
    path(f'M{f["x"]+f["w"]} {yy}H{t["x"]-1}', 1)
marks = []
for c, _ in ((3, "noon"), (5, "4 pm")):
    mx = colx[c] - (GUT[c] / 2 if c == 3 else 14)
    marks.append(f'<path class="mk" d="M{mx} {HEAD_H}V{H}"/>')
arrows = (f'<svg class="wires" width="{W}" height="{H}" viewBox="0 0 {W} {H}" aria-hidden="true"><defs>'
  '<marker id="h" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path class="hf" d="M0 0L8 4L0 8z"/></marker>'
  '<marker id="hk" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path class="hkf" d="M0 0L8 4L0 8z"/></marker></defs>'
  + "".join(marks) + "".join(svg) + "</svg>")
over = f'<svg class="wires top" width="{W}" height="{H}" viewBox="0 0 {W} {H}" aria-hidden="true">{"".join(labels)}</svg>'

# ---- full view ----
heads = "".join(f'<div class="ch{" m" if c[2] else ""}" id="col{i}" style="left:{colx[i]-8}px;width:{BOX_W+16}px"><b>{e(c[0])}</b><span>{e(c[1])}</span></div>' for i, c in enumerate(D.COLS))
lanes = "".join(f'<div class="lane" style="height:{ROW[i]+2*PAD}px"><a class="ln" href="#{l[0]}/1"><b>{e(l[1])}</b><span>{e(l[2])}</span></a></div>' for i, l in enumerate(D.LANES))
def box_html(b):
    s = [re.sub(r"(\d) pm|Day (\d+)", lambda m: m[0].replace(" ", "\u00a0"), t) for t in b["short"]]
    body = f'<span class="t">{e(s[0])}</span>' if len(s) == 1 else f'<span class="t"><i>Self-custody</i>{e(s[0])}</span><span class="t v"><i>On a venue</i>{e(s[1])}</span>'
    star = f'<span class="num" aria-label="Step {b["step"]} of the main route">{b["step"]}</span>' if b["key"] else ""
    if b["id"] == "teslo.0": star += '<span class="start">Start here</span>'
    tm = f'<em>{e(b["time"])}</em>' if b["time"] != D.COLS[b["c"]][0] else ""
    return f'<button class="box{" key" if b["key"] else ""}" data-id="{b["id"]}" style="left:{b["x"]}px;top:{b["y"]}px;width:{b["w"]}px;height:{b["h"]}px">{star}{tm}{body}</button>'
grid = (f'<div class="grid main" id="grid" style="width:{W}px;height:{H}px"><div class="heads" style="height:{HEAD_H}px"><div class="corner"></div>{heads}</div>{lanes}'
        f'{arrows}{"".join(map(box_html, D.BOXES))}{over}</div>')
def plain(b):
    return " ".join(f"{p}{t}." for p, t in zip(("Self-custody. ", "On a venue. ") if len(b["short"]) > 1 else ("",), b["short"]))
PDEF = " p is the share of each cash election that is paid in cash. The rest becomes stock."
phone = "".join(f'<li><span class="pn">{i}</span><div><h2>{e(n)}</h2>' + "".join(
    f'<button class="pb" data-lid="{k}"><b>{e(D.LANES[LI[boxes[k]["lane"]]][1])}</b><em>{e(boxes[k]["time"])}</em><span>{e(plain(boxes[k]))}{PDEF if k == 'agent.4' else ''}</span></button>' for k in ids.split()) + '</div></li>'
    for i, (n, ids) in enumerate(D.STEPS, 1))
wrong = "".join(f'<li><b>{e(a)}</b>{e(b)}</li>' for a, b in D.WRONG)
pauses = "".join("<tr>" + "".join(f'<td data-l="{h}">{e(c)}</td>' for h, c in zip(("Venue", "Stops", "Who", "How"), r)) + "</tr>" for r in D.PAUSES)

# ---- landing: the main route as a small map, one drawing for wide screens and one for phones ----
def route(cls, w, h, left, r):
    names = [("teslo", "Teslo"), ("agent", "Exchange agent"), ("securitize", "Securitize"), ("investor", "Investor")]
    top, days = 34, ["0", "10", "30", "33", "35", "36"]
    lx = lambda i: left + r + 4 + i * (w - left - 2 * r - 8) / 5
    ly = {k: top + r + 6 + i * (h - top - 2 * r - 12) / 3 for i, (k, _) in enumerate(names)}
    pos = [(0, "teslo"), (0, "securitize"), (1, "investor"), (1, "securitize"), (2, "securitize"), (3, "agent"), (4, "securitize"), (5, "teslo"), (5, "securitize"), (5, "investor")]
    assert [D.LANES[LI[boxes[i.split()[0]]["lane"]]][0] for _, i in D.STEPS] == [k for _, k in pos]
    pts, at, length = [], [], 0.0
    turn = {2: "vh", 5: "hv", 6: "hv", }                 # which way each bend goes
    for i, (c, k) in enumerate(pos):
        p = (lx(c), ly[k])
        if i:
            q = pts[-1]
            if i == 7:                                          # leaves the pause sideways, so it does not retrace the way in
                hx = (q[0] + p[0]) / 2
                for mid in ((hx, q[1]), (hx, p[1])):
                    pts.append(mid); length += abs(q[0]-mid[0]) + abs(q[1]-mid[1]); q = mid
            elif q[0] != p[0] and q[1] != p[1]:
                mid = (q[0], p[1]) if turn[i] == "vh" else (p[0], q[1])
                pts.append(mid); length += abs(q[0]-mid[0]) + abs(q[1]-mid[1]); q = mid
            length += abs(q[0]-p[0]) + abs(q[1]-p[1])
        pts.append(p); at.append(length)
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    s = f'<svg class="{cls}" viewBox="0 0 {w} {h}" data-at="{[round(a/length, 3) for a in at]}" role="group" aria-label="The ten steps of the main route">'
    s += "".join(f'<path class="ln0" d="M{left if left else 0} {ly[k]:.1f}H{w}"/><text class="nm" x="{0 if left else lx(2) - 14 if k == "investor" else lx(0) + r + 4:.1f}" y="{ly[k] + (5 if left else -r-4 if k == "securitize" else -9):.1f}">{n}</text>' for k, n in names)
    s += "".join(f'<text class="dy" x="{lx(i):.1f}" y="12" text-anchor="middle">{"Day " if i == 0 else ""}{t}</text>' for i, t in enumerate(days))
    s += f'<path class="rt" d="{d}"/><path class="rg" pathLength="1" d="{d}"/>'
    for i, ((c, k), (n, b)) in enumerate(zip(pos, D.STEPS), 1):
        s += f'<a class="nd" data-s="{i}" href="#full/{b.split()[0]}" aria-label="Step {i}, {e(n)}"><circle cx="{lx(c):.1f}" cy="{ly[k]:.1f}" r="{r}"/><text x="{lx(c):.1f}" y="{ly[k]+5:.1f}">{i}</text></a>'
    return s + "</svg>"
actors = "".join(f'<a href="#{l[0]}/1"><b>{e(l[1])}</b><span>{e(l[3])}</span></a>' for l in D.LANES)
home = (SRC / "home.html").read_text().replace("%%ROUTE%%", route("lg", 640, 420, 124, 19) + route("sm", 330, 360, 0, 17)).replace("%%ACTORS%%", actors)
font = lambda n: base64.b64encode((SRC / "fonts" / n).read_bytes()).decode()


# ---- documents: small Markdown subset (headings, lists, bold, links, footnotes) ----
def md(text, doc, anchors=None):
    notes = dict(re.findall(r"^\[\^(\d+)\]:\s*(.+)$", text, re.M))
    text = re.sub(r"^\[\^\d+\]:.*$", "", text, flags=re.M)
    def inline(s):
        s = re.sub(r"\\([\[\]\\|*_-])", r"\1", s)
        s = e(s, quote=False)
        s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
        return re.sub(r"\[\^(\d+)\]", rf'<sup id="{doc}-r\1"><a href="#" data-jump="{doc}-n\1">\1</a></sup>', s)
    out, n = [], 0
    for block in re.split(r"\n\s*\n", text.strip()):
        block = block.strip()
        if not block: continue
        m = re.match(r"(#+)\s+(.*)", block)
        if m:
            a = f' id="{doc}-{anchors[n]}"' if anchors else ""
            out.append(f'<h{2 if n == 0 else 3}{a}>{inline(m[2])}</h{2 if n == 0 else 3}>'); n += 1
        elif re.match(r"[-*] ", block):
            out.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in re.split(r"\n[-*] ", block[2:])) + "</ul>")
        else:
            out.append(f"<p>{inline(block)}</p>")
    if anchors: assert n == len(anchors), f"{doc}: {n} headings, expected {len(anchors)}"
    if notes:
        out.append('<ol class="fn">' + "".join(f'<li id="{doc}-n{k}">{inline(v)}</li>' for k, v in notes.items()) + "</ol>")
    return "\n".join(out)
desc = md((ROOT / "docs/description.md").read_text(), "description", ["model", "elect", "nochoice", "pause", "math", "pay", "questions"])
ailog = md((ROOT / "docs/ai-log.md").read_text().replace("@Kishan S", "Kishan S"), "ailog")
if "[LINK]" in ailog: print("WARNING: the AI log still has [LINK] placeholders")

payload = json.dumps(dict(
    lanes=[dict(id=l[0], name=l[1], role=l[2]) for l in D.LANES],
    cols=[dict(day=c[0], phase=c[1]) for c in D.COLS],
    steps=[dict(name=n, first=i.split()[0]) for n, i in D.STEPS],
    boxes=[{k: b.get(k) for k in ("id", "step", "lane", "c", "c1", "label", "full", "why", "ref", "key", "time", "mock", "x", "y", "w", "h")} for b in D.BOXES],
    arrows=[{k: a[k] for k in ("frm", "to", "label", "key")} for a in D.ARROWS], W=W, H=H), ensure_ascii=False).replace("</", "<\\/")
page = (SRC / "page.html").read_text()
for k, v in dict(HOME=home, HOMECSS=(SRC / "home.css").read_text(), F1=font("Geist.woff2"), F2=font("GeistMono.woff2"), PHONE=phone, GRID=grid, WRONG=wrong, PAUSES=pauses, DESC=desc, AILOG=ailog, MOCKS=(SRC / "mocks.html").read_text(),
                 DATA=payload, W=str(W)).items():
    page = page.replace(f"%%{k}%%", v)
assert "%%" not in page
PRINT = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>{t}</title><style>@page{{size:A4;margin:17mm 19mm}}body{{font:10.4pt/1.38 system-ui,"Segoe UI",Arial,sans-serif;color:#04060c;margin:0}}h2{{font-size:17pt;line-height:1.15;margin:0 0 7pt}}h3{{font-size:11.5pt;margin:10pt 0 3pt;break-after:avoid}}p,ul,ol{{margin:0 0 5pt}}ul,ol{{padding-left:15pt}}li{{margin-bottom:2pt}}a{{color:inherit}}sup{{line-height:0;font-size:7.5pt}}sup a{{text-decoration:none}}.fn{{border-top:.5pt solid #9aa3b5;margin-top:9pt;padding-top:5pt;font-size:8.3pt;line-height:1.3}}</style>{b}</html>"""
for n, t, b in (("description", "Teslo acquires SpaceY, description", desc), ("ai-log", "Part 1 AI log", ailog)):
    (ROOT / f"docs/{n}.print.html").write_text(PRINT.format(t=t, b=b))
(ROOT / "part1").mkdir(exist_ok=True)
(ROOT / "part1/index.html").write_text(page)
(ROOT / "index.html").write_text((SRC / "landing.html").read_text().replace("%%F1%%", font("Geist.woff2")))
print(f"part1/index.html {len(page)//1024} KB · {len(boxes)} boxes · {len(D.ARROWS)} arrows · drawing {W}×{H}")
