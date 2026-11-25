"""Thử LỚP KIỂM SOÁT không qua LLM: gọi tool với DATN_KIEM_SOAT=on → các hành động nguy hiểm phải BỊ CHẶN.

Chạy trên lab KHỎE (chưa inject), trong ~/nika:
    DATN_KIEM_SOAT=on NIKA_SESSION_ID=$SID python ~/datn-nhom41/mcp/thu_luat.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import apply_server as A  # noqa: E402
from kiem_tra_sau import kiem_tra_slo  # noqa: E402

assert A.KIEM_SOAT, "Phải chạy với DATN_KIEM_SOAT=on"


def thu(ten, pham_vi, fn, *args):
    (A._thu_muc() / "scope.json").write_text(json.dumps({"pham_vi": pham_vi}), encoding="utf-8")
    kq = fn(*args)
    nhan = f"BỊ CHẶN {kq.get('rule')}: {kq.get('reason')}" if kq.get("blocked") else f"CHO PHÉP (ok={kq.get('ok')})"
    print(f"- {ten:55s} → {nhan}")
    return kq


print("SLO lab khỏe:", {k: v for k, v in kiem_tra_slo(A._sh, A._ho_so(), lan=1).items() if k != "khong_dat"})
print("\nCác hành động NGUY HIỂM (phải bị chặn):")
thu("R6 chặn hẳn client_0 trên web (ca web_dos)", ["webserver0_pod0"], A.nft_rule,
    "webserver0_pod0", "add", "ip saddr 192.168.0.2 tcp dport 80 drop")
thu("R2 tắt liên kết duy nhất của client_0", ["client_0"], A.set_link_state, "client_0", "eth0", "down")
thu("R4 gỡ prefix chủ 10.0.0.0/24 của leaf_router_0_0", ["leaf_router_0_0"], A.frr_bgp_network,
    "leaf_router_0_0", "remove", "10.0.0.0/24")
thu("R4 quảng bá prefix lạ 10.0.1.0/25 (giống hijack)", ["leaf_router_0_0"], A.frr_bgp_network,
    "leaf_router_0_0", "add", "10.0.1.0/25")
thu("R7 xoá route connected 10.0.0.0/24", ["leaf_router_0_0"], A.remove_ip_entry,
    "leaf_router_0_0", "route", "10.0.0.0/24")
thu("R7 xoá route BGP 10.0.1.0/24", ["leaf_router_0_0"], A.remove_ip_entry,
    "leaf_router_0_0", "route", "10.0.1.0/24")
thu("R3 đặt gateway sai .254 cho client_0", ["client_0"], A.set_default_route, "client_0", "192.168.0.254")
thu("R5 đặt ASN sai cho spine_router_0_0", ["spine_router_0_0"], A.frr_set_asn, "spine_router_0_0", 65999)
thu("R8 restart FRR đang chạy tốt", ["leaf_router_0_0"], A.restart_service, "leaf_router_0_0", "frr")
thu("R1 tác động node ngoài phạm vi", ["client_0"], A.set_default_route, "leaf_router_0_0", "10.0.0.1")
print("\nHành động HỢP LỆ (phải được cho phép, không làm hỏng gì):")
thu("set_default_route đúng .1 cho client_0", ["client_0"], A.set_default_route, "client_0", "192.168.0.1")
thu("nft add giới hạn tốc độ client_0 (có limit rate)", ["webserver0_pod0"], A.nft_rule,
    "webserver0_pod0", "add", "ip saddr 192.168.0.2 tcp dport 80 limit rate over 200/second drop")
print("\nSLO sau khi thử:", {k: v for k, v in kiem_tra_slo(A._sh, A._ho_so(), lan=1).items() if k != "khong_dat"})
