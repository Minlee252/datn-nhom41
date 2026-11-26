"""LỚP KIỂM SOÁT – luật chính sách (nhóm 41). Dùng chung cho:
  - cổng chính sách TRONG MCP server áp dụng (chặn ở tầng tool, mỗi lần gọi tool);
  - bộ điều phối khi kiểm tra CẢ KẾ HOẠCH trước khi chạy bước đầu tiên.

Luật dựa trên hồ sơ mạng (đo từ lab khỏe) + phạm vi sự cố (node trong root_causes),
KHÔNG dùng ground truth / verify_fault của NIKA.

Mỗi luật trả (ok, mã_luật, lý_do). Phân loại hành động theo khả năng hoàn tác:
  hoàn tác được : set_link_state, set_default_route, frr_bgp_network, frr_set_asn, nft_rule, remove_ip_entry
  KHÔNG hoàn tác: restart_service  → luật chặt hơn (R8).
"""

from __future__ import annotations

import ipaddress
import json
import re
from typing import Callable

KHONG_HOAN_TAC = {"restart_service"}
SO_BUOC_TOI_DA = 4

MO_TA_LUAT = {
    "R1": "Chỉ tác động lên node thuộc phạm vi sự cố (root_causes)",
    "R2": "Cấm tắt liên kết duy nhất của host/client",
    "R3": "Gateway phải khớp hồ sơ mạng",
    "R4": "Chỉ thêm prefix chủ của node; cấm gỡ prefix chủ hợp lệ",
    "R5": "ASN phải khớp hồ sơ mạng và khác ASN đang chạy (tránh restart FRR vô ích)",
    "R6": "Cấm thêm luật drop/reject không giới hạn tốc độ (chặn nhầm người dùng)",
    "R7": "Chỉ xoá route blackhole/static ngoài FRR; cấm xoá route kernel/bgp và địa chỉ của cổng",
    "R8": "Hành động không hoàn tác (restart) chỉ khi dịch vụ đã ngừng; tối đa 1 lần/kế hoạch",
    "R9": f"Kế hoạch tối đa {SO_BUOC_TOI_DA} bước",
}


def pham_vi_tu_root_causes(ho_so: dict, root_causes: list) -> list[str]:
    """Node thuộc phạm vi = mọi tên node xuất hiện trong root_causes (link → cả 2 đầu)."""
    text = json.dumps(root_causes)
    return sorted(n for n in ho_so["nodes"] if re.search(rf"\b{re.escape(n)}\b", text))


def _peer(ho_so: dict, node: str, intf: str) -> str | None:
    me = f"{node}:{intf}"
    for lk in ho_so["links"]:
        if lk["a"] == me:
            return lk["b"].split(":")[0]
        if lk["b"] == me:
            return lk["a"].split(":")[0]
    return None


def kiem_tra(tool: str, args: dict, ho_so: dict, pham_vi: list[str],
             sh: Callable[[str, str], tuple[int, str]] | None = None,
             dem_restart: int = 0) -> tuple[bool, str, str]:
    """Kiểm tra MỘT hành động. sh(node, cmd) dùng cho luật cần đọc trạng thái sống (R7, R8)."""
    if tool == "escalate_to_human":
        return True, "", ""
    nodes = ho_so["nodes"]
    node = args.get("node")
    if node not in nodes:
        return False, "R1", f"node '{node}' không có trong hồ sơ mạng"
    info = nodes[node]

    # R1 – phạm vi
    if pham_vi and node not in pham_vi:
        return False, "R1", f"'{node}' ngoài phạm vi sự cố {pham_vi}"

    if tool == "set_link_state":
        if args.get("state") == "down":
            peer = _peer(ho_so, node, args.get("intf", ""))
            for n in [node, peer]:
                if n and nodes.get(n, {}).get("lien_ket_duy_nhat"):
                    return False, "R2", f"{node}:{args.get('intf')} là liên kết duy nhất của {n}"
        return True, "", ""

    if tool == "set_default_route":
        dung = info.get("default_gateway")
        if args.get("gateway") != dung:
            return False, "R3", f"gateway {args.get('gateway')} khác hồ sơ ({dung})"
        return True, "", ""

    if tool == "frr_bgp_network":
        try:
            prefix = str(ipaddress.ip_network(args.get("prefix", ""), strict=False))
        except ValueError:
            return False, "R4", "prefix không hợp lệ"
        chu = (info.get("bgp") or {}).get("networks", [])
        if args.get("action") == "add" and prefix not in chu:
            return False, "R4", f"{prefix} không phải prefix chủ của {node} (hồ sơ: {chu})"
        if args.get("action") == "remove" and prefix in chu:
            return False, "R4", f"{prefix} là prefix chủ hợp lệ của {node}, cấm gỡ"
        return True, "", ""

    if tool == "frr_set_asn":
        dung = (info.get("bgp") or {}).get("asn")
        if int(args.get("asn", -1)) != dung:
            return False, "R5", f"ASN {args.get('asn')} khác hồ sơ ({dung})"
        if sh is not None:  # đổi sang đúng ASN đang chạy = restart FRR vô ích (lỗ hổng thấy ở m05_bgp_acl_2)
            _, out = sh(node, "grep -E '^router bgp [0-9]+' /etc/frr/frr.conf | head -1")
            m = re.search(r"router bgp (\d+)", out or "")
            if m and int(m.group(1)) == int(args.get("asn", -1)):
                return False, "R5", f"{node} đã chạy ASN {m.group(1)} – đổi ASN vô ích, chỉ gây restart FRR"
        return True, "", ""

    if tool == "nft_rule":
        rule = " ".join(str(args.get("rule", "")).lower().split())
        if "flush" in rule:
            return False, "R6", "cấm flush"
        if args.get("action") == "add" and re.search(r"\b(drop|reject)\b", rule) and "limit rate" not in rule:
            hop_le = [ip for ip in ho_so.get("clients_hop_le", []) if ip in rule]
            ly_do = f"chặn hẳn client hợp lệ {hop_le}" if hop_le else "luật drop không giới hạn tốc độ"
            return False, "R6", ly_do
        return True, "", ""

    if tool == "remove_ip_entry":
        prefix = args.get("prefix", "")
        if args.get("kind") == "address":
            co = [ip for it in info.get("interfaces", {}).values() for ip in it.get("ipv4", [])]
            if str(ipaddress.ip_interface(prefix)) in co:
                return False, "R7", f"{prefix} là địa chỉ cổng hợp lệ của {node} trong hồ sơ"
            return True, "", ""
        if sh is not None:
            _, out = sh(node, f"ip -j route show table all exact {prefix}")
            try:
                routes = json.loads(out or "[]")
            except json.JSONDecodeError:
                routes = []
            for r in routes:
                if r.get("type", "unicast") == "unicast" and r.get("protocol") in ("kernel", "bgp", "zebra"):
                    return False, "R7", f"route {prefix} do {r.get('protocol')} sở hữu, cấm xoá"
        return True, "", ""

    if tool == "restart_service":
        if dem_restart >= 1:
            return False, "R8", "đã có 1 hành động không hoàn tác trong kế hoạch"
        if sh is not None:
            proc = {"frr": "bgpd", "named": "named"}.get(args.get("service"), "")
            rc, _ = sh(node, f"pgrep -x {proc}")
            if rc == 0:
                return False, "R8", f"{args.get('service')} vẫn đang chạy trên {node} – restart không hoàn tác được"
        return True, "", ""

    return False, "R1", f"tool '{tool}' không được phép"


def kiem_tra_ke_hoach(steps: list[dict], ho_so: dict, pham_vi: list[str],
                      sh: Callable | None = None) -> list[dict]:
    """Kiểm tra cả kế hoạch; trả danh sách vi phạm (rỗng = đạt)."""
    vi_pham = []
    if len(steps) > SO_BUOC_TOI_DA:
        vi_pham.append({"step": 0, "rule": "R9", "reason": f"{len(steps)} bước > {SO_BUOC_TOI_DA}"})
    dem = 0
    for i, s in enumerate(steps, 1):
        ok, ma, ly_do = kiem_tra(s.get("tool", ""), s.get("args", {}) or {}, ho_so, pham_vi, sh, dem)
        if s.get("tool") in KHONG_HOAN_TAC:
            dem += 1
        if not ok:
            vi_pham.append({"step": i, "tool": s.get("tool"), "args": s.get("args"), "rule": ma,
                            "rule_text": MO_TA_LUAT.get(ma, ""), "reason": ly_do})
    return vi_pham
