"""KIỂM TRA SAU (probe SLO) – nhóm 41. Đo từ góc nhìn người dùng, dựa trên hồ sơ mạng.

Không dùng verify_fault/ground truth của NIKA. Các phép đo:
  - ping 2 chiều giữa mỗi client và mỗi server (dns, web), và giữa mỗi DNS và mỗi web server;
    mỗi lần 5 gói (đạt = mất 0%), chạy song song;
  - DNS: mỗi client hỏi được mỗi DNS server (dig có trả lời);
  - HTTP: mỗi client lấy được trang của mỗi web server (mã 200);
  - BGP: mỗi router có đủ số phiên Established như hồ sơ.
SLO đạt = mọi phép đo đạt. Thử lại tối đa `lan` lần, cách nhau `cho` giây (chờ BGP hội tụ).
"""

from __future__ import annotations

import json
import time
from typing import Callable


def _ip(info: dict) -> str | None:
    for it in info.get("interfaces", {}).values():
        for ip in it.get("ipv4", []):
            return ip.split("/")[0]
    return None


def do_mot_lan(sh: Callable[[str, str], tuple[int, str]], ho_so: dict, so_goi: int = 5) -> list[dict]:
    """Một vòng đo. Các phép đo chạy song song (mỗi phép đo = 1 lệnh trong 1 container)."""
    from concurrent.futures import ThreadPoolExecutor

    nodes = ho_so["nodes"]
    clients = [n for n, i in nodes.items() if i["role"] == "client"]
    dns = [n for n, i in nodes.items() if i["role"] == "dns_server"]
    web = [n for n, i in nodes.items() if i["role"] == "web_server"]
    routers = [n for n, i in nodes.items() if i["role"] == "router"]

    viec = []  # (loại, nguồn, đích)
    for c in clients:
        for s in dns + web:
            viec += [("ping", c, s), ("ping", s, c)]
        viec += [("dns", c, s) for s in dns]
        viec += [("http", c, s) for s in web]
    for d in dns:                      # đường server↔server (vd dns→web đi qua leaf; bắt lỗi kiểu blackhole)
        for w in web:
            viec += [("ping", d, w), ("ping", w, d)]
    viec += [("bgp", r, None) for r in routers]

    def do(v):
        loai, a, b = v
        if loai == "ping":
            # so_goi gói, cách 0,2 s; đạt khi mất 0% (bắt được cả lỗi mất/hỏng gói một phần)
            rc, _ = sh(a, f"ping -c{so_goi} -i 0.2 -W1 -q {_ip(nodes[b])} | grep -q ' 0% packet loss'")
            return {"check": "ping", "src": a, "dst": b, "ok": rc == 0}
        if loai == "dns":
            rc, _ = sh(a, f"dig +time=2 +tries=1 @{_ip(nodes[b])} . NS > /dev/null")
            return {"check": "dns", "src": a, "dst": b, "ok": rc == 0}
        if loai == "http":
            _, out = sh(a, f"curl -s -m 4 -o /dev/null -w '%{{http_code}}' http://{_ip(nodes[b])}/")
            return {"check": "http", "src": a, "dst": b, "ok": out.strip().endswith("200"), "code": out.strip()[-3:]}
        can = len((nodes[a].get("bgp") or {}).get("neighbors", {}))
        _, js = sh(a, "vtysh -c 'show bgp summary json'")
        try:
            peers = json.loads(js).get("ipv4Unicast", {}).get("peers", {})
        except json.JSONDecodeError:
            peers = {}
        est = sum(1 for p in peers.values() if p.get("state") == "Established")
        return {"check": "bgp", "src": a, "ok": est >= can, "established": est, "expected": can}

    with ThreadPoolExecutor(max_workers=8) as ex:
        return list(ex.map(do, viec))


def kiem_tra_slo(sh, ho_so: dict, lan: int = 10, cho: float = 8.0) -> dict:
    """Đo tới khi đạt hoặc hết ~lan*cho giây (mặc định ~80 s). Đủ chờ BGP lập lại phiên sau khi gỡ chặn
    (bản thử 25/11: ca bgp_acl_block bị chấm 'không đạt' oan vì chỉ chờ 15 s)."""
    t0 = time.time()
    for k in range(1, lan + 1):
        kq = do_mot_lan(sh, ho_so)
        loi = [x for x in kq if not x["ok"]]
        if not loi:
            break
        if k < lan:
            time.sleep(cho)
    return {"ok": not loi, "lan_do": k, "so_phep_do": len(kq), "khong_dat": loi,
            "thoi_gian_s": round(time.time() - t0, 1)}
