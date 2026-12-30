#!/usr/bin/env python3
"""High-speed LAN (cluster) network for Mininet.

Launched exactly like p2pnet.py (same --app placeholders, same peers.csv,
same CLI), but the topology is that of a cluster:

    spine (bridge)
      +- tor1 (bridge) -- h1 ... h40
      +- tor2 (bridge) -- h41 ... h80
      +- ...

All nodes are in the SAME 10.0.0.0/16 subnet, with no gateway or NAT:
like a real LAN, so it also works with apps that use SO_DONTROUTE.
Requires p2pnet.py in the same folder.

Usage:  sudo python3 lannet.py --peers 2000 --app "..."
"""
import argparse, atexit, ipaddress, os, sys

import p2pnet as base
from mininet.cli import CLI
from mininet.log import setLogLevel

MAX_BRIDGE_PORTS = 1000   # the kernel allows at most 1024 ports per bridge


class LanNet(base.P2PNet):
    """Reuses start(), selftest() and run_app() from P2PNet; only the topology changes."""

    def bridge(self, name):
        sw = self.node(name)
        self.cmds[sw] += ['ip link add br0 type bridge stp_state 0',  # tree structure: no loops
                          'ip link set br0 up']
        return sw

    def port(self, sw, intf):
        self.cmds[sw] += ['ip link set %s mtu %d' % (intf.name, self.a.mtu),
                          'ip link set %s master br0' % intf.name,
                          'ip link set %s up' % intf.name]

    def shape_lan(self, node, intf, rate):
        """Latency in microseconds (p2pnet's shape() rounds to hundredths of a ms)."""
        a = self.a
        if a.no_shaping:
            return
        c = 'tc qdisc replace dev %s root netem' % intf.name
        if a.delay_us:
            c += ' delay %dus' % a.delay_us
            if a.jitter_us:   # warning: high jitter can reorder packets
                c += ' %dus' % a.jitter_us
        if a.loss:
            c += ' loss %.4f%%' % a.loss
        if rate:
            c += ' rate %dmbit' % rate
        # queue: about 1 ms at line rate plus the packets "in flight"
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
            ip = str(first + i + 1)                 # h1 = 10.0.0.2, the bootstrap, as h1 in p2pnet
            h = self.node('h%d' % (i + 1))
            l = self.net.addLink(h, tor)
            self.cmds[h] += ['ip addr flush dev %s' % l.intf1.name,
                             'ip addr add %s/16 dev %s' % (ip, l.intf1.name),
                             'ip link set %s mtu %d' % (l.intf1.name, a.mtu),
                             'ip link set %s up' % l.intf1.name]
            self.port(tor, l.intf2)
            self.shape_lan(h, l.intf1, a.rate)      # host egress
            self.shape_lan(tor, l.intf2, a.rate)    # switch egress towards the host
            self.peers.append(dict(name=h.name, ip=ip, public_ip=ip, nat='public',
                                   profile='lan', region='cluster', edge=tor.name))

    def build_routes(self):
        pass    # same subnet: no routing


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--peers', type=int, default=100)
    ap.add_argument('--rack-size', type=int, default=40, help='hosts per ToR switch')
    ap.add_argument('--rate', type=int, default=10000,
                    help='host-switch link bandwidth in Mbit/s (0 = unlimited)')
    ap.add_argument('--uplink-rate', type=int, default=40000,
                    help='ToR-spine link bandwidth in Mbit/s (0 = unlimited)')
    ap.add_argument('--delay-us', type=int, default=25,
                    help='latency of each link in each direction, microseconds')
    ap.add_argument('--jitter-us', type=int, default=0)
    ap.add_argument('--loss', type=float, default=0.0, help='packet loss, percent')
    ap.add_argument('--mtu', type=int, default=1500, help='9000 for jumbo frames')
    ap.add_argument('--no-shaping', action='store_true', help='no bandwidth limit or latency')
    ap.add_argument('--seed', type=int, default=42, help=argparse.SUPPRESS)
    ap.add_argument('--app', help='command run on each peer; placeholders {name} {ip} {public} {boot} {dir}')
    ap.add_argument('--stagger', type=float, default=0.05, help='seconds between two launches')
    ap.add_argument('--logs', default='logs')
    ap.add_argument('--csv', default='peers.csv')
    ap.add_argument('--test', action='store_true', help='run the self-test and exit, no CLI')
    ap.add_argument('--force', action='store_true', help='skip the RAM check')
    a = ap.parse_args()

    if os.geteuid():
        sys.exit('Must be run with sudo')
    if not 1 <= a.peers <= 60000:
        sys.exit('--peers must be between 1 and 60000')
    if not 1 <= a.rack_size <= MAX_BRIDGE_PORTS or -(-a.peers // a.rack_size) > MAX_BRIDGE_PORTS:
        sys.exit('--rack-size must be between 1 and %d, with at most %d racks'
                 % (MAX_BRIDGE_PORTS, MAX_BRIDGE_PORTS))
    n_ns = a.peers + -(-a.peers // a.rack_size) + 101
    with open('/proc/meminfo') as f:
        avail = int(dict(l.split(':') for l in f)['MemAvailable'].split()[0]) // 1024
    print('Expected namespaces: ~%d, RAM for the network: ~%d MB (available %d MB)'
          % (n_ns, n_ns * base.MB_PER_NS, avail))
    if n_ns * base.MB_PER_NS > avail * 0.8 and not a.force:
        sys.exit('Not enough RAM: reduce --peers (or use --force)')
    base.sh('modprobe bridge')
    atexit.register(base.restore_kernel)
    base.tune_kernel(n_ns)
    if not a.no_shaping and not base.check_netem():
        sys.exit('netem not available. On Ubuntu: sudo apt install linux-modules-extra-$(uname -r)\n'
                 'or use --no-shaping')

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
        print('Tearing down the network...')
        lan.net.stop()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
