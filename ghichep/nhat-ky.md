# Nhật ký ĐATN

## 20/10/2026 – Bước 0
Lệnh / việc: cài WSL2 + Ubuntu 24.04 vào D:\WSL, .wslconfig (15GB RAM, swap ở D), Git + SSH, repo datn-nhom41
Tầng: WSL2, nền hệ thống, dịch vụ ngoài
Kết quả thấy: free -h 14Gi / swap 4Gi; Python 3.12.3; systemd; ssh -T chào Minlee252
Nếu hỏng thì: wsl --install lần đầu chỉ cài WSL, phải chạy lại mới cài distro; tắt Unikey khi gõ lệnh
Nguồn: Microsoft WSL basic commands; NIKA README

## 06/11/2026 – Bước 1 (Linux, mạng, Docker, uv)
Lệnh / việc: ôn Bước 0; Chốt 1 Linux (grep -Fw, script, chmod); Chốt 2 ip addr/route, ping, traceroute, ss; Chốt 3 Docker Engine 29.9.3; Chốt 4 container, namespace, veth, bridge; Chốt 5 uv
Tầng: nền hệ thống, dịch vụ ngoài
Kết quả thấy: WSL 172.20.251.156/20, gw 172.20.240.1 (ttl=128 = Windows); DNS WSL 10.255.255.254; traceroute thấy ECMP ở chặng 4; r1 172.17.0.2 ping r2 172.17.0.3 ttl=64 qua docker0; iflink 10 = veth0f77c8e; r1 1.1MiB RAM
Nếu hỏng thì: Telex làm sai lệnh (dèault, ìlink) → tắt bộ gõ; BusyBox ip không có -br; Docker tắt/khởi động lại → container Exited (137), không tự chạy lại; tắt Docker phải dừng cả docker.socket
Nguồn: Docker Docs – Install Docker Engine on Ubuntu; uv install script (astral.sh)

## 24/11/2026
- DeepSeek deepseek-flash (provider deepseek) chạy thông với NIKA gốc, không cần sửa mã. Ca dc_clos_s_link_down (session 20261124-151358-7abfe9): mọi điểm 1.0; in 125.401 / out 11.215 token; 12 steps, 24 tool_calls; 111 s; ~$0.03/ca (giờ cao điểm). Nạp $2, ngân quỹ tối đa $15–20.
- Nemotron free (OpenRouter) 22/11: 2 ca hết bước; ca 2 tự sửa lỗi (ip link set eth0 up) dù prompt cấm → cần chặn ở tầng tool.
- Thiết kế thực nghiệm: 11 loại sự cố + healthy, 22 ca cỡ m × 2 cấu hình × 2 lần = 88 lần chạy.
- Đọc mã NIKA (chi tiết: doc-ma-nika-24-11.md). Hệ thống không được dùng verify_fault/recover_fault/ground truth (phía giám khảo).
- 7 tool áp dụng: set_link_state, set_default_route, restart_service, frr_bgp_network, frr_set_asn, nft_rule, remove_ip_entry + escalate_to_human.
- Thử lab:
  - link_down: bật 2 đầu chưa đủ, phải thêm lại default via 192.168.0.1;
  - frr_service_down: service frr start, BGP lên < 17 s;
  - dns_service_down: systemctl start named;
  - host_static_blackhole (10.0.1.0/24 trên leaf_router_0_0): ip route del blackhole → zebra tự cài lại route BGP; triệu chứng chỉ thấy từ dns_pod0.
- Ngày mai 25/11: MCP server áp dụng (tool 1, 2, 3, 4, 6 trước).
