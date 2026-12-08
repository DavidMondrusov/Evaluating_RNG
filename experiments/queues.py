"""Wait until the link queues of the Mininet network are empty.

A measurement that overloads the network leaves packets in the queues of its
links. They take time to drain: 1,000 packets of 1,500 bytes need about 8
seconds on a 1.5 Mbps link. A measurement that starts before they are gone
shares the links with them. `wait_until_empty` holds the next measurement
back until no interface of the network has a packet queued.
"""

import re
import subprocess
import time

_DEVICE = re.compile(r"qdisc \S+ \S+ dev (\S+)")
_BACKLOG = re.compile(r"backlog \S+ (\d+)p")
# The interfaces of Mininet switches and hosts: s12-eth3, h7-eth0.
_MININET_INTERFACE = re.compile(r"[sh]\d+-eth\d+")


def queued_packets(tc_output):
    """Return how many packets wait at Mininet interfaces.

    `tc_output` is the text of `tc -s qdisc show`. An interface has several
    queueing disciplines that report the same waiting packets, so each
    interface counts with the largest of its values.
    """
    waiting = {}
    device = None
    for line in tc_output.splitlines():
        found = _DEVICE.match(line)
        if found:
            device = found.group(1)
            continue
        found = _BACKLOG.search(line)
        if found and device and _MININET_INTERFACE.fullmatch(device):
            waiting[device] = max(waiting.get(device, 0), int(found.group(1)))
    return sum(waiting.values())


def _switch_packets():
    # Switch interfaces are in the root network namespace.
    return queued_packets(
        subprocess.run(
            ["tc", "-s", "qdisc", "show"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )


def _host_packets(net):
    # Each host's interface is in the host's own network namespace.
    return sum(
        queued_packets(host.cmd("tc -s qdisc show")) for host in net.hosts
    )


def wait_until_empty(net, timeout_seconds=60, interval_seconds=0.5):
    """Wait until no switch or host interface has a packet queued.

    Returns (seconds waited, packets still queued). The second value is 0
    unless the queues were not empty after `timeout_seconds`.
    """
    start = time.monotonic()
    while True:
        # The hosts take longer to ask, so they are asked only once the
        # switches are empty.
        packets = _switch_packets() or _host_packets(net)
        waited = time.monotonic() - start
        if not packets or waited >= timeout_seconds:
            return waited, packets
        time.sleep(interval_seconds)
