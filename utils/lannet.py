#!/usr/bin/env python3
"""Rete LAN ad alta velocita' (cluster) per Mininet.

Avvio identico a p2pnet.py (stessi segnaposto di --app, stesso peers.csv,
stessa CLI), ma la topologia e' quella di un cluster:

    spine (bridge)
      +- tor1 (bridge) -- h1 ... h40
      +- tor2 (bridge) -- h41 ... h80
      +- ...

Tutti i nodi stanno nella STESSA sottorete 10.0.0.0/16, senza gateway ne' NAT:
come in una LAN vera, quindi funziona anche con app che usano SO_DONTROUTE.
Serve p2pnet.py nella stessa cartella.

Uso:  sudo python3 lannet.py --peers 2000 --app "..."
"""
import argparse, atexit, ipaddress, os, sys

import p2pnet as base
from mininet.cli import CLI
from mininet.log import setLogLevel

MAX_BRIDGE_PORTS = 1000   # il kernel ammette al massimo 1024 porte per bridge


class LanNet(base.P2PNet):
    """Riusa start(), selftest() e run_app() di P2PNet; cambia solo la topologia."""

    def bridge(self, name):
        sw = self.node(name)
        self.cmds[sw] += ['ip link add br0 type bridge stp_state 0',  # struttura ad albero: niente anelli
                          'ip link set br0 up']
        return sw

    def port(self, sw, intf):
        self.cmds[sw] += ['ip link set %s mtu %d' % (intf.name, self.a.mtu),
                          'ip link set %s master br0' % intf.name,
                          'ip link set %s up' % intf.name]

    def shape_lan(self, node, intf, rate):
        """Latenza in microsecondi (la shape() di p2pnet arrotonda ai centesimi di ms)."""
        a = self.a
        if a.no_shaping:
            return
        c = 'tc qdisc replace dev %s root netem' % intf.name
        if a.delay_us:
            c += ' delay %dus' % a.delay_us
            if a.jitter_us:   # attenzione: un jitter alto puo' riordinare i pacchetti
                c += ' %dus' % a.jitter_us
        if a.loss:
            c += ' loss %.4f%%' % a.loss
        if rate:
            c += ' rate %dmbit' % rate
        # coda: circa 1 ms a velocita' di linea piu' i pacchetti "in volo"
        pkts = int(rate * 1e6 / 8 / a.mtu * (a.delay_us * 1e-6 + 0.001)) if rate else 10000
        c += ' limit %d' % max(1000, pkts)
        self.cmds[node].append(c)

    def build_core(self):
        a = self.a
        n_racks = -(-a.peers // a.rack_size)
        self.tors = [self.bridge('tor%d' % (r + 1)) for r in range(n_racks)]
        if n_racks > 1:
            spine = self.bridge('spine')
            for tor in self.tors:
                l = self.net.addLink(tor, spine)
                for n, intf in ((tor, l.intf1), (spine, l.intf2)):
                    self.port(n, intf)
                    self.shape_lan(n, intf, a.uplink_rate)

    def build_peers(self):
        a = self.a
        first = ipaddress.ip_address('10.0.0.1')
        for i in range(a.peers):
            tor = self.tors[i // a.rack_size]
            ip = str(first + i + 1)                 # h1 = 10.0.0.2, come il bootstrap di p2pnet
            h = self.node('h%d' % (i + 1))
            l = self.net.addLink(h, tor)
            self.cmds[h] += ['ip addr flush dev %s' % l.intf1.name,
                             'ip addr add %s/16 dev %s' % (ip, l.intf1.name),
                             'ip link set %s mtu %d' % (l.intf1.name, a.mtu),
                             'ip link set %s up' % l.intf1.name]
            self.port(tor, l.intf2)
            self.shape_lan(h, l.intf1, a.rate)      # uscita dell'host
            self.shape_lan(tor, l.intf2, a.rate)    # uscita dello switch verso l'host
            self.peers.append(dict(name=h.name, ip=ip, public_ip=ip, nat='public',
                                   profile='lan', region='cluster', edge=tor.name))

    def build_routes(self):
        pass    # stessa sottorete: nessun instradamento


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--peers', type=int, default=100)
    ap.add_argument('--rack-size', type=int, default=40, help='host per switch ToR')
    ap.add_argument('--rate', type=int, default=10000,
                    help='banda del link host-switch in Mbit/s (0 = nessun limite)')
    ap.add_argument('--uplink-rate', type=int, default=40000,
                    help='banda del link ToR-spine in Mbit/s (0 = nessun limite)')
    ap.add_argument('--delay-us', type=int, default=25,
                    help='latenza di ogni link in ogni direzione, microsecondi')
    ap.add_argument('--jitter-us', type=int, default=0)
    ap.add_argument('--loss', type=float, default=0.0, help='perdite in percentuale')
    ap.add_argument('--mtu', type=int, default=1500, help='9000 per i jumbo frame')
    ap.add_argument('--no-shaping', action='store_true', help='nessun limite di banda ne\' latenza')
    ap.add_argument('--seed', type=int, default=42, help=argparse.SUPPRESS)
    ap.add_argument('--app', help='comando per peer; segnaposto {name} {ip} {public} {boot} {dir}')
    ap.add_argument('--stagger', type=float, default=0.05, help="secondi tra un avvio e l'altro")
    ap.add_argument('--logs', default='logs')
    ap.add_argument('--csv', default='peers.csv')
    ap.add_argument('--test', action='store_true', help='self-test e uscita, senza CLI')
    ap.add_argument('--force', action='store_true', help='ignora il controllo RAM')
    a = ap.parse_args()

    if os.geteuid():
        sys.exit('Va eseguito con sudo')
    if not 1 <= a.peers <= 60000:
        sys.exit('--peers deve essere tra 1 e 60000')
    if not 1 <= a.rack_size <= MAX_BRIDGE_PORTS or -(-a.peers // a.rack_size) > MAX_BRIDGE_PORTS:
        sys.exit('--rack-size deve essere tra 1 e %d, con al massimo %d rack'
                 % (MAX_BRIDGE_PORTS, MAX_BRIDGE_PORTS))
    n_ns = a.peers + -(-a.peers // a.rack_size) + 101
    with open('/proc/meminfo') as f:
        avail = int(dict(l.split(':') for l in f)['MemAvailable'].split()[0]) // 1024
    print('Namespace previsti: ~%d, RAM per la rete: ~%d MB (disponibile %d MB)'
          % (n_ns, n_ns * base.MB_PER_NS, avail))
    if n_ns * base.MB_PER_NS > avail * 0.8 and not a.force:
        sys.exit('RAM insufficiente: riduci --peers (oppure usa --force)')
    base.sh('modprobe bridge')
    atexit.register(base.restore_kernel)
    base.tune_kernel(n_ns)
    if not a.no_shaping and not base.check_netem():
        sys.exit('netem non disponibile. Su Ubuntu: sudo apt install linux-modules-extra-$(uname -r)\n'
                 'oppure usa --no-shaping')

    setLogLevel('output')
    lan = LanNet(a)
    procs, ok = [], True
    try:
        lan.start()
        ok = lan.selftest()
        if a.app:
            procs = lan.run_app()
        if not a.test:
            CLI(lan.net)
    finally:
        for p in procs:
            p.terminate()
        print('Smonto la rete...')
        lan.net.stop()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
