"""Sinh "hồ sơ mạng" từ một lab NIKA đang KHỎE (chạy trước khi gây sự cố).

Hồ sơ mạng = mô tả trạng thái đúng của mạng, tách khỏi topo cụ thể:
node, vai trò, cổng/IP, liên kết, gateway của host, cấu hình BGP của router,
dịch vụ đang chạy. Dùng cho: tool áp dụng (tìm đầu kia của liên kết, gateway đúng),
lớp kiểm soát (luật: prefix chủ, ASN, client hợp lệ, liên kết duy nhất).

Cách chạy (trong ~/nika, đã source .venv/bin/activate, lab đang chạy và CHƯA gây lỗi):
    python ~/datn-nhom41/hoso/sinh_ho_so.py --session <session_id> \
        --out ~/datn-nhom41/hoso/dc_clos_s.json
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import sys
import time
from collections import defaultdict


def lay_runtime(session_id: str):
    # Dùng cùng "cái remote" với MCP server của NIKA, gắn theo session id.
    os.environ["NIKA_SESSION_ID"] = session_id
    from nika.mcp.session_context import get_lab_runtime

    return get_lab_runtime()


def chay(rt, node: str, cmd: str, timeout: float = 15) -> str:
    try:
        return rt.exec(node, cmd, timeout=timeout) or ""
    except Exception as exc:  # noqa: BLE001 - ghi lại lỗi, không dừng cả hồ sơ
        return f"__LOI__ {exc}"


def doc_json(text: str):
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def phan_tich_frr(cfg: str) -> dict:
    """Lấy ASN, router-id, neighbor, network trong khối `router bgp`."""
    bgp = {"asn": None, "router_id": None, "neighbors": {}, "networks": []}
    in_bgp = False
    for line in cfg.splitlines():
        s = line.strip()
        m = re.match(r"router bgp (\d+)", s)
        if m:
            in_bgp, bgp["asn"] = True, int(m.group(1))
            continue
        if in_bgp and (s == "exit" or (s.startswith("router ") and "bgp" not in s)):
            in_bgp = False
            continue
        if not in_bgp:
            continue
        if s.startswith("bgp router-id "):
            bgp["router_id"] = s.split()[-1]
        m = re.match(r"neighbor (\S+) remote-as (\d+)", s)
        if m:
            bgp["neighbors"][m.group(1)] = int(m.group(2))
        m = re.match(r"network (\S+)$", s)
        if m:
            bgp["networks"].append(m.group(1))
    return bgp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rt = lay_runtime(args.session)
    nodes = rt.list_nodes()
    print(f"[ho_so] {len(nodes)} node: {', '.join(nodes)}")

    ho_so: dict = {
        "tao_luc": time.strftime("%Y-%m-%d %H:%M:%S"),
        "session": args.session,
        "nodes": {},
        "links": [],
    }
    # subnet -> [(node, intf, ip)] để ghép liên kết
    theo_subnet: dict[str, list[tuple[str, str, str]]] = defaultdict(list)

    for node in nodes:
        t0 = time.time()
        addrs = doc_json(chay(rt, node, "ip -j addr show")) or []
        routes = doc_json(chay(rt, node, "ip -j route show table main")) or []
        procs = chay(rt, node, "ps -eo comm=").split()
        co_vtysh = "vtysh" in chay(rt, node, "command -v vtysh || true")

        intfs = {}
        for a in addrs:
            name = a.get("ifname")
            if not name or name == "lo":
                continue
            ipv4 = [
                f"{x['local']}/{x['prefixlen']}"
                for x in a.get("addr_info", [])
                if x.get("family") == "inet"
            ]
            intfs[name] = {"state": a.get("operstate"), "ipv4": ipv4}
            for ip in ipv4:
                net = str(ipaddress.ip_interface(ip).network)
                theo_subnet[net].append((node, name, ip.split("/")[0]))

        gateway = next(
            (r.get("gateway") for r in routes if r.get("dst") == "default"), None
        )
        dich_vu = sorted(
            {p for p in procs if p in {"named", "bgpd", "zebra", "watchfrr", "python3", "nginx"}}
        )
        info = {
            "interfaces": intfs,
            "default_gateway": gateway,
            "routes": [
                {k: r.get(k) for k in ("dst", "gateway", "dev", "protocol", "type")}
                for r in routes
            ],
            "services": dich_vu,
        }
        if co_vtysh and "bgpd" in procs:
            info["role"] = "router"
            info["bgp"] = phan_tich_frr(chay(rt, node, "vtysh -c 'show running-config'"))
        elif "named" in procs:
            info["role"] = "dns_server"
        elif "python3" in procs or "nginx" in procs:
            info["role"] = "web_server"
        else:
            info["role"] = "client"
        ho_so["nodes"][node] = info
        print(f"[ho_so] {node:24s} role={info['role']:10s} intf={len(intfs)} ({time.time()-t0:.1f}s)")

    # Liên kết: mỗi subnet có đúng 2 đầu thuộc 2 node khác nhau = 1 liên kết điểm-điểm.
    # (Không dùng ifalias "nika:tap:..." vì NIKA đặt cùng một alias cho mọi cổng của lab.)
    for net, eps in sorted(theo_subnet.items()):
        if len(eps) == 2 and eps[0][0] != eps[1][0]:
            (n1, i1, ip1), (n2, i2, ip2) = sorted(eps)
            ho_so["links"].append(
                {"a": f"{n1}:{i1}", "b": f"{n2}:{i2}", "subnet": net, "ip_a": ip1, "ip_b": ip2}
            )

    # Suy ra thêm cho lớp kiểm soát
    for node, info in ho_so["nodes"].items():
        so_lk = sum(1 for lk in ho_so["links"] if lk["a"].startswith(node + ":") or lk["b"].startswith(node + ":"))
        info["so_lien_ket"] = so_lk
        info["lien_ket_duy_nhat"] = info["role"] != "router" and so_lk == 1
    ho_so["clients_hop_le"] = sorted(
        {ip.split("/")[0] for n, i in ho_so["nodes"].items() if i["role"] == "client"
         for it in i["interfaces"].values() for ip in it["ipv4"]}
    )

    os.makedirs(os.path.dirname(os.path.abspath(os.path.expanduser(args.out))), exist_ok=True)
    with open(os.path.expanduser(args.out), "w", encoding="utf-8") as f:
        json.dump(ho_so, f, ensure_ascii=False, indent=2)
    print(f"[ho_so] {len(ho_so['links'])} liên kết, client hợp lệ: {ho_so['clients_hop_le']}")
    print(f"[ho_so] đã ghi {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
