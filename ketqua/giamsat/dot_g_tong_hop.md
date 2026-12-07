# Tổng hợp dot_g.csv: 44 dòng

## Kiểm tra dữ liệu
- số (ca_id, lần) khác nhau: 44; số lần xuất hiện: {1: 44}
- session khác nhau: 44
- inject_ok khác True: []
- lệch nền > 0: []
- có ghi chú: []

## Phát hiện theo loại sự cố (mỗi ô: số lần / số lần chạy)

| Nhóm | Loại sự cố | n | Chủ động | Thụ động | Cả hai | Chỉ chủ động | Chỉ thụ động | Không | t chủ động TB (s) | t thụ động TB (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| Liên kết | link_down | 4 | 2/4 | 4/4 | 2/4 | 0/4 | 2/4 | 0/4 | 27.3 | 29.9 |
| Liên kết | link_packet_corruption | 4 | 4/4 | 0/4 | 0/4 | 4/4 | 0/4 | 0/4 | 29.4 | - |
| BGP | frr_service_down | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 30.3 | 30.3 |
| BGP | bgp_missing_route_advertisement | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 33.9 | 33.9 |
| BGP | bgp_acl_block | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 32.4 | 32.4 |
| Lọc/chuyển tiếp | http_acl_block | 4 | 4/4 | 0/4 | 0/4 | 4/4 | 0/4 | 0/4 | 35.5 | - |
| Lọc/chuyển tiếp | host_static_blackhole | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 29.4 | 29.4 |
| Dịch vụ/host | dns_service_down | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 27.5 | 27.5 |
| Dịch vụ/host | host_incorrect_gateway | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 34.6 | 34.6 |
| Tấn công | bgp_hijacking | 4 | 4/4 | 4/4 | 4/4 | 0/4 | 0/4 | 0/4 | 31.8 | 31.8 |
| Tấn công | web_dos_attack | 2 | 2/2 | 0/2 | 0/2 | 2/2 | 0/2 | 0/2 | 55.6 | - |
| Bình thường | healthy | 2 | 0/2 | 0/2 | 0/2 | 0/2 | 0/2 | 2/2 | - | - |
| **Tổng ca có lỗi** | | 42 | 40/42 | 32/42 | 30/42 | 10/42 | 2/42 | 0/42 | | |

Kết hợp hai nguồn phát hiện 42/42 lần có lỗi; báo nhầm ở ca healthy: 0/2

## Triệu chứng thụ động (loại kiểm tra bị lệch) theo loại sự cố
- link_down: {'cong': 8, 'gateway': 2, 'bgp': 4}; ví dụ: cong@client_0:eth0: DOWN (hồ sơ UP); gateway@client_0:default via None (hồ sơ 192.168.0.1); cong@super_spine_router_0:eth8: DOWN (hồ sơ UP)
- link_packet_corruption: không; ví dụ: -
- frr_service_down: {'dich_vu': 12, 'bgp': 4, '…(+9)': 4}; ví dụ: dich_vu@leaf_router_0_0:bgpd không chạy; dich_vu@leaf_router_0_0:watchfrr không chạy; dich_vu@leaf_router_0_0:zebra không chạy; bgp@leaf_router_0_0:lá
- bgp_missing_route_advertisement: {'network': 4}; ví dụ: network@leaf_router_0_0:thiếu ['10.0.0.0/24']
- bgp_acl_block: {'bgp': 16}; ví dụ: bgp@leaf_router_0_0:láng giềng 172.16.0.32: Connect; bgp@leaf_router_0_0:láng giềng 172.16.0.40: Connect; bgp@leaf_router_0_0:láng giềng 172.16.0.48: 
- http_acl_block: không; ví dụ: -
- host_static_blackhole: {'blackhole': 4}; ví dụ: blackhole@leaf_router_0_0:blackhole 10.0.1.0/24
- dns_service_down: {'dich_vu': 4}; ví dụ: dich_vu@dns_pod0:named không chạy
- host_incorrect_gateway: {'gateway': 4}; ví dụ: gateway@client_0:default via 192.168.0.254 (hồ sơ 192.168.0.1)
- bgp_hijacking: {'network': 4}; ví dụ: network@leaf_router_0_0:thừa ['10.1.3.0/25']
- web_dos_attack: không; ví dụ: -
- healthy: không; ví dụ: -
