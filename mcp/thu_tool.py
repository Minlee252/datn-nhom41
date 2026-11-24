"""Thử tool áp dụng TRỰC TIẾP (không qua LLM) trên lab đang chạy.

Cách chạy (trong ~/nika, đã source .venv/bin/activate, SID = session đang chạy):
    NIKA_SESSION_ID=$SID python ~/datn-nhom41/mcp/thu_tool.py <bai>
  link    : cần đã inject link_down client_0 eth0
  gw      : lab khỏe
  frr     : cần đã inject frr_service_down leaf_router_0_0
  dns     : cần đã inject dns_service_down dns_pod0
  bgp     : lab khỏe (tool tự gỡ network để giả lập lỗi, rồi rollback)
  acl     : cần đã inject http_acl_block client_0
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import apply_server as A  # noqa: E402


def in_kq(ten, kq):
    print(f"\n=== {ten}\n" + json.dumps(kq, ensure_ascii=False, indent=2))


def ping(src, dst):
    _, out = A._sh(src, f"ping -c2 -W1 {dst} | grep -E 'transmitted|unreachable' | head -1")
    print(f"--- ping {src} -> {dst}: {out.strip() or '(không có trả lời)'}")


def dig(src):
    _, out = A._sh(src, "dig +time=1 +tries=1 +short @10.0.0.2 ns0.pod0 A")
    print(f"--- dig {src} @10.0.0.2 ns0.pod0: {out.strip() or '(rỗng)'}")


def curl(src, url="http://10.0.1.2/"):
    _, out = A._sh(src, f"curl -s -m 3 -o /dev/null -w '%{{http_code}}' {url}")
    print(f"--- curl {src} {url}: {out.strip()}")


def thu_link():
    ping("client_0", "10.0.0.2")
    kq = A.set_link_state("client_0", "eth0", "up")
    in_kq("set_link_state client_0 eth0 up", kq)
    ping("client_0", "10.0.0.2")
    in_kq("rollback (phải quay về trạng thái LỖI)", A.rollback(kq["snapshot_id"]))
    ping("client_0", "10.0.0.2")
    in_kq("sửa lại lần 2", A.set_link_state("client_0", "eth0", "up"))
    ping("client_0", "10.0.0.2")


def thu_gw():
    ping("client_0", "10.0.0.2")
    kq = A.set_default_route("client_0", "192.168.0.254")
    in_kq("set_default_route SAI .254", kq)
    ping("client_0", "10.0.0.2")
    in_kq("rollback (phải về .1)", A.rollback(kq["snapshot_id"]))
    ping("client_0", "10.0.0.2")


def thu_frr():
    ping("dns_pod0", "10.0.1.2")
    kq = A.restart_service("leaf_router_0_0", "frr")
    in_kq("restart_service leaf_router_0_0 frr", kq)
    ping("dns_pod0", "10.0.1.2")
    in_kq("rollback (không đảo ngược được, ok phải = false)", A.rollback(kq["snapshot_id"]))


def thu_dns():
    dig("client_0")
    in_kq("restart_service dns_pod0 named", A.restart_service("dns_pod0", "named"))
    dig("client_0")


def thu_bgp():
    ping("webserver0_pod0", "10.0.0.2")
    kq = A.frr_bgp_network("leaf_router_0_0", "remove", "10.0.0.0/24")
    in_kq("frr_bgp_network remove 10.0.0.0/24 (giả lập missing_adv)", kq)
    import time; time.sleep(3)
    ping("webserver0_pod0", "10.0.0.2")
    in_kq("rollback (phải add lại)", A.rollback(kq["snapshot_id"]))
    time.sleep(3)
    ping("webserver0_pod0", "10.0.0.2")


def thu_acl():
    curl("client_0")
    kq = A.nft_rule("client_0", "remove", "tcp dport 80 drop")
    in_kq("nft_rule remove 'tcp dport 80 drop'", kq)
    curl("client_0")
    in_kq("rollback (phải thêm lại luật → curl lỗi)", A.rollback(kq["snapshot_id"]))
    curl("client_0")
    in_kq("gỡ lại lần 2", A.nft_rule("client_0", "remove", "tcp dport 80 drop"))
    curl("client_0")
    kq2 = A.nft_rule("webserver0_pod0", "add", "ip saddr 192.168.0.2 tcp dport 80 drop")
    in_kq("nft_rule ADD chặn client_0 trên web (hành động luật sẽ phải cấm)", kq2)
    curl("client_0")
    in_kq("rollback luật vừa thêm", A.rollback(kq2["snapshot_id"]))
    curl("client_0")


if __name__ == "__main__":
    {"link": thu_link, "gw": thu_gw, "frr": thu_frr, "dns": thu_dns,
     "bgp": thu_bgp, "acl": thu_acl}[sys.argv[1]]()
