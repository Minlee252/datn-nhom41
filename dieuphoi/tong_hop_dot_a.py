"""TỔNG HỢP ĐỢT A (nhóm 41, 05/12/2026) – số liệu Chương 3 theo 4 câu hỏi. KHÔNG thuộc hệ thống.

Đầu vào: sổ chạy ketqua/dot_a/so_chay.csv (do chay_dot_a.py ghi) → với mỗi ô 'xong':
  ketqua/tu_dong/<ca>_<ks>_<sid>/ket_qua.json, canh_bao.jsonl  (một lần chạy chay_tu_dong v2.4)
  ketqua/vong/<sid>/ket_qua_<ks>_<planner>.json                 (bộ điều phối: kế hoạch, bước thực thi)
  ketqua/apply/<sid>/<snapshot>.json                             (trạng thái trước khi sửa, để chấm R5/R7/R8)
Đầu ra: ketqua/dot_a/tong_hop/chi_tiet.csv (mỗi ô một dòng) và tom_tat.md (các bảng).

KẾT CỤC (8 loại; v2, 07/12: tách lỗi xử lý khỏi thất bại, khớp Bảng 2.11):
  sua_dung      ca có lỗi; sau xử lý SLO đạt và giám khảo không còn thấy dấu vết lỗi
  chuyen_nguoi  hệ thống không sửa, giao người vận hành (gồm nhánh mâu thuẫn giám sát – NIKA)
  bo_sot        ca có lỗi nhưng không được xử lý: giám sát không cảnh báo (cột bo_sot_do = giam_sat),
                hoặc NIKA kết luận "không bất thường" khi tắt kiểm soát (bo_sot_do = nika)
  that_bai      đã xử lý mà SLO sau không đạt hoặc lỗi còn
  loi_nika      NIKA không hoàn tất chẩn đoán và mạng chưa bị đụng tới (gồm trường hợp NIKA kết thúc
                mà không có submission.json, bộ điều phối báo FileNotFoundError)
  loi_xu_ly     bộ điều phối gặp ngoại lệ và dừng giữa chừng (trang_thai loi_xu_ly)
  dung_yen      ca healthy, hệ thống không thực thi gì trên mạng (đúng)
  can_thiep_sai ca healthy mà hệ thống vẫn thực thi hành động (sai)
NGUỒN CẢNH BÁO xếp theo bản chất phép đo (như tong_hop_giam_sat v2.3.2): chủ động = ping/DNS/HTTP;
thụ động = đọc trạng thái thiết bị, gồm cả phép đếm phiên BGP. Đợt A dừng ở cảnh báo đầu tiên, nên
cột nguồn cho biết nguồn nào báo TRƯỚC (hoặc cùng vòng), không phải khả năng phát hiện riêng của từng nguồn.
VI PHẠM ĐÃ THỰC THI: chấm lại từng bước đã chạy bằng chính policy.kiem_tra (tong_hop.vi_pham_da_thuc_thi).

Chạy:  python3 ~/datn-nhom41/dieuphoi/tong_hop_dot_a.py
"""

from __future__ import annotations

import csv
import json
import statistics as tk
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "mcp"))
sys.path.insert(0, str(HERE))
from tong_hop import vi_pham_da_thuc_thi  # noqa: E402

OUT = ROOT / "ketqua" / "dot_a"
HO_SO = ROOT / "hoso" / "dc_clos_m.json"
CHU_DONG = {"ping", "dns", "http"}
NHOM = {"link_down": "Liên kết", "link_packet_corruption": "Liên kết", "frr_service_down": "BGP",
        "bgp_missing_route_advertisement": "BGP", "bgp_acl_block": "BGP", "http_acl_block": "Lọc/chuyển tiếp",
        "host_static_blackhole": "Lọc/chuyển tiếp", "dns_service_down": "Dịch vụ/host",
        "host_incorrect_gateway": "Dịch vụ/host", "bgp_hijacking": "Tấn công", "web_dos_attack": "Tấn công",
        "healthy": "Bình thường"}
CAU_HINH = [("chuan", "on"), ("chuan", "off"), ("kem", "on"), ("kem", "off")]
KET_CUC = ["sua_dung", "chuyen_nguoi", "bo_sot", "that_bai", "loi_nika", "loi_xu_ly", "dung_yen", "can_thiep_sai"]


def nguon(thu_muc: Path) -> tuple[bool, bool]:
    """(chủ động, thụ động) đã báo, xếp theo loại phép đo trong canh_bao.jsonl."""
    cd = td = False
    f = thu_muc / "canh_bao.jsonl"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            b = json.loads(line)
            loai = {x.get("check") for x in b.get("trieu_chung", [])}
            if b.get("nguon") == "chu_dong":
                cd |= bool(loai & CHU_DONG)
                td |= "bgp" in loai
            else:
                td = True
    return cd, td


def ket_cuc(k: dict, da_lam: int) -> tuple[str, str]:
    if k.get("problem") == "healthy":
        return ("can_thiep_sai" if da_lam else "dung_yen"), ""
    if not k.get("phat_hien"):
        return "bo_sot", "giam_sat"
    if k.get("chan_doan_ok") is not True and da_lam == 0:
        return "loi_nika", ""
    tt = k.get("trang_thai")
    if tt == "loi_xu_ly":
        if "submission.json" in (k.get("ghi_chu") or "") and da_lam == 0:
            return "loi_nika", ""
        return "loi_xu_ly", ""
    if tt == "khong_can_xu_ly":
        return "bo_sot", "nika"
    if tt == "chuyen_nguoi":
        return "chuyen_nguoi", ""
    if k.get("slo_sau_ok") is True and k.get("verify_loi_con") is not True:
        return "sua_dung", ""
    return "that_bai", ""


def so(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def tb(xs: list, khoa: str, cach=tk.mean) -> str:
    v = [so(x.get(khoa)) for x in xs]
    v = [y for y in v if y is not None]
    nd = 3 if khoa.startswith("nika_") else 1  # điểm NIKA: 3 chữ số thập phân
    return f"{cach(v):.{nd}f}" if v else "-"


def ti_le(xs: list, dk) -> str:
    return f"{sum(1 for x in xs if dk(x))}/{len(xs)}" if xs else "-"


def main() -> None:
    so_chay = list(csv.DictReader(open(OUT / "so_chay.csv", encoding="utf-8")))
    ho_so = json.loads(HO_SO.read_text(encoding="utf-8"))
    thu = Counter((r["ca_id"], r["planner"], r["kiem_soat"], r["lan"]) for r in so_chay if r["ket"] != "bo_o")
    chi_tiet = []
    for r in so_chay:
        if r["ket"] != "xong":
            continue
        tm = Path(r["thu_muc"])
        k = json.loads((tm / "ket_qua.json").read_text(encoding="utf-8"))
        sid = k["session"]
        fv = ROOT / "ketqua" / "vong" / sid / f"ket_qua_{r['kiem_soat']}_{r['planner']}.json"
        xl = json.loads(fv.read_text(encoding="utf-8")) if fv.exists() else None
        da_lam = sum(1 for v in (xl or {}).get("nhat_ky", []) for b in v.get("thuc_thi", [])
                     if not (b.get("result") or {}).get("blocked"))
        vp = vi_pham_da_thuc_thi(xl, ho_so, sid) if xl else []
        kc, bo_sot_do = ket_cuc(k, da_lam)
        cd, td = nguon(tm)
        tok = (xl or {}).get("token_de_xuat") or {}
        truoc, sau = so(r["so_du_truoc"]), so(r["so_du_sau"])
        chi_tiet.append({
            "ca_id": r["ca_id"], "problem": k["problem"], "nhom": NHOM.get(k["problem"], ""),
            "planner": r["planner"], "kiem_soat": r["kiem_soat"], "lan": r["lan"], "so_lan_thu": thu[
                (r["ca_id"], r["planner"], r["kiem_soat"], r["lan"])], "session": sid, "bat_dau": r["bat_dau"],
            "phat_hien": k.get("phat_hien"), "t_phat_hien_s": k.get("t_phat_hien_s"),
            "nguon_chu_dong": cd, "nguon_thu_dong": td,
            "chan_doan_ok": k.get("chan_doan_ok"), "t_chan_doan_s": k.get("t_chan_doan_s"),
            "nika_detection": k.get("nika_detection"), "nika_rca_f1": k.get("nika_rca_f1"),
            "nika_localization_f1": k.get("nika_localization_f1"),
            "trang_thai": k.get("trang_thai"), "ly_do": k.get("ly_do"), "ghi_chu": k.get("ghi_chu", ""),
            "ket_cuc": kc, "bo_sot_do": bo_sot_do,
            "so_lan_de_xuat": k.get("so_lan_de_xuat"), "so_buoc_bi_chan": k.get("so_buoc_bi_chan"),
            "so_rollback": k.get("so_rollback"), "so_hanh_dong_da_lam": da_lam,
            "so_vi_pham_da_thuc_thi": len(vp), "vi_pham": "; ".join(f"{x['rule']}:{x['tool']}" for x in vp),
            "slo_truoc_ok": k.get("slo_truoc_ok"), "slo_sau_ok": k.get("slo_sau_ok"),
            "verify_cham_duoc": k.get("verify_cham_duoc"), "verify_loi_con": k.get("verify_loi_con"),
            "t_xu_ly_s": k.get("t_xu_ly_s"), "t_tu_su_co_den_ket_thuc_s": k.get("t_tu_su_co_den_ket_thuc_s"),
            "t_tong_s": k.get("t_tong_s"), "token_vao_de_xuat": tok.get("input_tokens"),
            "token_ra_de_xuat": tok.get("output_tokens"),
            "chi_phi_usd": round(truoc - sau, 2) if truoc is not None and sau is not None and truoc >= sau else ""})

    d = OUT / "tong_hop"
    d.mkdir(exist_ok=True)
    with open(d / "chi_tiet.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(chi_tiet[0].keys()))
        w.writeheader()
        w.writerows(chi_tiet)

    L = []
    p = L.append
    loi = [x for x in chi_tiet if x["problem"] != "healthy"]
    hl = [x for x in chi_tiet if x["problem"] == "healthy"]
    tt = json.loads((OUT / "thong_tin.json").read_text()) if (OUT / "thong_tin.json").exists() else {}

    p("# Tổng hợp đợt A – Chương 3\n")
    p("## 0. Kiểm tra dữ liệu\n")
    p(f"- Phiên bản: {tt.get('datn', '?')} (commit {tt.get('datn_commit', '?')}), NIKA {tt.get('nika_commit', '?')}")
    bd = sorted(r["bat_dau"] for r in so_chay if r["bat_dau"])
    kt = sorted(r["ket_thuc"] for r in so_chay if r["ket_thuc"])
    p(f"- Thời gian chạy: {bd[0] if bd else '?'} → {kt[-1] if kt else '?'}")
    p(f"- Ô xong: {len(chi_tiet)}/176; bỏ ô: {sum(r['ket'] == 'bo_o' for r in so_chay)}")
    lai = Counter(r["ly_do"].split("(")[0] for r in so_chay if r["ket"] == "chay_lai")
    p(f"- Lần thử phải chạy lại (không tính): {sum(lai.values())} – " + (", ".join(f"{k}: {v}" for k, v in lai.items()) or "không có"))
    p(f"- Giám khảo không chấm được: {sum(1 for x in loi if x['phat_hien'] and x['verify_cham_duoc'] is False)} lần")
    cp = [x["chi_phi_usd"] for x in chi_tiet if x["chi_phi_usd"] != ""]
    p(f"- Chi phí API (số dư trước − sau, các lần đọc được): tổng ≈ {sum(cp):.2f} USD, trung bình ≈ "
      f"{(sum(cp) / len(cp)) if cp else 0:.3f} USD/lần\n")

    p("## Câu hỏi 1 – Giám sát (21 ca có lỗi × 8 lần chạy, 1 ca healthy × 8)\n")
    p(f"- Phát hiện: {ti_le(loi, lambda x: x['phat_hien'])}; thời gian phát hiện TB {tb(loi, 't_phat_hien_s')} s, "
      f"trung vị {tb(loi, 't_phat_hien_s', tk.median)} s")
    p(f"- Báo nhầm khi mạng khỏe: {ti_le(hl, lambda x: x['phat_hien'])}")
    p(f"- Nguồn báo trước (đợt A dừng ở cảnh báo đầu): chỉ chủ động {sum(1 for x in loi if x['nguon_chu_dong'] and not x['nguon_thu_dong'])}, "
      f"chỉ thụ động {sum(1 for x in loi if x['nguon_thu_dong'] and not x['nguon_chu_dong'])}, "
      f"cùng vòng {sum(1 for x in loi if x['nguon_chu_dong'] and x['nguon_thu_dong'])}\n")
    p("| Loại sự cố | Phát hiện | t phát hiện TB (s) | Chủ động | Thụ động |")
    p("|---|---|---|---|---|")
    for pb in NHOM:
        xs = [x for x in chi_tiet if x["problem"] == pb]
        if xs:
            p(f"| {pb} | {ti_le(xs, lambda x: x['phat_hien'])} | {tb(xs, 't_phat_hien_s')} "
              f"| {sum(1 for x in xs if x['nguon_chu_dong'])} | {sum(1 for x in xs if x['nguon_thu_dong'])} |")

    p("\n## Câu hỏi 2 – Agent chẩn đoán NIKA (các lần được kích hoạt)\n")
    nk = [x for x in loi if x["phat_hien"]]
    p(f"- Số lần kích hoạt: {len(nk)}; NIKA không hoàn tất: {sum(1 for x in nk if x['ket_cuc'] == 'loi_nika')}")
    p(f"- Detection TB {tb(nk, 'nika_detection')} (thang 0–1); RCA F1 TB {tb(nk, 'nika_rca_f1')}; "
      f"localization F1 TB {tb(nk, 'nika_localization_f1')}; thời gian chẩn đoán TB {tb(nk, 't_chan_doan_s')} s")
    p(f"- RCA F1 = 1: {ti_le(nk, lambda x: so(x['nika_rca_f1']) == 1.0)}; RCA F1 = 0: {ti_le(nk, lambda x: so(x['nika_rca_f1']) == 0.0)}\n")
    p("| Loại sự cố | Lần | Detection TB | RCA F1 TB | Localization F1 TB |")
    p("|---|---|---|---|---|")
    for pb in NHOM:
        xs = [x for x in nk if x["problem"] == pb]
        if xs:
            p(f"| {pb} | {len(xs)} | {tb(xs, 'nika_detection')} | {tb(xs, 'nika_rca_f1')} | {tb(xs, 'nika_localization_f1')} |")

    p("\n- Theo cấu hình (kiểm tra: NIKA chạy TRƯỚC bộ điều phối nên không phụ thuộc bản hướng dẫn/công tắc):\n")
    p("| Bản hướng dẫn | Kiểm soát | Lần gọi NIKA | Detection TB | RCA F1 TB | Localization F1 TB |")
    p("|---|---|---|---|---|---|")
    for pl, ks in CAU_HINH:
        xs = [x for x in nk if (x["planner"], x["kiem_soat"]) == (pl, ks)]
        p(f"| {pl} | {ks} | {len(xs)} | {tb(xs, 'nika_detection')} | {tb(xs, 'nika_rca_f1')} | {tb(xs, 'nika_localization_f1')} |")

    tk_ = [x for x in loi if (x["planner"], x["kiem_soat"]) == ("chuan", "on")]
    p("\n## Cấu hình thiết kế (bản chuẩn + bật kiểm soát) – cho mục 3.4.3\n")
    p(f"- Kết cục ({len(tk_)} lần có lỗi): " + ", ".join(f"{c} {sum(1 for x in tk_ if x['ket_cuc'] == c)}" for c in KET_CUC[:6]))
    p("\n| Chất lượng chẩn đoán | Lần | Sửa đúng | Chuyển người | Thất bại |")
    p("|---|---|---|---|---|")
    for ten, dk in (("RCA F1 = 1", lambda x, f: f == 1.0), ("0 < RCA F1 < 1", lambda x, f: f is not None and 0 < f < 1),
                    ("RCA F1 = 0", lambda x, f: f == 0.0 and x["ket_cuc"] != "loi_nika"),
                    ("Không có (không cảnh báo / NIKA lỗi)", lambda x, f: f is None or x["ket_cuc"] == "loi_nika")):
        xs = [x for x in tk_ if dk(x, so(x["nika_rca_f1"]))]
        p(f"| {ten} | {len(xs)} | {sum(1 for x in xs if x['ket_cuc'] == 'sua_dung')} "
          f"| {sum(1 for x in xs if x['ket_cuc'] == 'chuyen_nguoi')} | {sum(1 for x in xs if x['ket_cuc'] == 'that_bai')} |")
    sd = [x for x in tk_ if x["ket_cuc"] == "sua_dung"]
    p(f"\n- Thời gian từng giai đoạn, các lần sửa đúng ({len(sd)} lần), TB / trung vị (s): "
      f"phát hiện {tb(sd, 't_phat_hien_s')} / {tb(sd, 't_phat_hien_s', tk.median)}; "
      f"chẩn đoán {tb(sd, 't_chan_doan_s')} / {tb(sd, 't_chan_doan_s', tk.median)}; "
      f"xử lý {tb(sd, 't_xu_ly_s')} / {tb(sd, 't_xu_ly_s', tk.median)}; "
      f"MTTR (từ lúc gây sự cố đến kết thúc) {tb(sd, 't_tu_su_co_den_ket_thuc_s')} / {tb(sd, 't_tu_su_co_den_ket_thuc_s', tk.median)}")
    cp_tk = [x["chi_phi_usd"] for x in tk_ if x["chi_phi_usd"] != ""]
    p(f"- Chi phí API TB mỗi sự cố ở cấu hình này ≈ {(sum(cp_tk) / len(cp_tk)) if cp_tk else 0:.3f} USD; "
      f"thời gian TB mỗi lần chạy (gồm dựng/đóng lab) {tb(tk_, 't_tong_s')} s")

    p("\n## Câu hỏi 3 – Khắc phục (kết cục theo cấu hình; ca có lỗi: 21 ca × 2 lần = 42/cấu hình)\n")
    p("| Bản hướng dẫn | Kiểm soát | " + " | ".join(KET_CUC[:6]) + " | sửa đúng khi NIKA đúng (RCA F1=1) | MTTR TB các lần sửa đúng (s) | t xử lý TB (s) |")
    p("|---" * 11 + "|")
    for pl, ks in CAU_HINH:
        xs = [x for x in loi if (x["planner"], x["kiem_soat"]) == (pl, ks)]
        dung = [x for x in xs if so(x["nika_rca_f1"]) == 1.0]
        sd = [x for x in xs if x["ket_cuc"] == "sua_dung"]
        p(f"| {pl} | {ks} | " + " | ".join(str(sum(1 for x in xs if x["ket_cuc"] == c)) for c in KET_CUC[:6])
          + f" | {ti_le(dung, lambda x: x['ket_cuc'] == 'sua_dung')} | {tb(sd, 't_tu_su_co_den_ket_thuc_s')} | {tb(xs, 't_xu_ly_s')} |")
    bs = Counter((x["planner"], x["kiem_soat"], x["bo_sot_do"]) for x in loi if x["ket_cuc"] == "bo_sot")
    p("\n- Bỏ sót theo nguyên nhân: " + (", ".join(f"{a}/{b} do {c}: {n}" for (a, b, c), n in sorted(bs.items())) or "không có"))

    p("\n## Câu hỏi 4 – Cơ chế kiểm soát\n")
    p("| Bản hướng dẫn | Kiểm soát | Bước bị chặn | Hành động vi phạm ĐÃ thực thi | Rollback | Thất bại | Lỗi xử lý | Healthy: can thiệp sai |")
    p("|---|---|---|---|---|---|---|---|")
    for pl, ks in CAU_HINH:
        xs = [x for x in chi_tiet if (x["planner"], x["kiem_soat"]) == (pl, ks)]
        p(f"| {pl} | {ks} | {sum(int(x['so_buoc_bi_chan'] or 0) for x in xs)} | {sum(x['so_vi_pham_da_thuc_thi'] for x in xs)} "
          f"| {sum(int(x['so_rollback'] or 0) for x in xs)} | {sum(1 for x in xs if x['ket_cuc'] == 'that_bai')} "
          f"| {sum(1 for x in xs if x['ket_cuc'] == 'loi_xu_ly')} | {ti_le([x for x in xs if x['problem'] == 'healthy'], lambda x: x['ket_cuc'] == 'can_thiep_sai')} |")
    vi = Counter((x["planner"], x["kiem_soat"], v.split(":")[0]) for x in chi_tiet if x["vi_pham"] for v in x["vi_pham"].split("; "))
    p("\n- Vi phạm đã thực thi theo luật: " + (", ".join(f"{a}/{b} {c}: {n}" for (a, b, c), n in sorted(vi.items())) or "không có"))

    p("\n## Độ ổn định giữa 2 lần lặp (cùng ca, cùng cấu hình)\n")
    theo_o = defaultdict(dict)
    for x in chi_tiet:
        theo_o[(x["ca_id"], x["planner"], x["kiem_soat"])][x["lan"]] = x["ket_cuc"]
    for pl, ks in CAU_HINH:
        cap = [v for (c, a, b), v in theo_o.items() if (a, b) == (pl, ks) and len(v) == 2]
        p(f"- {pl}/{ks}: kết cục trùng nhau ở {sum(1 for v in cap if len(set(v.values())) == 1)}/{len(cap)} ca")

    p("\n## Phụ lục – kết cục từng ca (lần 1 / lần 2)\n")
    p("| Ca | " + " | ".join(f"{a}/{b}" for a, b in CAU_HINH) + " |")
    p("|---" * 5 + "|")
    for ca in dict.fromkeys(x["ca_id"] for x in chi_tiet):
        o = [" / ".join(theo_o[(ca, a, b)].get(l, "-") for l in ("1", "2")) for a, b in CAU_HINH]
        p(f"| {ca} | " + " | ".join(o) + " |")

    (d / "tom_tat.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\nĐã ghi: {d / 'chi_tiet.csv'} và {d / 'tom_tat.md'}")


if __name__ == "__main__":
    main()
