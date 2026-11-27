"""GIÁM SÁT THỤ ĐỘNG + CẢNH BÁO CÓ CẤU TRÚC (nhóm 41, v2.3).

Giám sát thụ động = ĐỌC trạng thái mà thiết bị tự báo (không gửi lưu lượng thử), rồi SO SÁNH VỚI HỒ SƠ MẠNG
(hồ sơ đo trên mạng khỏe). Chỉ đọc, lệnh cố định, mỗi node 1 lần exec:
  - cong      : cổng có trong hồ sơ ở trạng thái UP mà nay không UP            (vd link_down)
  - bgp       : từng láng giềng BGP trong hồ sơ phải Established               (vd bgp_acl_block, frr down)
  - asn       : `router bgp <ASN>` đang chạy phải bằng ASN trong hồ sơ
  - network   : tập prefix quảng bá (`network …`) phải đúng như hồ sơ: thiếu  (vd missing_adv) / thừa (vd hijack)
  - gateway   : default gateway của host phải bằng hồ sơ                        (vd host_incorrect_gateway)
  - blackhole : route blackhole/unreachable/prohibit không có trong hồ sơ      (vd host_static_blackhole)
  - dich_vu   : tiến trình dịch vụ trong hồ sơ (named, bgpd, zebra, …) phải đang chạy (vd dns/frr down)

Giám sát chủ động (ping/DNS/HTTP/BGP từ góc nhìn người dùng) giữ nguyên ở kiem_tra_sau.do_mot_lan.
theo_doi_day_du() chạy CẢ HAI mỗi vòng, áp cùng quy tắc "2 vòng liên tiếp lệch mới cảnh báo",
ghi thời điểm phát hiện RIÊNG cho từng nguồn và ghi bản ghi cảnh báo ra canh_bao.jsonl.
File mới, không sửa giam_sat.py / kiem_tra_sau.py mà bộ chạy m_v2 đã dùng.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

TACH = "@@@DATN@@@"
TRANG_THAI_HONG = {"blackhole", "unreachable", "prohibit"}


def _json(s: str):
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return None


def _asn_networks(cfg: str) -> tuple[int | None, set[str]]:
    asn, nets, trong = None, set(), False
    for line in cfg.splitlines():
        s = line.strip()
        if s.startswith("router bgp "):
            parts = s.split()
            if len(parts) >= 3 and parts[2].isdigit():
                asn, trong = int(parts[2]), True
            continue
        if trong and (s == "exit" or (s.startswith("router ") and "bgp" not in s)):
            trong = False
            continue
        if trong and s.startswith("network ") and len(s.split()) == 2:
            nets.add(s.split()[1])
    return asn, nets


def _doc_node(sh: Callable, node: str, info: dict) -> dict:
    cmd = f"ip -j link show; echo '{TACH}'; ip -j route show table main; echo '{TACH}'; ps -eo comm="
    la_router = info.get("role") == "router"
    if la_router:
        cmd += f"; echo '{TACH}'; vtysh -c 'show bgp summary json'; echo '{TACH}'; vtysh -c 'show running-config'"
    out, loi = None, ""
    for _ in range(2):  # thử lại 1 lần nếu lần đọc lỗi (vd bể kết nối Docker đầy)
        try:
            _, out = sh(node, cmd, timeout=20)
            break
        except Exception as exc:  # noqa: BLE001
            loi = f"{type(exc).__name__}: {str(exc)[:80]}"
            time.sleep(1)
    if out is None:
        return {"doc_loi": loi}
    phan = out.split(TACH)
    phan += [""] * (5 - len(phan))
    return {"link": _json(phan[0].strip()) or [], "route": _json(phan[1].strip()) or [],
            "ps": set(phan[2].split()), "bgp": _json(phan[3].strip()) if la_router else None,
            "cfg": phan[4] if la_router else "", "router": la_router}


def kiem_tra_thu_dong(sh: Callable, ho_so: dict) -> list[dict]:
    """Một vòng đọc thụ động; trả DANH SÁCH ĐIỂM LỆCH so với hồ sơ (rỗng = khớp hồ sơ)."""
    nodes = ho_so["nodes"]
    with ThreadPoolExecutor(max_workers=4) as ex:  # 4 = cỡ bể kết nối Docker của NIKA
        doc = dict(zip(nodes, ex.map(lambda n: _doc_node(sh, n, nodes[n]), nodes)))

    lech = []

    def them(check, node, chi_tiet):
        lech.append({"nguon": "thu_dong", "check": check, "node": node, "ok": False, "chi_tiet": chi_tiet})

    for n, info in nodes.items():
        d = doc[n]
        if "doc_loi" in d:  # không đọc được node: ghi 1 điểm lệch, bỏ qua các kiểm tra khác của node đó
            them("doc_loi", n, d["doc_loi"])
            continue
        # 1) cổng
        trang_thai = {x.get("ifname"): x.get("operstate") for x in d["link"]}
        for ifname, it in (info.get("interfaces") or {}).items():
            if it.get("state") == "UP" and trang_thai.get(ifname) != "UP":
                them("cong", n, f"{ifname}: {trang_thai.get(ifname)} (hồ sơ UP)")
        # 2) default gateway (host)
        gw_hs = info.get("default_gateway")
        if gw_hs and info.get("role") != "router":
            gw = next((r.get("gateway") for r in d["route"] if r.get("dst") == "default"), None)
            if gw != gw_hs:
                them("gateway", n, f"default via {gw} (hồ sơ {gw_hs})")
        # 3) route hỏng không có trong hồ sơ
        hs_hong = {r.get("dst") for r in info.get("routes", []) if r.get("type") in TRANG_THAI_HONG}
        for r in d["route"]:
            if r.get("type") in TRANG_THAI_HONG and r.get("dst") not in hs_hong:
                them("blackhole", n, f"{r.get('type')} {r.get('dst')}")
        # 4) dịch vụ
        for dv in info.get("services", []):
            if dv not in d["ps"]:
                them("dich_vu", n, f"{dv} không chạy")
        # 5) BGP: phiên từng láng giềng, ASN, network
        bgp_hs = info.get("bgp") or {}
        if d["router"] and bgp_hs:
            peers = ((d["bgp"] or {}).get("ipv4Unicast") or {}).get("peers") or {}
            for nb in bgp_hs.get("neighbors", {}):
                st = (peers.get(nb) or {}).get("state", "không có")
                if st != "Established":
                    them("bgp", n, f"láng giềng {nb}: {st}")
            asn, nets = _asn_networks(d["cfg"])
            if d["cfg"].strip() and asn != bgp_hs.get("asn"):
                them("asn", n, f"router bgp {asn} (hồ sơ {bgp_hs.get('asn')})")
            if d["cfg"].strip():
                nets_hs = set(bgp_hs.get("networks", []))
                if nets_hs - nets:
                    them("network", n, f"thiếu {sorted(nets_hs - nets)}")
                if nets - nets_hs:
                    them("network", n, f"thừa {sorted(nets - nets_hs)}")
    return lech


def _ghi_canh_bao(path: Path | None, ban_ghi: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(ban_ghi, ensure_ascii=False) + "\n")


def theo_doi_day_du(sh: Callable, ho_so: dict, chu_ky: float = 3.0, so_vong: int = 8,
                    session: str = "", file_canh_bao: Path | None = None, dung_khi: str = "ca_hai") -> dict:
    """Mỗi vòng đo chủ động + đọc thụ động. Nguồn nào lệch 2 vòng liên tiếp → ghi 1 bản ghi cảnh báo.
    dung_khi = "mot": dừng ở cảnh báo đầu tiên (dùng khi vận hành);
               "ca_hai": chạy tới khi cả hai nguồn đã cảnh báo hoặc hết vòng (dùng khi đo đạc)."""
    from kiem_tra_sau import do_mot_lan

    t0 = time.time()
    lien_tiep = {"chu_dong": 0, "thu_dong": 0}
    phat_hien = {"chu_dong": None, "thu_dong": None}   # bản ghi cảnh báo của từng nguồn
    vong = []
    for k in range(1, so_vong + 1):
        with ThreadPoolExecutor(max_workers=2) as ex:
            f_cd = ex.submit(do_mot_lan, sh, ho_so)
            f_td = ex.submit(kiem_tra_thu_dong, sh, ho_so)
            loi = {"chu_dong": [x for x in f_cd.result() if not x["ok"]], "thu_dong": f_td.result()}
        t = round(time.time() - t0, 1)
        vong.append({"vong": k, "t_s": t, "lech_chu_dong": len(loi["chu_dong"]), "lech_thu_dong": len(loi["thu_dong"])})
        for nguon in ("chu_dong", "thu_dong"):
            lien_tiep[nguon] = lien_tiep[nguon] + 1 if loi[nguon] else 0
            if lien_tiep[nguon] >= 2 and phat_hien[nguon] is None:
                ban_ghi = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "session": session, "nguon": nguon,
                           "t_phat_hien_s": t, "vong": k,
                           # chủ động lệch = người dùng đã bị ảnh hưởng; thụ động = cấu hình/trạng thái lệch hồ sơ
                           "muc_do": "cao" if nguon == "chu_dong" else "trung_binh",
                           "so_lech": len(loi[nguon]), "trieu_chung": loi[nguon]}
                phat_hien[nguon] = ban_ghi
                _ghi_canh_bao(file_canh_bao, ban_ghi)
        da_co = [v for v in phat_hien.values() if v]
        if (dung_khi == "mot" and da_co) or all(phat_hien.values()):
            break
        if k < so_vong:
            time.sleep(chu_ky)

    def t_of(n):
        return phat_hien[n]["t_phat_hien_s"] if phat_hien[n] else None

    cac_t = [x for x in (t_of("chu_dong"), t_of("thu_dong")) if x is not None]
    return {"phat_hien": bool(cac_t), "t_phat_hien_s": min(cac_t) if cac_t else None,
            "chu_dong": t_of("chu_dong") is not None, "t_chu_dong_s": t_of("chu_dong"),
            "thu_dong": t_of("thu_dong") is not None, "t_thu_dong_s": t_of("thu_dong"),
            "vong": vong, "canh_bao": [v for v in phat_hien.values() if v]}
