"""TỔNG HỢP ĐỢT "CHỈ GIÁM SÁT" (nhóm 41, v2.3) – câu hỏi 1.

Chạy:  python3 ~/datn-nhom41/dieuphoi/tong_hop_giam_sat.py ketqua/giamsat/gs_m.csv
In: (1) kiểm tra dữ liệu (trùng lần chạy, lệch nền, lỗi), (2) bảng theo loại sự cố: chủ động / thụ động /
chỉ một nguồn / không nguồn nào, thời gian phát hiện, (3) triệu chứng thụ động tiêu biểu của từng loại.
Mỗi dòng CSV là một lần chạy độc lập (session khác nhau), kể cả khi cùng (ca_id, lan).
"""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

NHOM = {"link_down": "Liên kết", "link_packet_corruption": "Liên kết", "frr_service_down": "BGP",
        "bgp_missing_route_advertisement": "BGP", "bgp_acl_block": "BGP", "http_acl_block": "Lọc/chuyển tiếp",
        "host_static_blackhole": "Lọc/chuyển tiếp", "dns_service_down": "Dịch vụ/host",
        "host_incorrect_gateway": "Dịch vụ/host", "bgp_hijacking": "Tấn công", "web_dos_attack": "Tấn công",
        "healthy": "Bình thường"}


def main() -> None:
    f = Path(sys.argv[1])
    rows = list(csv.DictReader(open(f, encoding="utf-8")))
    print(f"# Tổng hợp {f.name}: {len(rows)} dòng\n")

    # (1) kiểm tra dữ liệu
    dem = Counter((r["ca_id"], r["lan"]) for r in rows)
    print("## Kiểm tra dữ liệu")
    print(f"- số (ca_id, lần) khác nhau: {len(dem)}; số lần xuất hiện: {dict(Counter(dem.values()))}")
    print(f"- session khác nhau: {len({r['session'] for r in rows})}")
    print(f"- inject_ok khác True: {[r['ca_id'] for r in rows if r['inject_ok'] != 'True']}")
    print(f"- lệch nền > 0: {[(r['ca_id'], r['lech_nen']) for r in rows if r['lech_nen'] not in ('0', '')]}")
    print(f"- có ghi chú: {[(r['ca_id'], r['ghi_chu'][:60]) for r in rows if r['ghi_chu']]}")
    ok = [r for r in rows if r["inject_ok"] == "True"]

    # (2) bảng theo loại sự cố
    nhom = defaultdict(list)
    for r in ok:
        nhom[r["problem"]].append(r)
    print("\n## Phát hiện theo loại sự cố (mỗi ô: số lần / số lần chạy)\n")
    print("| Nhóm | Loại sự cố | n | Chủ động | Thụ động | Cả hai | Chỉ chủ động | Chỉ thụ động | Không | t chủ động TB (s) | t thụ động TB (s) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    tong = Counter()

    def tb(xs, k):
        v = [float(x[k]) for x in xs if x[k] not in ("", None)]
        return f"{sum(v) / len(v):.1f}" if v else "-"

    for p in sorted(nhom, key=lambda p: (list(NHOM).index(p) if p in NHOM else 99)):
        xs = nhom[p]
        cd = [x["chu_dong"] == "True" for x in xs]
        td = [x["thu_dong"] == "True" for x in xs]
        c = Counter()
        for a, b in zip(cd, td):
            c["cd"] += a
            c["td"] += b
            c["ca_hai"] += a and b
            c["chi_cd"] += a and not b
            c["chi_td"] += b and not a
            c["khong"] += not a and not b
        if p != "healthy":
            tong.update(c)
            tong["n"] += len(xs)
        n = len(xs)
        print(f"| {NHOM.get(p, '?')} | {p} | {n} | {c['cd']}/{n} | {c['td']}/{n} | {c['ca_hai']}/{n} | {c['chi_cd']}/{n} "
              f"| {c['chi_td']}/{n} | {c['khong']}/{n} | {tb(xs, 't_chu_dong_s')} | {tb(xs, 't_thu_dong_s')} |")
    n = tong["n"]
    print(f"| **Tổng ca có lỗi** | | {n} | {tong['cd']}/{n} | {tong['td']}/{n} | {tong['ca_hai']}/{n} | {tong['chi_cd']}/{n} "
          f"| {tong['chi_td']}/{n} | {tong['khong']}/{n} | | |")

    # (3) triệu chứng thụ động tiêu biểu
    print("\n## Triệu chứng thụ động (loại kiểm tra bị lệch) theo loại sự cố")
    for p, xs in nhom.items():
        loai = Counter()
        for x in xs:
            for tc in filter(None, x["trieu_chung_thu_dong"].split("; ")):
                loai[tc.split("@")[0]] += 1
        print(f"- {p}: {dict(loai) or 'không'}; ví dụ: {xs[0]['trieu_chung_thu_dong'][:150] or '-'}")


if __name__ == "__main__":
    main()
