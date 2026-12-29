#!/usr/bin/env python3
"""Topologia Mininet "internet-like" per test di applicazioni p2p.

  Tier1 (dorsali, una per continente, full mesh)
    +- Tier2 (transit regionali, doppio uplink + peering)
        +- Edge ISP (blocco 10.x.0.0/16)
            +- peer           (link d'accesso asimmetrico)
            +- CPE NAT - peer (peer dietro NAT, 192.168.1.2)

Solo routing IP statico: niente switch, controller o STP.
Uso:  sudo python3 p2pnet.py --peers 2000
"""
import argparse, atexit, csv, heapq, ipaddress, os, random, resource, shlex, subprocess, sys, time

from mininet.cli import CLI
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import Node

REGIONS = ['eu', 'na', 'as', 'sa']
# latenza one-way in ms tra le dorsali
BACKBONE = {('eu', 'na'): 45, ('eu', 'as'): 90, ('eu', 'sa'): 100,
            ('na', 'as'): 75, ('na', 'sa'): 65, ('as', 'sa'): 160}
REGION_WEIGHT = [0.30, 0.25, 0.35, 0.10]
# nome: (peso, down Mbit, up Mbit, delay ms, jitter ms, loss %)
PROFILES = {
    'fiber1':  (0.40, 1000, 1000,  0.2,  0.01, 0.001),
    'fiber2':  (0.40, 1000, 1000,  2,    0.05, 0.01),
    'cable':   (0.20,  100,  100,  30,   0.5,  0.05),
#    'dsl':    (0.20, 100, 20, 18,  4,   0.1),
#    'mobile': (0.20,  30,  10, 35, 15,   0.8),
}
MB_PER_NS = 1.2  # RAM per namespace, esclusa la tua app (misurati ~0.8)


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


# valori originali dei sysctl: se lo script muore, "sudo sysctl -p <file>"
SYSCTL_BACKUP = '/var/tmp/p2pnet-sysctl.conf'


def restore_kernel():
    if os.path.exists(SYSCTL_BACKUP):
        if sh('sysctl -q -p %s' % SYSCTL_BACKUP).returncode:
            print('Ripristino sysctl incompleto, controlla %s' % SYSCTL_BACKUP)
        else:
            os.remove(SYSCTL_BACKUP)


def tune_kernel(n_ns):
    """Alza i limiti che bloccano Mininet oltre poche centinaia di nodi."""
    wanted = {
        'kernel.pty.max': 3 * n_ns + 1024,   # una pty per nodo
        'fs.file-max': 2000000,
        'fs.nr_open': 2000000,
        'net.ipv4.neigh.default.gc_thresh1': 8192,
        'net.ipv4.neigh.default.gc_thresh2': 32768,
        'net.ipv4.neigh.default.gc_thresh3': 65536,
        'net.core.somaxconn': 4096,
        'net.core.netdev_max_backlog': 16384,
        'fs.inotify.max_user_instances': 8192,
        'net.netfilter.nf_conntrack_max': 1048576,
    }
    for key, val in wanted.items():
        cur = sh('sysctl -n %s' % key).stdout.strip()
        if cur.isdigit() and int(cur) < val:
            saved = ''
            if os.path.exists(SYSCTL_BACKUP):
                with open(SYSCTL_BACKUP) as f:
                    saved = f.read()
            if key + '=' not in saved:      # non sovrascrivere l'originale
                with open(SYSCTL_BACKUP, 'a') as f:
                    f.write('%s=%s\n' % (key, cur))
            if sh('sysctl -qw %s=%d' % (key, val)).returncode:
                print('  attenzione: impossibile impostare %s=%d' % (key, val))
    need = max(65536, 8 * n_ns)
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (need, need))
    except (ValueError, OSError) as e:
        print('  attenzione: ulimit -n non modificato (%s)' % e)


def check_netem():
    sh('modprobe sch_netem')
    sh('ip link del p2ptest0')
    sh('ip link add p2ptest0 type veth peer name p2ptest1')
    r = sh('tc qdisc add dev p2ptest0 root netem delay 1ms rate 1mbit')
    sh('ip link del p2ptest0')
    return r.returncode == 0


class P2PNet:
    def __init__(self, args):
        self.a = args
        self.rng = random.Random(args.seed)
        self.net = Mininet(topo=None, build=False, controller=None,
                           waitConnected=False)
        self.cmds = {}      # nodo -> comandi, eseguiti in blocco alla fine
        self.graph = {}     # router -> {vicino: (delay, ip del vicino, intf locale)}
        self.prefix = {}    # edge router -> blocco /16
        self.peers = []
        self.transit = ipaddress.ip_network('172.16.0.0/12').subnets(new_prefix=30)

    def node(self, name, router=False):
        n = self.net.addHost(name, cls=Node, ip=None)
        self.cmds[n] = []
        if router:
            self.cmds[n] += ['sysctl -qw net.ipv4.ip_forward=1',
                             'sysctl -qw net.ipv4.conf.all.rp_filter=0',
                             'sysctl -qw net.ipv4.conf.all.send_redirects=0']
        return n

    def link(self, a, b, ip_a, ip_b, plen=30):
        l = self.net.addLink(a, b)
        for n, intf, ip in ((a, l.intf1, ip_a), (b, l.intf2, ip_b)):
            self.cmds[n] += ['ip addr flush dev %s' % intf.name,
                             'ip addr add %s/%d dev %s' % (ip, plen, intf.name),
                             'ip link set %s up' % intf.name]
        return l.intf1, l.intf2

    def shape(self, node, intf, delay, jitter=0, loss=0, rate=None):
        if self.a.no_shaping:
            return
        c = 'tc qdisc replace dev %s root netem delay %.2fms' % (intf.name, delay * self.a.delay_scale)
        if jitter:
            c += ' %.2fms distribution normal' % (jitter * self.a.delay_scale)
        if loss and not self.a.no_loss:
            c += ' loss %.3f%%' % loss
        if rate:
            c += ' rate %dmbit' % rate
        # coda: pacchetti "in volo" + circa 100 ms di buffer sui link d'accesso
        limit = 50000
        if rate:
            limit = max(50, int(rate * (delay * self.a.delay_scale + 100) * 1000 / 12000))
        c += ' limit %d' % limit
        self.cmds[node].append(c)

    def core_link(self, a, b, delay):
        net = next(self.transit)
        ip_a, ip_b = [str(x) for x in net.hosts()]
        ia, ib = self.link(a, b, ip_a, ip_b)
        self.shape(a, ia, delay, loss=0.001)
        self.shape(b, ib, delay, loss=0.001)
        self.graph[a][b] = (delay, ip_b, ia.name)
        self.graph[b][a] = (delay, ip_a, ib.name)

    def build_core(self):
        rng, a = self.rng, self.a
        t1 = {}
        for reg in REGIONS:
            t1[reg] = self.node('t1' + reg, True)
            self.graph[t1[reg]] = {}
        for (x, y), d in BACKBONE.items():
            self.core_link(t1[x], t1[y], d)

        t2 = {reg: [] for reg in REGIONS}
        for reg in REGIONS:
            for i in range(a.tier2):
                r = self.node('t2%s%d' % (reg, i), True)
                self.graph[r] = {}
                self.core_link(r, t1[reg], rng.uniform(4, 12))
                other = rng.choice([x for x in REGIONS if x != reg])
                if rng.random() < 0.3:      # multihoming verso un'altra dorsale
                    d = BACKBONE.get((reg, other)) or BACKBONE[(other, reg)]
                    self.core_link(r, t1[other], d + rng.uniform(3, 10))
                t2[reg].append(r)
            for i in range(1, len(t2[reg])):  # peering regionale
                self.core_link(t2[reg][i - 1], t2[reg][i], rng.uniform(2, 8))

        n_edges = max(len(REGIONS), -(-a.peers // a.peers_per_edge))
        if n_edges > 250:
            sys.exit('Troppi edge router: aumenta --peers-per-edge')
        self.edges = []
        for i in range(n_edges):
            reg = REGIONS[i] if i < len(REGIONS) else rng.choices(REGIONS, REGION_WEIGHT)[0]
            r = self.node('e%d' % i, True)
            self.graph[r] = {}
            for up in rng.sample(t2[reg], min(len(t2[reg]), rng.choice([1, 2, 2]))):
                self.core_link(r, up, rng.uniform(2, 10))
            self.prefix[r] = ipaddress.ip_network('10.%d.0.0/16' % (i + 1))
            self.edges.append((r, reg))

    def build_peers(self):
        rng, a = self.rng, self.a
        names, weights = list(PROFILES), [p[0] for p in PROFILES.values()]
        pools = {r: self.prefix[r].subnets(new_prefix=30) for r, _ in self.edges}
        for i in range(a.peers):
            edge, reg = self.edges[i % len(self.edges)]
            prof = rng.choices(names, weights)[0]
            _, down, up, delay, jitter, loss = PROFILES[prof]
            net = next(pools[edge])
            gw, wan = [str(x) for x in net.hosts()]
            h = self.node('h%d' % (i + 1))
            # h1 resta sempre pubblico: usalo come bootstrap
            nat = 'public'
            if i and rng.random() < a.nat:
                nat = 'symmetric' if rng.random() < a.symmetric else 'cone'

            if nat == 'public':
                ih, ie = self.link(h, edge, wan, gw)
                ip, via, access, access_if = wan, gw, h, ih
            else:
                cpe = self.node('n%d' % (i + 1), True)
                ic, ie = self.link(cpe, edge, wan, gw)
                ih, _ = self.link(h, cpe, '192.168.1.2', '192.168.1.1', 24)
                # con port forwarding niente porte casuali: il peer deve restare
                # identificabile da IP pubblico + porta
                extra = ' --random-fully' if nat == 'symmetric' and not a.port_forward else ''
                if a.port_forward:
                    nat = 'forwarded'
                    self.cmds[cpe] += [
                        'iptables -t nat -A PREROUTING -i %s -p %s --dport %d -j DNAT --to-destination %s'
                        % (ic.name, proto, port, '192.168.1.2')
                        for port in a.port_forward for proto in ('udp', 'tcp')]
                self.cmds[cpe] += [
                    'ip route add default via %s' % gw,
                    'iptables -t nat -A POSTROUTING -o %s -j MASQUERADE%s' % (ic.name, extra),
                    # scarta il traffico non richiesto, come un router di casa
                    'iptables -A INPUT -i %s -m conntrack --ctstate NEW -j DROP' % ic.name]
                ip, via, access, access_if = '192.168.1.2', '192.168.1.1', cpe, ic

            self.cmds[h].append('ip route add default via %s' % via)
            self.shape(access, access_if, delay, jitter, loss, up)  # upload
            self.shape(edge, ie, delay, jitter, loss, down)         # download
            self.peers.append(dict(name=h.name, ip=ip, public_ip=wan, nat=nat,
                                   profile=prof, region=reg, edge=edge.name))

    def build_routes(self):
        """Dijkstra sulla latenza da ogni edge: rotta verso il suo /16."""
        for dst, pfx in self.prefix.items():
            dist, queue, n = {dst: 0}, [(0, 0, dst)], 0
            nexthop = {}
            while queue:
                d, _, u = heapq.heappop(queue)
                if d > dist[u]:
                    continue
                for v in self.graph[u]:
                    # gli edge non fanno da transito
                    if u is not dst and u in self.prefix:
                        continue
                    nd = d + self.graph[v][u][0]
                    if nd < dist.get(v, float('inf')):
                        dist[v], nexthop[v] = nd, self.graph[v][u]
                        n += 1
                        heapq.heappush(queue, (nd, n, v))
            for r, (_, via, intf) in nexthop.items():
                self.cmds[r].append('ip route add %s via %s dev %s' % (pfx, via, intf))

    def start(self):
        t0 = time.time()
        print('Creo dorsali e ISP...')
        self.build_core()
        print('Creo %d peer...' % self.a.peers)
        self.build_peers()
        self.build_routes()
        print('Configuro %d namespace...' % len(self.cmds))
        errors = []
        for node, cmds in self.cmds.items():
            path = '/tmp/p2pnet-%s.sh' % node.name
            with open(path, 'w') as f:
                f.write('\n'.join(['ip link set lo up'] + cmds) + '\n')
            out = node.cmd('sh -e %s 2>&1' % path).strip()
            if node.cmd('echo $?').strip() != '0' or 'rror' in out:
                errors.append('%s: %s' % (node.name, out))
            os.remove(path)
        if errors:
            raise RuntimeError('configurazione fallita:\n' + '\n'.join(errors[:5]))
        with open(self.a.csv, 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(self.peers[0]))
            w.writeheader()
            w.writerows(self.peers)
        print('Rete pronta in %.0f s, elenco peer in %s' % (time.time() - t0, self.a.csv))

    def selftest(self, samples=30):
        """Ping casuali da peer qualsiasi verso peer pubblici."""
        public = [p for p in self.peers if p['nat'] == 'public']
        ok = 0
        for _ in range(samples):
            src = self.rng.choice(self.peers)
            dst = self.rng.choice(public)
            out = self.net.get(src['name']).cmd('ping -c3 -i0.2 -W3 -q %s' % dst['ip'])
            ok += ' 0 received' not in out and 'received' in out
        print('Self-test: %d/%d coppie raggiungibili' % (ok, samples))
        return ok == samples

    def run_app(self):
        boot = self.peers[0]['ip']
        procs = []
        for p in self.peers:
            d = os.path.abspath(os.path.join(self.a.logs, p['name']))
            os.makedirs(d, exist_ok=True)
            cmd = self.a.app.format(name=p['name'], ip=p['ip'], public=p['public_ip'],
                                    boot=boot, dir=d)
            with open(os.path.join(d, 'app.log'), 'w') as log:
                procs.append(self.net.get(p['name']).popen(
                    shlex.split(cmd), cwd=d, stdout=log, stderr=log))
            time.sleep(self.a.stagger)
        print('Avviate %d istanze, log in %s/' % (len(procs), self.a.logs))
        return procs


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--peers', type=int, default=100)
    ap.add_argument('--peers-per-edge', type=int, default=50)
    ap.add_argument('--tier2', type=int, default=3, help='router tier2 per regione')
    ap.add_argument('--nat', type=float, default=0, help='frazione di peer dietro NAT')
    ap.add_argument('--symmetric', type=float, default=0.15, help='frazione di NAT "symmetric"')
    ap.add_argument('--port-forward', type=int, nargs='+', metavar='PORTA',
                    help='i NAT inoltrano queste porte (UDP e TCP) al peer, es. 19000 19001')
    ap.add_argument('--delay-scale', type=float, default=1.0)
    ap.add_argument('--no-loss', action='store_true')
    ap.add_argument('--no-shaping', action='store_true', help='niente latenza/banda/perdite')
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--app', help='comando per peer; segnaposto {name} {ip} {public} {boot} {dir}')
    ap.add_argument('--stagger', type=float, default=0.05, help='secondi tra un avvio e l\'altro')
    ap.add_argument('--logs', default='logs')
    ap.add_argument('--csv', default='peers.csv')
    ap.add_argument('--test', action='store_true', help='self-test e uscita, senza CLI')
    ap.add_argument('--force', action='store_true', help='ignora il controllo RAM')
    a = ap.parse_args()

    if os.geteuid():
        sys.exit('Va eseguito con sudo')
    if a.peers < 1:
        sys.exit('--peers deve essere almeno 1')
    n_ns = int(a.peers * (1 + a.nat)) + 100
    with open('/proc/meminfo') as f:
        avail = int(dict(l.split(':') for l in f)['MemAvailable'].split()[0]) // 1024
    print('Namespace previsti: ~%d, RAM per la rete: ~%d MB (disponibile %d MB)'
          % (n_ns, n_ns * MB_PER_NS, avail))
    if n_ns * MB_PER_NS > avail * 0.8 and not a.force:
        sys.exit('RAM insufficiente: riduci --peers o --nat (oppure usa --force)')
    atexit.register(restore_kernel)     # eseguito anche in caso di errore
    tune_kernel(n_ns)
    if not a.no_shaping and not check_netem():
        sys.exit('netem non disponibile. Su Ubuntu: sudo apt install linux-modules-extra-$(uname -r)\n'
                 'oppure usa --no-shaping')

    setLogLevel('output')  # 'warning' nasconde l'output della CLI
    p2p = P2PNet(a)
    procs, ok = [], True
    try:
        p2p.start()
        ok = p2p.selftest()
        if a.app:
            procs = p2p.run_app()
        if not a.test:
            CLI(p2p.net)
    finally:
        for p in procs:
            p.terminate()
        print('Smonto la rete...')
        p2p.net.stop()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
