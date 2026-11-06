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
