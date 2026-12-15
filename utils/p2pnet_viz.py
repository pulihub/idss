#!/usr/bin/env python3
"""Visualizza la topologia che p2pnet.py creerebbe, senza avviare Mininet.

Riusa la logica di p2pnet.py (stesso seed + stessi parametri = stessa rete)
sostituendo Mininet con un finto oggetto: non serve sudo, ne' Mininet installato.
Deve stare nella stessa cartella di p2pnet.py.

Esempi:
  python3 p2pnet_viz.py --peers 300
  python3 p2pnet_viz.py --peers 2000 --nat 0.5 --out rete.svg
  python3 p2pnet_viz.py --peers 100 --show
"""
import argparse, math, sys, types
from collections import Counter

# --- se Mininet non c'e', inserisco moduli finti per poter importare p2pnet ---
try:
    import mininet  # noqa: F401
except ImportError:
    for mod, attrs in (('mininet', {}), ('mininet.cli', {'CLI': None}),
                       ('mininet.log', {'setLogLevel': None}),
                       ('mininet.net', {'Mininet': None}),
                       ('mininet.node', {'Node': object})):
        m = types.ModuleType(mod)
        m.__dict__.update(attrs)
        sys.modules[mod] = m

import p2pnet
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D


# ---------------------------------------------------------------- finto Mininet
class FakeIntf:
    def __init__(self, name):
        self.name = name


class FakeLink:
    def __init__(self, n):
        self.intf1, self.intf2 = FakeIntf('i%da' % n), FakeIntf('i%db' % n)


class FakeNode:
    def __init__(self, name):
        self.name = name


class FakeNet:
    def __init__(self, **kw):
        self.n = 0

    def addHost(self, name, **kw):
        return FakeNode(name)

    def addLink(self, a, b):
        self.n += 1
        return FakeLink(self.n)


p2pnet.Mininet = FakeNet


def build(args):
    """Costruisce la topologia con la stessa logica di p2pnet.py."""
    ns = argparse.Namespace(
        peers=args.peers, peers_per_edge=args.peers_per_edge, tier2=args.tier2,
        nat=args.nat, symmetric=args.symmetric, port_forward=args.port_forward,
        delay_scale=1.0, no_loss=True, no_shaping=True, seed=args.seed)
    p = p2pnet.P2PNet(ns)
    p.build_core()
    p.build_peers()
    return p


# ---------------------------------------------------------------------- layout
def layout(p, peers_per_edge_actual):
    """Posizioni (x, y) per ogni router e peer."""
    import random
    regions = p2pnet.REGIONS
    by_region = {r: [] for r in regions}           # edge per regione
    for e, reg in p.edges:
        by_region[reg].append(e)
    t2_by_region = {r: [n for n in p.graph if n.name.startswith('t2') and n.name[2:4] == r]
                    for r in regions}

    spread = 0.011
    peer_r = spread * math.sqrt(max(peers_per_edge_actual, 1)) + 0.03
    ring = {}
    for r in regions:
        n = max(len(by_region[r]), 1)
        ring[r] = max(0.9, n * (2 * peer_r + 0.10) / (2 * math.pi))
    D = 2.5 * max(ring.values())
    dirs = {'na': (-1.0, 0.35), 'eu': (0.1, 1.0), 'as': (1.0, 0.3), 'sa': (-0.2, -1.0)}
    pos = {}
    centers = {}
    for r in regions:
        dx, dy = dirs[r]
        norm = math.hypot(dx, dy)
        centers[r] = (D * dx / norm, D * dy / norm)
        pos[p.t1_nodes[r]] = centers[r]

    for r in regions:
        cx, cy = centers[r]
        R = ring[r]
        t2s = t2_by_region[r]
        for i, t in enumerate(t2s):
            a = 2 * math.pi * i / max(len(t2s), 1) + 0.3
            pos[t] = (cx + 0.45 * R * math.cos(a), cy + 0.45 * R * math.sin(a))
        # edge ordinati per angolo del primo uplink t2 -> meno incroci
        def target_angle(e):
            ups = [v for v in p.graph[e] if v in pos]
            if not ups:
                return 0.0
            ux, uy = pos[ups[0]]
            return math.atan2(uy - cy, ux - cx)
        es = sorted(by_region[r], key=target_angle)
        for i, e in enumerate(es):
            a = 2 * math.pi * i / max(len(es), 1)
            pos[e] = (cx + R * math.cos(a), cy + R * math.sin(a))
    return pos, spread, D, max(ring.values())


def peer_positions(p, pos, spread):
    """Peer disposti a spirale (girasole) attorno al proprio edge router."""
    by_name = {n.name: n for n in p.graph}
    counters = Counter()
    out = {}
    for peer in p.peers:
        e = by_name[peer['edge']]
        k = counters[e.name]
        counters[e.name] += 1
        r = spread * math.sqrt(k + 1) + 0.03
        th = k * 2.399963
        ex, ey = pos[e]
        out[peer['name']] = (ex + r * math.cos(th), ey + r * math.sin(th))
    return out


# ------------------------------------------------------------------------ plot
NAT_COLOR = {'public': '#2a9d3f', 'cone': '#f0a020', 'symmetric': '#d62839',
             'forwarded': '#7b5cd6'}
PROF_SIZE = {'fiber': 16, 'cable': 10, 'dsl': 6, 'mobile': 4}


def draw(p, args):
    ppe = max(Counter(x['edge'] for x in p.peers).values())
    p.t1_nodes = {n.name[2:]: n for n in p.graph if n.name.startswith('t1')}
    pos, spread, D, Rmax = layout(p, ppe)
    ppos = peer_positions(p, pos, spread)

    span = D + Rmax * 1.4
    side = max(10, min(28, span * 2.2))
    fig, ax = plt.subplots(figsize=(side * 1.25, side), dpi=args.dpi)
    ax.set_aspect('equal')
    ax.axis('off')

    # link del core
    t1l, core, acc = [], [], []
    seen = set()
    for a in p.graph:
        for b in p.graph[a]:
            if (b.name, a.name) in seen:
                continue
            seen.add((a.name, b.name))
            seg = (pos[a], pos[b])
            if a.name.startswith('t1') and b.name.startswith('t1'):
                t1l.append(seg)
            elif a.name.startswith('e') or b.name.startswith('e'):
                acc.append(seg)
            else:
                core.append(seg)
    ax.add_collection(LineCollection(t1l, colors='#34495e', linewidths=2.4, alpha=0.7, zorder=1))
    ax.add_collection(LineCollection(core, colors='#7f8c8d', linewidths=1.0, alpha=0.6, zorder=1))
    ax.add_collection(LineCollection(acc, colors='#95a5a6', linewidths=0.8, alpha=0.6, zorder=1))

    # link peer -> edge (solo se pochi peer, altrimenti illeggibile)
    if len(p.peers) <= args.links_max:
        by_name = {n.name: n for n in p.graph}
        segs = [(ppos[x['name']], pos[by_name[x['edge']]]) for x in p.peers]
        ax.add_collection(LineCollection(segs, colors='#bdc3c7', linewidths=0.4,
                                         alpha=0.7, zorder=1))

    # peer
    xs = [ppos[x['name']][0] for x in p.peers]
    ys = [ppos[x['name']][1] for x in p.peers]
    cs = [NAT_COLOR[x['nat']] for x in p.peers]
    ss = [PROF_SIZE.get(x['profile'], 6) for x in p.peers]
    ax.scatter(xs, ys, c=cs, s=ss, linewidths=0, zorder=3)
    b = p.peers[0]
    ax.scatter([ppos[b['name']][0]], [ppos[b['name']][1]], marker='*', s=220,
               c='#ffd700', edgecolors='black', linewidths=0.8, zorder=6)

    # router
    for n, (x, y) in pos.items():
        if n.name.startswith('t1'):
            ax.scatter([x], [y], marker='s', s=260, c='#2c3e50', zorder=5)
            ax.annotate(n.name[2:].upper(), (x, y), ha='center', va='center',
                        color='white', fontsize=7, weight='bold', zorder=6)
        elif n.name.startswith('t2'):
            ax.scatter([x], [y], marker='o', s=90, c='#2980b9', edgecolors='white',
                       linewidths=0.8, zorder=5)
        else:
            ax.scatter([x], [y], marker='D', s=55, c='#8e44ad', edgecolors='white',
                       linewidths=0.6, zorder=5)
            if len(p.edges) <= 40:
                ax.annotate(n.name, (x, y), xytext=(0, -8), textcoords='offset points',
                            ha='center', fontsize=6, zorder=6)

    nat = Counter(x['nat'] for x in p.peers)
    prof = Counter(x['profile'] for x in p.peers)
    reg = Counter(r for _, r in p.edges)
    ax.set_title('Topologia p2pnet: %d peer, %d edge ISP, %d tier2, 4 dorsali  |  NAT: %s  |  '
                 'profili: %s  |  seed %d' % (
                     len(p.peers), len(p.edges), sum(1 for n in p.graph if n.name.startswith('t2')),
                     ', '.join('%s %d' % kv for kv in sorted(nat.items())),
                     ', '.join('%s %d' % kv for kv in sorted(prof.items())), args.seed),
                 fontsize=9)

    handles = [
        Line2D([], [], marker='s', ls='', color='#2c3e50', label='Tier1 (dorsale)'),
        Line2D([], [], marker='o', ls='', color='#2980b9', label='Tier2 (transit)'),
        Line2D([], [], marker='D', ls='', color='#8e44ad', label='Edge ISP'),
        Line2D([], [], marker='*', ls='', color='#ffd700', markeredgecolor='black',
               markersize=12, label='h1 (bootstrap)'),
    ]
    for k, c in NAT_COLOR.items():
        if nat.get(k):
            handles.append(Line2D([], [], marker='o', ls='', color=c, label='peer ' + k))
    handles.append(Line2D([], [], ls='', label='dimensione punto = banda (fiber>cable>dsl)'))
    ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(1.01, 1.0),
              fontsize=8, frameon=True)
    ax.autoscale_view()
    fig.tight_layout()
    fig.savefig(args.out, bbox_inches='tight')
    print('Salvato %s (%d peer, %d edge)' % (args.out, len(p.peers), len(p.edges)))
    if args.show:
        plt.show()


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    # stessi parametri di p2pnet.py che influenzano la topologia
    ap.add_argument('--peers', type=int, default=100)
    ap.add_argument('--peers-per-edge', type=int, default=50)
    ap.add_argument('--tier2', type=int, default=3)
    ap.add_argument('--nat', type=float, default=0.6)
    ap.add_argument('--symmetric', type=float, default=0.15)
    ap.add_argument('--port-forward', type=int, nargs='+', metavar='PORTA')
    ap.add_argument('--seed', type=int, default=42)
    # opzioni di visualizzazione
    ap.add_argument('--out', default='rete.png', help='file di uscita (png, svg, pdf)')
    ap.add_argument('--dpi', type=int, default=130)
    ap.add_argument('--links-max', type=int, default=400,
                    help='disegna i link peer-edge solo fino a questo numero di peer')
    ap.add_argument('--show', action='store_true', help='apre anche una finestra interattiva')
    args = ap.parse_args()
    if args.peers < 1:
        sys.exit('--peers deve essere almeno 1')
    if not args.show:
        matplotlib.use('Agg')
    draw(build(args), args)


if __name__ == '__main__':
    main()
