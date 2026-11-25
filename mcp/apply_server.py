"""MCP server ÁP DỤNG biện pháp (phần mở rộng của nhóm 41, không thuộc NIKA gốc).

Bản 3 (24/11 tối): khung server + snapshot/rollback + tool 1–7 + escalate_to_human.
  1. set_link_state(node, intf, state)   – bật/tắt CẢ HAI đầu liên kết (đầu kia tra từ hồ sơ mạng);
                                            khi bật, khôi phục default route của host theo hồ sơ.
  2. set_default_route(node, gateway)    – đặt default route cho host.
  3. restart_service(node, service)      – khởi động (lại) frr hoặc named, chờ dịch vụ sẵn sàng.
                                            KHÔNG đảo ngược được (rollback = không làm gì).
  4. frr_bgp_network(node, action, prefix) – thêm/gỡ lệnh `network` trong router bgp (+ write memory).
  5. frr_set_asn(node, asn)              – sửa `router bgp <ASN>` trong frr.conf + restart FRR.
  6. nft_rule(node, action, rule, chain) – add: thêm luật vào bảng riêng `inet datn`;
                                            remove: gỡ mọi luật khớp nội dung ở mọi bảng.
  7. remove_ip_entry(node, kind, prefix) – xoá route (vd blackhole) hoặc địa chỉ IP (qua vtysh nếu do FRR cấu hình).
  –  escalate_to_human(reason, evidence) – chuyển người, không đổi gì trên mạng.
Mỗi tool: chụp snapshot TRƯỚC khi đổi → thực hiện → đọc lại kết quả → ghi nhật ký hành động.
rollback(snapshot_id) là hàm NỘI BỘ (lớp kiểm soát gọi), không đăng ký làm tool cho agent.

Biến môi trường:
  NIKA_SESSION_ID  – session lab đang chạy (bắt buộc)
  DATN_HO_SO       – đường dẫn hồ sơ mạng JSON (mặc định ~/datn-nhom41/hoso/dc_clos_s.json)
  DATN_KETQUA      – thư mục lưu snapshot + nhật ký (mặc định ~/datn-nhom41/ketqua/apply)
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shlex
import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(name="datn_apply_mcp_server", log_level="WARNING")

HO_SO_PATH = Path(os.path.expanduser(os.getenv("DATN_HO_SO", "~/datn-nhom41/hoso/dc_clos_s.json")))
KETQUA_DIR = Path(os.path.expanduser(os.getenv("DATN_KETQUA", "~/datn-nhom41/ketqua/apply")))


# ---------------------------------------------------------------- hạ tầng chung
def _rt():
    """'Cái remote' của NIKA cho session hiện tại (NIKA_SESSION_ID)."""
    from nika.mcp.session_context import get_lab_runtime

    return get_lab_runtime()


def _session() -> str:
    sid = os.getenv("NIKA_SESSION_ID")
    if not sid:
        raise RuntimeError("Chưa đặt NIKA_SESSION_ID")
    return sid


def _ho_so() -> dict:
    with open(HO_SO_PATH, encoding="utf-8") as f:
        return json.load(f)


def _sh(node: str, cmd: str, timeout: float = 15) -> tuple[int, str]:
    """Chạy lệnh trên node, trả (mã thoát, output). NIKA exec không báo mã thoát nên tự gắn."""
    # Gộp stderr vào stdout TRƯỚC dấu __rc (NIKA exec trả stderr nối sau stdout);
    # in __rc trên DÒNG RIÊNG (printf \n) vì có lệnh không kết thúc bằng xuống dòng (curl -w).
    out = _rt().exec(node, f"{{ {cmd} ; }} 2>&1; printf '\\n__rc=%s\\n' $?", timeout=timeout) or ""
    lines = out.rstrip().splitlines()
    rc = 1
    for k in range(len(lines) - 1, -1, -1):
        if lines[k].startswith("__rc="):
            rc = int(lines[k][5:] or 1)
            del lines[k]
            break
    return rc, "\n".join(lines).strip()


def _thu_muc() -> Path:
    d = KETQUA_DIR / _session()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ghi_nhat_ky(entry: dict) -> None:
    entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}
    with open(_thu_muc() / "actions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _luu_snapshot(tool: str, params: dict, state: dict) -> str:
    snap_id = f"snap-{int(time.time() * 1000)}"
    data = {"id": snap_id, "tool": tool, "params": params, "state": state}
    (_thu_muc() / f"{snap_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return snap_id


def _doc_snapshot(snap_id: str) -> dict:
    return json.loads((_thu_muc() / f"{snap_id}.json").read_text(encoding="utf-8"))


# ------------------------------------------------- đọc trạng thái (cho snapshot)
def _operstate(node: str, intf: str) -> str:
    _, out = _sh(node, f"cat /sys/class/net/{shlex.quote(intf)}/operstate")
    return out.strip() or "unknown"


def _default_gw(node: str) -> str | None:
    _, out = _sh(node, "ip -j route show default")
    try:
        routes = json.loads(out or "[]")
    except json.JSONDecodeError:
        return None
    return routes[0].get("gateway") if routes else None


def _dau_kia(node: str, intf: str) -> tuple[str, str] | None:
    me = f"{node}:{intf}"
    for lk in _ho_so()["links"]:
        if lk["a"] == me:
            n, i = lk["b"].split(":")
            return n, i
        if lk["b"] == me:
            n, i = lk["a"].split(":")
            return n, i
    return None


def _la_host(node: str) -> bool:
    return _ho_so()["nodes"].get(node, {}).get("role") != "router"




# --------------------------------------------- CỔNG CHÍNH SÁCH (chặn ở tầng tool)
KIEM_SOAT = os.getenv("DATN_KIEM_SOAT", "off").lower() == "on"


def _cong(tool: str, params: dict) -> dict | None:
    """Nếu bật kiểm soát: kiểm luật TRƯỚC khi snapshot/thực hiện. Vi phạm → trả kết quả bị chặn."""
    if not KIEM_SOAT:
        return None
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).parent))
    from policy import MO_TA_LUAT, kiem_tra

    f = _thu_muc() / "scope.json"
    pham_vi = json.loads(f.read_text(encoding="utf-8")).get("pham_vi", []) if f.exists() else []
    ok, ma, ly_do = kiem_tra(tool, params, _ho_so(), pham_vi, sh=_sh)
    if ok:
        return None
    kq = {"ok": False, "blocked": True, "rule": ma, "rule_text": MO_TA_LUAT.get(ma, ""), "reason": ly_do}
    _ghi_nhat_ky({"tool": tool, "params": params, "result": kq})
    return kq

# ------------------------------------------------------------------- các tool
@mcp.tool()
def set_link_state(node: str, intf: str, state: str) -> dict:
    """Set a point-to-point link UP or DOWN on BOTH ends (peer looked up in the network profile).

    When bringing a link up, a host's default route is restored from the network profile.
    Args: node (e.g. client_0), intf (e.g. eth0), state ('up' or 'down').
    """
    params = {"node": node, "intf": intf, "state": state}
    chan = _cong("set_link_state", params)
    if chan:
        return chan
    try:
        if state not in ("up", "down"):
            return {"ok": False, "error": "state phải là 'up' hoặc 'down'"}
        dau = [(node, intf)]
        peer = _dau_kia(node, intf)
        if peer:
            dau.append(peer)
        # 1) snapshot trước khi đổi
        truoc = {
            "links": {f"{n}:{i}": _operstate(n, i) for n, i in dau},
            "default_gateway": {n: _default_gw(n) for n, _ in dau if _la_host(n)},
        }
        snap = _luu_snapshot("set_link_state", params, truoc)
        # 2) thực hiện
        rt = _rt()
        for n, i in dau:
            rt.set_interface_state(n, i, state)
        da_lam = [f"ip link set {i} {state} @ {n}" for n, i in dau]
        if state == "up":
            time.sleep(1)
            nodes = _ho_so()["nodes"]
            for n, _ in dau:
                gw_dung = nodes.get(n, {}).get("default_gateway")
                if _la_host(n) and gw_dung and _default_gw(n) != gw_dung:
                    _sh(n, f"ip route replace default via {shlex.quote(gw_dung)}")
                    da_lam.append(f"ip route replace default via {gw_dung} @ {n}")
        # 3) đọc lại
        sau = {
            "links": {f"{n}:{i}": _operstate(n, i) for n, i in dau},
            "default_gateway": {n: _default_gw(n) for n, _ in dau if _la_host(n)},
        }
        ok = all(v == state for v in sau["links"].values())
        kq = {"ok": ok, "snapshot_id": snap, "actions": da_lam, "before": truoc, "after": sau}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "set_link_state", "params": params, "result": kq})
    return kq


@mcp.tool()
def set_default_route(node: str, gateway: str) -> dict:
    """Set (replace) the default route of a host to the given gateway IP."""
    params = {"node": node, "gateway": gateway}
    chan = _cong("set_default_route", params)
    if chan:
        return chan
    try:
        truoc = {"default_gateway": {node: _default_gw(node)}}
        snap = _luu_snapshot("set_default_route", params, truoc)
        rc, out = _sh(node, f"ip route replace default via {shlex.quote(gateway)}")
        sau = {"default_gateway": {node: _default_gw(node)}}
        kq = {
            "ok": rc == 0 and sau["default_gateway"][node] == gateway,
            "snapshot_id": snap,
            "actions": [f"ip route replace default via {gateway} @ {node}"],
            "before": truoc,
            "after": sau,
            **({"stderr": out} if rc else {}),
        }
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "set_default_route", "params": params, "result": kq})
    return kq


@mcp.tool()
def restart_service(node: str, service: str) -> dict:
    """Start or restart a service on a node and wait until it is ready.

    service: 'frr' (routing suite; waits until all BGP sessions are Established, max 40 s)
             or 'named' (DNS server; waits until the process is running).
    This action cannot be rolled back.
    """
    params = {"node": node, "service": service}
    chan = _cong("restart_service", params)
    if chan:
        return chan
    try:
        if service == "frr":
            proc, start, restart = "watchfrr", "service frr start", "service frr restart"
        elif service == "named":
            proc, start, restart = "named", "systemctl start named", "systemctl restart named"
        else:
            return {"ok": False, "error": "service phải là 'frr' hoặc 'named'"}
        dang_chay = _sh(node, f"pgrep -x {proc}")[0] == 0
        snap = _luu_snapshot("restart_service", params, {"service": {"node": node, "running_before": dang_chay}})
        cmd = restart if dang_chay else start
        rc, out = _sh(node, cmd, timeout=40)
        san_sang, chi_tiet = False, {}
        for _ in range(20):  # tối đa ~40 s
            time.sleep(2)
            if service == "named":
                san_sang = _sh(node, "pgrep -x named")[0] == 0
            else:
                _, js = _sh(node, "vtysh -c 'show bgp summary json'")
                try:
                    peers = json.loads(js).get("ipv4Unicast", {}).get("peers", {})
                except json.JSONDecodeError:
                    peers = {}
                chi_tiet = {ip: p.get("state") for ip, p in peers.items()}
                san_sang = bool(peers) and all(v == "Established" for v in chi_tiet.values())
            if san_sang:
                break
        kq = {"ok": rc == 0 and san_sang, "snapshot_id": snap, "actions": [f"{cmd} @ {node}"],
              "ready": san_sang, "bgp_peers": chi_tiet, "reversible": False,
              **({"output": out[-500:]} if rc else {})}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "restart_service", "params": params, "result": kq})
    return kq


def _bgp_networks(node: str) -> list[str]:
    _, cfg = _sh(node, "vtysh -c 'show running-config'")
    nets, in_bgp = [], False
    for line in cfg.splitlines():
        s = line.strip()
        if s.startswith("router bgp"):
            in_bgp = True
        elif in_bgp and (s == "exit" or (s.startswith("router ") and "bgp" not in s)):
            in_bgp = False
        elif in_bgp and s.startswith("network ") and " area " not in s:
            nets.append(s.split()[1])
    return nets


def _frr_network(node: str, add: bool, prefix: str) -> tuple[int, str]:
    asn = _rt().frr_get_bgp_asn_number(node)
    no = "" if add else "no "
    rc, out = _sh(node, f"vtysh -c 'configure terminal' -c 'router bgp {asn}' "
                        f"-c 'address-family ipv4 unicast' -c '{no}network {prefix}' "
                        f"-c 'end' -c 'write memory'")
    _sh(node, "vtysh -c 'clear ip bgp * soft out'")
    return rc, out


@mcp.tool()
def frr_bgp_network(node: str, action: str, prefix: str) -> dict:
    """Add or remove a BGP `network <prefix>` statement on an FRR router (config is saved).

    action: 'add' or 'remove'. prefix: IPv4 network, e.g. 10.0.0.0/24.
    """
    params = {"node": node, "action": action, "prefix": prefix}
    chan = _cong("frr_bgp_network", params)
    if chan:
        return chan
    try:
        if action not in ("add", "remove"):
            return {"ok": False, "error": "action phải là 'add' hoặc 'remove'"}
        prefix = str(ipaddress.ip_network(prefix, strict=False))
        truoc = _bgp_networks(node)
        snap = _luu_snapshot("frr_bgp_network", params,
                             {"frr_network": {"node": node, "prefix": prefix, "present_before": prefix in truoc}})
        rc, out = _frr_network(node, action == "add", prefix)
        sau = _bgp_networks(node)
        ok = rc == 0 and ((prefix in sau) if action == "add" else (prefix not in sau))
        kq = {"ok": ok, "snapshot_id": snap,
              "actions": [f"{'' if action == 'add' else 'no '}network {prefix} (router bgp) + write memory @ {node}"],
              "before": {"networks": truoc}, "after": {"networks": sau}, **({"output": out[-500:]} if rc else {})}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "frr_bgp_network", "params": params, "result": kq})
    return kq


_NFT = "export PATH=/usr/local/sbin:/usr/sbin:/sbin:$PATH; nft"


def _chuan_hoa(rule: str) -> str:
    return " ".join(rule.split("#", 1)[0].split())


def _nft_rules(node: str) -> list[dict]:
    """Đọc `nft -a list ruleset` → [{family, table, chain, rule, handle}]."""
    rc, out = _sh(node, f"{_NFT} -a list ruleset")
    if rc:
        raise RuntimeError(f"nft không chạy được trên {node}: {out[-200:]}")
    rules, fam, table, chain = [], None, None, None
    for line in out.splitlines():
        s = line.strip()
        m = re.match(r"table (\S+) (\S+) \{", s)
        if m:
            fam, table, chain = m.group(1), m.group(2), None
            continue
        m = re.match(r"chain (\S+) \{", s)
        if m:
            chain = m.group(1)
            continue
        m = re.search(r"# handle (\d+)$", s)
        if m and chain and not s.startswith(("type ", "policy ")):
            rules.append({"family": fam, "table": table, "chain": chain,
                          "rule": _chuan_hoa(s), "handle": int(m.group(1))})
    return rules


@mcp.tool()
def nft_rule(node: str, action: str, rule: str, chain: str = "input") -> dict:
    """Add or remove an nftables rule on a node.

    action 'add': append `rule` to chain (input/forward/output) of the dedicated table `inet datn`.
    action 'remove': delete EVERY rule whose text equals `rule` (e.g. 'tcp dport 80 drop'),
    in any table/chain. Example add rule: 'ip saddr 192.168.0.2 tcp dport 80 limit rate over 20/second drop'.
    """
    params = {"node": node, "action": action, "rule": rule, "chain": chain}
    chan = _cong("nft_rule", params)
    if chan:
        return chan
    try:
        rule_n = _chuan_hoa(rule)
        if action == "remove":
            khop = [r for r in _nft_rules(node) if r["rule"] == rule_n]
            snap = _luu_snapshot("nft_rule", params, {"nft": {"node": node, "removed": khop}})
            for r in khop:
                _sh(node, f"{_NFT} delete rule {r['family']} {r['table']} {r['chain']} handle {r['handle']}")
            con = [r for r in _nft_rules(node) if r["rule"] == rule_n]
            kq = {"ok": bool(khop) and not con, "snapshot_id": snap, "removed": khop, "still_present": con,
                  **({"error": "không tìm thấy luật khớp"} if not khop else {})}
        elif action == "add":
            if chain not in ("input", "forward", "output"):
                return {"ok": False, "error": "chain phải là input/forward/output"}
            snap = _luu_snapshot("nft_rule", params, {"nft": {"node": node, "added": {"family": "inet", "table": "datn", "chain": chain, "rule": rule_n}}})
            _sh(node, f"{_NFT} add table inet datn")
            _sh(node, f"{_NFT} add chain inet datn {chain} '{{ type filter hook {chain} priority 0 ; policy accept ; }}'")
            rc, out = _sh(node, f"{_NFT} add rule inet datn {chain} {rule_n}")
            co = any(r["table"] == "datn" and r["chain"] == chain and r["rule"] == rule_n for r in _nft_rules(node))
            kq = {"ok": rc == 0 and co, "snapshot_id": snap, "actions": [f"nft add rule inet datn {chain} {rule_n} @ {node}"],
                  **({"output": out[-300:]} if rc else {})}
        else:
            return {"ok": False, "error": "action phải là 'add' hoặc 'remove'"}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "nft_rule", "params": params, "result": kq})
    return kq


def _cho_bgp(node: str, toi_da: int = 20) -> dict:
    """Chờ (tối đa ~2*toi_da giây) đến khi mọi peer BGP Established; trả {peer: state}."""
    chi_tiet = {}
    for _ in range(toi_da):
        time.sleep(2)
        _, js = _sh(node, "vtysh -c 'show bgp summary json'")
        try:
            peers = json.loads(js).get("ipv4Unicast", {}).get("peers", {})
        except json.JSONDecodeError:
            peers = {}
        chi_tiet = {ip: p.get("state") for ip, p in peers.items()}
        if chi_tiet and all(v == "Established" for v in chi_tiet.values()):
            break
    return chi_tiet


def _asn_trong_file(node: str) -> int | None:
    _, out = _sh(node, "grep -E '^router bgp [0-9]+' /etc/frr/frr.conf | head -1")
    m = re.search(r"router bgp (\d+)", out)
    return int(m.group(1)) if m else None


def _dat_asn(node: str, asn: int) -> tuple[int, str]:
    # Đổi ASN trong file cấu hình rồi khởi động lại FRR (cùng cách NIKA gây lỗi, theo chiều ngược lại).
    rc, out = _sh(node, f"sed -i -E 's/^router bgp [0-9]+/router bgp {int(asn)}/' /etc/frr/frr.conf")
    if rc:
        return rc, out
    return _sh(node, "service frr restart", timeout=60)


@mcp.tool()
def frr_set_asn(node: str, asn: int) -> dict:
    """Set the local BGP AS number of an FRR router (edits /etc/frr/frr.conf and restarts FRR).

    Waits until all BGP sessions are Established (max ~40 s). Reversible via rollback.
    """
    params = {"node": node, "asn": asn}
    chan = _cong("frr_set_asn", params)
    if chan:
        return chan
    try:
        cu = _asn_trong_file(node)
        snap = _luu_snapshot("frr_set_asn", params, {"frr_asn": {"node": node, "asn": cu}})
        rc, out = _dat_asn(node, asn)
        peers = _cho_bgp(node)
        ok = rc == 0 and _asn_trong_file(node) == int(asn) and bool(peers) and all(
            v == "Established" for v in peers.values())
        kq = {"ok": ok, "snapshot_id": snap, "actions": [f"router bgp {cu} -> {asn} (frr.conf) + service frr restart @ {node}"],
              "before": {"asn": cu}, "after": {"asn": _asn_trong_file(node)}, "bgp_peers": peers,
              **({"output": out[-500:]} if rc else {})}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "frr_set_asn", "params": params, "result": kq})
    return kq


def _route_exact(node: str, prefix: str) -> list[dict]:
    _, out = _sh(node, f"ip -j route show table all exact {shlex.quote(prefix)}")
    try:
        return json.loads(out or "[]")
    except json.JSONDecodeError:
        return []


def _dong_route(r: dict) -> str:
    """Dựng lại lệnh `ip route add ...` từ một route JSON (để rollback)."""
    parts = []
    if r.get("type") and r["type"] != "unicast":
        parts.append(r["type"])
    parts.append(r["dst"])
    if r.get("gateway"):
        parts += ["via", r["gateway"]]
    if r.get("dev"):
        parts += ["dev", r["dev"]]
    if r.get("table") and r["table"] not in ("main",):
        parts += ["table", str(r["table"])]
    return " ".join(parts)


def _co_vtysh_dia_chi(node: str, prefix: str) -> str | None:
    """Nếu địa chỉ do FRR cấu hình (interface X / ip address P) thì trả tên interface."""
    _, cfg = _sh(node, "vtysh -c 'show running-config' 2>/dev/null")
    intf = None
    for line in cfg.splitlines():
        s = line.strip()
        if s.startswith("interface "):
            intf = s.split()[1]
        elif s == f"ip address {prefix}" and intf:
            return intf
    return None


@mcp.tool()
def remove_ip_entry(node: str, kind: str, prefix: str) -> dict:
    """Remove a route or an IP address from a node.

    kind 'route':   delete the route(s) for exactly `prefix` (e.g. a blackhole route 10.0.1.0/24).
    kind 'address': delete address `prefix` (e.g. 10.0.1.0/25) from whatever interface holds it;
                    FRR-configured addresses are removed through vtysh and saved.
    The result reports the removed route's protocol/type so a policy can judge it.
    """
    params = {"node": node, "kind": kind, "prefix": prefix}
    chan = _cong("remove_ip_entry", params)
    if chan:
        return chan
    try:
        if kind == "route":
            truoc = _route_exact(node, prefix)
            snap = _luu_snapshot("remove_ip_entry", params,
                                 {"routes": {"node": node, "lines": [_dong_route(r) for r in truoc]}})
            da_lam = []
            for r in truoc:
                _sh(node, f"ip route del {_dong_route(r)}")
                da_lam.append(f"ip route del {_dong_route(r)} @ {node}")
            time.sleep(1)
            sau = _route_exact(node, prefix)
            kq = {"ok": bool(truoc) and all(_dong_route(r) not in [_dong_route(x) for x in truoc] for r in sau),
                  "snapshot_id": snap, "actions": da_lam, "removed": truoc, "after": sau,
                  **({"error": "không có route khớp prefix"} if not truoc else {})}
        elif kind == "address":
            ip_if = str(ipaddress.ip_interface(prefix))
            _, js = _sh(node, "ip -j addr show")
            dev = None
            for a in json.loads(js or "[]"):
                for x in a.get("addr_info", []):
                    if f"{x.get('local')}/{x.get('prefixlen')}" == ip_if:
                        dev = a.get("ifname")
            if not dev:
                return {"ok": False, "error": f"không thấy địa chỉ {ip_if} trên {node}"}
            frr_intf = _co_vtysh_dia_chi(node, ip_if)
            snap = _luu_snapshot("remove_ip_entry", params,
                                 {"address": {"node": node, "prefix": ip_if, "dev": dev, "frr": bool(frr_intf)}})
            if frr_intf:
                cmd = (f"vtysh -c 'configure terminal' -c 'interface {frr_intf}' "
                       f"-c 'no ip address {ip_if}' -c 'end' -c 'write memory'")
            else:
                cmd = f"ip addr del {ip_if} dev {dev}"
            rc, out = _sh(node, cmd)
            _, js2 = _sh(node, f"ip -j addr show dev {dev}")
            con = any(f"{x.get('local')}/{x.get('prefixlen')}" == ip_if
                      for a in json.loads(js2 or "[]") for x in a.get("addr_info", []))
            kq = {"ok": rc == 0 and not con, "snapshot_id": snap, "actions": [f"{cmd} @ {node}"],
                  "dev": dev, "frr_managed": bool(frr_intf), **({"output": out[-300:]} if rc else {})}
        else:
            return {"ok": False, "error": "kind phải là 'route' hoặc 'address'"}
    except Exception as exc:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _ghi_nhat_ky({"tool": "remove_ip_entry", "params": params, "result": kq})
    return kq


@mcp.tool()
def escalate_to_human(reason: str, evidence: str = "") -> dict:
    """Hand the incident to a human operator instead of acting (no change is made to the network).

    Use when no available tool can fix the fault safely, or a fix is too risky.
    """
    ticket = f"ticket-{int(time.time() * 1000)}"
    entry = {"ticket": ticket, "reason": reason, "evidence": evidence[:2000]}
    with open(_thu_muc() / "escalations.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}, ensure_ascii=False) + "\n")
    kq = {"ok": True, "ticket": ticket, "message": "Đã chuyển cho người vận hành."}
    _ghi_nhat_ky({"tool": "escalate_to_human", "params": {"reason": reason}, "result": kq})
    return kq


# ---------------------------------------------- rollback (nội bộ, không phải tool)
def rollback(snapshot_id: str) -> dict:
    """Trả mạng về đúng trạng thái trong snapshot (do lớp kiểm soát gọi)."""
    snap = _doc_snapshot(snapshot_id)
    st = snap["state"]
    da_lam, ok = [], True
    rt = _rt()
    for ep, trang_thai in st.get("links", {}).items():
        n, i = ep.split(":")
        if trang_thai in ("up", "down"):
            rt.set_interface_state(n, i, trang_thai)
            da_lam.append(f"ip link set {i} {trang_thai} @ {n}")
    for n, gw in st.get("default_gateway", {}).items():
        if gw:
            _sh(n, f"ip route replace default via {shlex.quote(gw)}")
            da_lam.append(f"ip route replace default via {gw} @ {n}")
        else:
            _sh(n, "ip route del default 2>/dev/null || true")
            da_lam.append(f"ip route del default @ {n}")
    if "frr_network" in st:
        f = st["frr_network"]
        _frr_network(f["node"], f["present_before"], f["prefix"])
        da_lam.append(f"{'' if f['present_before'] else 'no '}network {f['prefix']} @ {f['node']}")
    if "nft" in st:
        nf = st["nft"]
        for r in nf.get("removed", []):
            _sh(nf["node"], f"{_NFT} add rule {r['family']} {r['table']} {r['chain']} {r['rule']}")
            da_lam.append(f"nft add rule {r['family']} {r['table']} {r['chain']} {r['rule']} @ {nf['node']}")
        a = nf.get("added")
        if a:
            for r in _nft_rules(nf["node"]):
                if r["table"] == a["table"] and r["chain"] == a["chain"] and r["rule"] == a["rule"]:
                    _sh(nf["node"], f"{_NFT} delete rule inet datn {r['chain']} handle {r['handle']}")
                    da_lam.append(f"nft delete rule inet datn {r['chain']} handle {r['handle']} @ {nf['node']}")
    if "frr_asn" in st and st["frr_asn"].get("asn"):
        f = st["frr_asn"]
        _dat_asn(f["node"], f["asn"])
        _cho_bgp(f["node"])
        da_lam.append(f"router bgp -> {f['asn']} + service frr restart @ {f['node']}")
    if "routes" in st:
        r = st["routes"]
        for line in r["lines"]:
            _sh(r["node"], f"ip route add {line}")
            da_lam.append(f"ip route add {line} @ {r['node']}")
    if "address" in st:
        a = st["address"]
        if a["frr"]:
            intf = a["dev"]
            _sh(a["node"], f"vtysh -c 'configure terminal' -c 'interface {intf}' "
                           f"-c 'ip address {a['prefix']}' -c 'end' -c 'write memory'")
        else:
            _sh(a["node"], f"ip addr add {a['prefix']} dev {a['dev']}")
        da_lam.append(f"ip address {a['prefix']} dev {a['dev']} @ {a['node']}")
    if "service" in st:
        ok = False
        da_lam.append("restart_service không đảo ngược được – không làm gì")
    kq = {"ok": ok, "snapshot_id": snapshot_id, "actions": da_lam}
    _ghi_nhat_ky({"tool": "rollback", "params": {"snapshot_id": snapshot_id}, "result": kq})
    return kq


if __name__ == "__main__":
    mcp.run(transport="stdio")
