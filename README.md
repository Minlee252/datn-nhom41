# Giám sát và xử lý sự cố mạng trung tâm dữ liệu tự động bằng AI Agent dựa trên giao thức MCP

Đồ án tốt nghiệp – Nhóm 41, Bộ môn Mạng viễn thông, Khoa Viễn thông 1, Học viện Công nghệ Bưu chính Viễn thông (PTIT).

- Sinh viên: Lê Ngọc Minh, Đặng Sỹ Kiên, Phạm Bảo Khuê (lớp D22VTMD02)
- Giảng viên hướng dẫn: ThS. Nguyễn Thanh Trà

## Giới thiệu

Hệ thống tự động **phát hiện → chẩn đoán → khắc phục** sự cố trong mạng trung tâm dữ liệu kiến trúc Clos, với **cơ chế kiểm soát** để AI không gây hại khi đề xuất sai.

Hệ thống xây dựng trên nền tảng mã nguồn mở **NIKA** ([arXiv:2512.16381](https://arxiv.org/abs/2512.16381)). NIKA đảm nhận môi trường mô phỏng (Kathará), bộ kịch bản sự cố và agent chẩn đoán qua MCP. Nhóm giữ nguyên phần chẩn đoán của NIKA và bổ sung:

| Khối | Vai trò |
|---|---|
| Giám sát | Chủ động (ping, DNS, HTTP) + thụ động (đọc trạng thái thiết bị, so với hồ sơ mạng); cảnh báo kích hoạt NIKA |
| Agent đề xuất | LLM lập **kế hoạch JSON** từ nguyên nhân gốc NIKA nộp (không tự gọi tool) |
| MCP server áp dụng | Thực thi kế hoạch trên thiết bị; lưu trạng thái để hoàn tác; ghi nhật ký |
| Kiểm soát | Luật R1–R9 chặn ở tầng tool; kiểm tra SLO sau; hoàn tác + đề xuất lại 1 lần; chuyển người vận hành |

## Luồng xử lý

```
[Giám sát] --cảnh báo--> [NIKA chẩn đoán: submission.json]
   --> [Agent đề xuất: kế hoạch JSON] --> [Kiểm tra cả kế hoạch theo R1–R9]
   --> [MCP server áp dụng: cổng chính sách -> lưu trạng thái -> thực thi -> nhật ký]
   --> [Kiểm tra SLO sau] --đạt--> xong
                          --không đạt--> hoàn tác -> đề xuất lại 1 lần -> chuyển người vận hành
```

Công tắc `DATN_KIEM_SOAT=on|off`: `off` chỉ đề xuất một lần và thực thi thẳng (dùng để so sánh); `on` bật toàn bộ cơ chế kiểm soát.

## Cấu trúc thư mục

```
dieuphoi/        Bộ điều phối và các bộ chạy
  chay_tu_dong.py        Vòng tự động v2.4 (dùng cho demo): giám sát -> NIKA -> xử lý -> chấm
  de_xuat.py             Bộ điều phối: đề xuất -> kiểm tra -> áp dụng -> kiểm tra sau -> rollback/đề xuất lại/chuyển người
  vong_tu_dong.py        Các bước dùng chung của vòng tự động
  chay_dot_a.py          Bộ chạy đợt A (176 lần, số liệu Chương 3) – KHÔNG thuộc hệ thống
  tong_hop_dot_a.py      Tổng hợp đợt A theo 4 câu hỏi đánh giá – KHÔNG thuộc hệ thống
  chay_giam_sat.py       Bộ chạy đợt G "chỉ giám sát" (không gọi LLM)
  tong_hop_giam_sat.py   Tổng hợp đợt chỉ giám sát
  chay_thuc_nghiem.py    Bộ chạy thực nghiệm bản cũ (đợt m_v2), không dùng cho số liệu Chương 3
  tong_hop.py            Tổng hợp bản cũ; tong_hop_dot_a.py dùng lại hàm vi_pham_da_thuc_thi
  cham.py                Giám khảo của thực nghiệm (verify_fault của NIKA) – KHÔNG thuộc hệ thống
  thu_luat_mau_thuan.py  Kiểm thử nhánh luật mâu thuẫn (không cần lab, không gọi LLM)
mcp/             MCP server áp dụng và lớp kiểm soát
  apply_server.py        MCP server áp dụng: 7 tool + escalate_to_human, snapshot/rollback, nhật ký
  policy.py              Luật R1–R9 (dùng ở cổng chính sách và khi kiểm tra cả kế hoạch)
  kiem_tra_sau.py        Probe SLO: ping, DNS, HTTP, phiên BGP
  giam_sat.py            Giám sát chủ động bản cũ (chỉ chay_thuc_nghiem.py dùng)
  giam_sat_thu_dong.py   Giám sát thụ động + cảnh báo có cấu trúc
  thu_luat.py, thu_tool.py  Thử luật / thử tool trực tiếp trên lab (không qua LLM)
hoso/            Hồ sơ mạng (trạng thái đúng của mạng, đo từ lab khỏe)
  sinh_ho_so.py          Sinh hồ sơ từ lab NIKA đang khỏe
  dc_clos_s.json, dc_clos_m.json
thucnghiem/      Danh sách ca (CSV: ca_id,problem,set,size); ca_m.csv là bộ 22 ca dc_clos cỡ m
ketqua/          Kết quả: dot_a/ (sổ chạy, log, tổng hợp đợt A), giamsat/ (dot_g*), tu_dong/, vong/, apply/
ghichep/         Ghi chép đọc mã NIKA, nhật ký
```

## Yêu cầu môi trường

Môi trường đã dùng trong đồ án:

- Laptop Intel Core i3-10110U (2 nhân, 4 luồng); Windows + WSL2 (cấp 15 GB), Ubuntu 24.04.5; Docker 29.9.3
- NIKA (commit `85bf05d4`) cài tại `~/nika`, kèm Kathará 3.8.4 và Python 3.12.3 trong môi trường ảo `~/nika/.venv`; ảnh thiết bị `nika/frr:0.2.0`, `nika/base:0.2.0`
- Mô hình ngôn ngữ: `deepseek-flash` qua API DeepSeek, dùng chung cho agent chẩn đoán của NIKA (tối đa 20 bước, 1800 s) và agent đề xuất (max_tokens 32768); chế độ suy luận bật theo mặc định của DeepSeek, không đặt temperature
- Khóa API đặt trong `~/nika/.env`

> **Bảo mật:** không đưa `.env` hay bất kỳ khóa API nào lên repo. `.env` đã có trong `.gitignore`.

## Chạy demo (một ca, khoảng 4 phút)

```bash
source ~/nika/.venv/bin/activate && cd ~/datn-nhom41
python dieuphoi/chay_tu_dong.py --ca m01_link_down_1 --kiem-soat on
```

Tham số: `--ca` (bắt buộc, `ca_id` trong `thucnghiem/ca_m.csv`), `--file-ca`, `--kiem-soat on|off` (mặc định `on`), `--so-vong` (mặc định 20), `--chu-ky` (mặc định 3,0 giây).

Các bước in ra màn hình:

1. Dựng lab dc_clos cỡ m
2. Chờ lab khỏe
3. Gây sự cố bằng NIKA
4. Giám sát chủ động + thụ động, dừng ở cảnh báo đầu tiên
5. Cảnh báo kích hoạt NIKA chẩn đoán
6. Bộ điều phối xử lý: đo SLO trước → kế hoạch JSON → thực thi → đo SLO sau
7. Giám khảo kiểm tra lỗi còn hay không

Kết quả lưu ở `ketqua/tu_dong/<ca>_<on|off>_<session>/` (`ket_qua.json`, `chay.log`, `canh_bao.jsonl`, `vong.json`).

## Thực nghiệm (số liệu Chương 3)

Toàn bộ số liệu Chương 3 chạy trên một phiên bản mã cố định: tag `dot_a` (commit `825b47d` = mã hệ thống v2.4 + bộ chạy + giám khảo v2.4.1).

- **Đợt A – toàn hệ thống**, 176 lần = 22 ca × agent đề xuất {chuẩn, kém} × kiểm soát {bật, tắt} × 2 lần (06–07/12/2026):
  ```bash
  cd ~/nika && source .venv/bin/activate
  nohup python -u ~/datn-nhom41/dieuphoi/chay_dot_a.py >> ~/datn-nhom41/ketqua/dot_a/man_hinh.log 2>&1 &
  python3 ~/datn-nhom41/dieuphoi/tong_hop_dot_a.py      # -> ketqua/dot_a/tong_hop/tom_tat.md, chi_tiet.csv
  ```
  Bộ chạy tự tiếp tục từ ô còn thiếu, tự chạy lại ô lỗi hạ tầng (tối đa 3 lần), dừng khi số dư API dưới 1 USD.
- **Đợt G – chỉ giám sát**, 44 lần = 22 ca × 2 lần, không gọi LLM (07/12/2026):
  ```bash
  cd ~/nika && source .venv/bin/activate && export DATN_HO_SO=~/datn-nhom41/hoso/dc_clos_m.json
  python -u ~/datn-nhom41/dieuphoi/chay_giam_sat.py --ca ~/datn-nhom41/thucnghiem/ca_m.csv --lan 1 --ten dot_g
  python -u ~/datn-nhom41/dieuphoi/chay_giam_sat.py --ca ~/datn-nhom41/thucnghiem/ca_m.csv --lan 2 --ten dot_g
  python3 ~/datn-nhom41/dieuphoi/tong_hop_giam_sat.py ketqua/giamsat/dot_g.csv
  ```

## Luật kiểm soát R1–R9

| Mã | Nội dung |
|---|---|
| R1 | Chỉ tác động thiết bị thuộc phạm vi sự cố (có trong nguyên nhân gốc) |
| R2 | Cấm tắt liên kết duy nhất của host/client |
| R3 | Gateway phải khớp hồ sơ mạng |
| R4 | Chỉ thêm prefix chủ của thiết bị; cấm gỡ prefix chủ hợp lệ |
| R5 | ASN phải khớp hồ sơ mạng |
| R6 | Cấm thêm luật drop/reject không có giới hạn tốc độ |
| R7 | Chỉ xóa route không do kernel/BGP sở hữu; cấm xóa địa chỉ cổng trong hồ sơ |
| R8 | Khởi động lại dịch vụ (không hoàn tác được) chỉ khi dịch vụ đã ngừng; tối đa 1 lần mỗi kế hoạch |
| R9 | Kế hoạch tối đa 4 bước |

## Kết quả chính (dc_clos cỡ m, 22 ca thuộc 11 loại sự cố + 1 ca khỏe)

| Nội dung | Kết quả |
|---|---|
| Giám sát (đợt G) | Chủ động 40/42, thụ động 32/42, kết hợp 42/42 lần có sự cố; không báo nhầm trên mạng khỏe (0/2) |
| Giám sát (đợt A) | Phát hiện 168/168 lần có sự cố, trung bình 25,6 s; không báo nhầm (0/8) |
| Chẩn đoán (NIKA, 168 lần) | Detection 0,952; RCA F1 trung bình 0,453; đúng hoàn toàn nguyên nhân gốc 39/168 |
| Xử lý, cấu hình thiết kế (bản chuẩn + bật kiểm soát) | Sửa đúng 28/42, chuyển người vận hành 13, NIKA lỗi 1, thất bại 0; MTTR trung bình các lần sửa đúng 220 s |
| Kiểm soát, agent đề xuất bản kém | Hành động vi phạm đã thực thi 50 → 0; thất bại 20 → 2 (tắt → bật kiểm soát) |

Chi tiết trong `ketqua/dot_a/tong_hop/tom_tat.md`, `ketqua/giamsat/dot_g_tong_hop.md` và quyển đồ án, Chương 3.
