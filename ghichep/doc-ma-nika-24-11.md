# Đọc mã NIKA – tóm tắt buổi 24/11/2026 (Lê Ngọc Minh)

- NIKA commit 85bf05d4 (18/11/2026), Kathará 3.8.4, topo dc_clos cỡ s.
- Chat phụ chỉ để học/hiểu mã, **không ra quyết định**. Các mục "Đề xuất" ở cuối cần chốt ở chat chính.
- Lab thử nghiệm: session `20261124-164756-d49f0d` (lab `dc_clos__1124164756-d49f0d`). Session agent thật để đối chiếu: `20261124-151358-7abfe9`.

---

## 1. Bức tranh chung (3 cột)

| Cột | Thành phần | Vai trò |
|---|---|---|
| Thí sinh (agent) | `two_phase.py`, `phases/` → quầy MCP (`registry.py` chọn) → "cái remote" → lab | Chẩn đoán qua MCP |
| Giám khảo (NIKA) | `link.py`, `net_env/dc_clos/verify.py`, `validation/symptom/` | Phá mạng, giữ đáp án, kiểm tra. Agent không thấy |
| Giấy tờ | `ground_truth.json` (từ `link.py`), `submission.json` (từ `submit()`) → `evaluator/scoring.py` | Chấm điểm |

- **"Cái remote"** (`runtime` / `get_lab_api()`) là điểm hội tụ: cả thí sinh lẫn giám khảo chạm vào lab qua nó. Mọi thứ cuối cùng quy về lệnh `ip …`, `vtysh -c …` chạy trong container.
- NIKA hiện **chỉ chẩn đoán**, không có bước áp dụng biện pháp. Prompt gốc ghi "Do not provide mitigation unless explicitly required".

---

## 2. Từng file: vai trò và điều cần nhớ

### 2.1 `problems/link_interface/link.py` – người ra đề (lớp `LinkFailure`, ca `link_down`)
- Mỗi sự cố là 1 class, gồm `inject_fault` (phá), `verify_fault` (kiểm), `recover_fault` (gỡ).
- Trên Kathará, `link_down` = `ip link set … down` ở **cả 2 đầu**: client_0:eth0 và super_spine_router_0:eth2. Lý do: Kathará nối qua bridge, tắt 1 đầu thì đầu kia vẫn `up`.
- Đáp án: `link/client_0:eth0--super_spine_router_0:eth2`, loại `link_down`.
- `verify_fault` → `verified=True` = **lỗi còn**. `recover_fault` → `verified=True` = **đã gỡ** (ngược nghĩa).
- `recover_fault`:
  - chỉ kiểm đầu host;
  - **không khôi phục route tĩnh**;
  - **không workflow nào gọi** (chỉ `pool_audit.py` kiểm tra hàm có tồn tại).
- Trạng thái trước lỗi chỉ nằm trong bộ nhớ đối tượng (`self._link_down_peer`).

### 2.2 `problems/base.py` – khuôn chung cho mọi sự cố
- Mỗi sự cố có `self.net_env` (bản đồ mạng) và `self.runtime` (cái remote).
- Chạy lệnh vào node:
  - `runtime.exec(node, cmd)` cho lệnh thô;
  - `runtime.set_interface_state(...)` cho bản đóng gói, có ghi log `network_change`.
  - Từ CLI: `nika exec <node> <lệnh>`.
- `get_task_description()` dặn agent không đề xuất khắc phục.
- NIKA có sẵn `capture_link_state` / `restore_link_state` (`runtime/kathara/interface_snapshot.py`): chụp MAC, MTU, IP, route, ARP của 1 cổng. Hàm viết cho lỗi tách cổng (VDE), chưa chắc dùng thẳng được cho `link_down`.

### 2.3 `mcp/servers/common/host_server.py` – quầy quan sát cho agent
- 4 tool: `curl_web_test`, `iperf_test`, `active_tcp_probe`, `exec_shell`.
- `exec_shell` vào shell của **mọi node** (router lẫn host), chạy được cả lệnh Linux lẫn `vtysh -c …`.
- Quầy **chỉ chuyển lời, không kiểm soát**: lệnh sửa (`ip link set eth0 up`) vẫn chạy được, chỉ có prompt ngăn.
- Khuôn tool: `@mcp.tool()` + hàm có kiểu tham số + docstring → `get_lab_api()` / `get_lab_runtime()`.
  - ⚠️ Đặt `@mcp.tool()` **ngoài cùng**. Trong NIKA, `@safe_tool` đặt trên `@mcp.tool()` nên không có tác dụng. Đã kiểm mã FastMCP: `tool()` đăng ký hàm gốc.
- Server phải được khai trong `mcp/registry.py` (`MCP_SERVER_SPECS`) và được chọn trong `select_diagnosis_servers()`. dc_clos nhận host + pingmesh + packet_capture.
- Agent gọi tool qua gateway HTTP `/mcp/<tên>/mcp`, gắn với session id. Phiên phải đang `running`.

### 2.4 `net_env/dc_clos/verify.py` – khám tổng quát cả mạng
- **Khám nhanh** (`verify_dc_clos_lab_startup`, chạy mặc định khi `nika env run`): nodes_deployed, bgp_sessions_established (12 phiên), client_ipv4.
- **Khám đầy đủ** (`verify_dc_clos_lab`, chỉ chạy khi `runtime_validation.depth: full`): thêm ping DNS, `dig @10.0.0.2 ns0.pod0 A`, `curl http://web0.pod0/` = 200.
- `verified=True` = **mạng khỏe**.
- Khám nhanh **không bắt được** link_down ở client_0, vì IP vẫn còn và đó không phải link BGP.

### 2.5 `agent/utils/two_phase.py` + `agent/byo/langgraph/phases/` – luật thi 2 vòng
- **Vòng 1 – chẩn đoán**: tool quan sát, tối đa `max_steps` lượt LLM, ra báo cáo văn tự do.
- **Đóng băng**: khoá báo cáo, rồi mới đưa danh mục loại lỗi + id tài nguyên.
- **Vòng 2 – nộp**: chỉ có tool `submit()`, ra `submission.json`.
- Mỗi vòng = LLM + system prompt + bộ tool riêng (`filter_phase_servers`; gateway kiểm tra vòng) + `ModelCallLimitMiddleware`.
- Ngay vòng 1, agent vẫn có `exec_shell`, nên vẫn sửa được mạng.

### 2.6 `ground_truth.json` / `submission.json` / `evaluator/scoring.py`
- `submission.json` = `diagnosis_report` (vòng 1) + `is_anomaly`, `root_causes` (vòng 2).
- Máy **chỉ chấm phiếu, so chuỗi chính xác**: detection, localization (chỗ), fault_type (loại), rca (cặp chỗ + loại), tính theo precision/recall trên tập.
- Ca 7abfe9: mọi điểm 1.0, dù báo cáo có kết luận phụ sai ("hai spine trùng router-id").
- Báo cáo agent xác nhận chuỗi hệ quả: tắt 2 đầu → mất route connected → FRR không quảng bá 192.168.0.0/24 (chỉ `=`, không `*>`) → spine `PfxRcd=0` → cả fabric mất đường về client.
- §5.1 của báo cáo ("client_0 không có route default, bật link lại vẫn không ra ngoài") đúng về **hệ quả**, sai về **nguyên nhân**: không phải thiếu cấu hình, mà kernel xoá route khi tắt cổng.

### 2.7 `validation/symptom/` – đo triệu chứng (trước/sau)
- Chỉ dùng cho kiểm thử / audit bộ kịch bản, **không chạy** trong `nika agent run`.
- Mỗi lớp sự cố khai `symptom_probe`, `symptom_class` (vd `custom`, `unreachable`).
- link_down ở host: dùng **người quan sát + đối chứng**.
  - Trước khi phá: người quan sát ping host đích và host đối chứng, cả hai 0%.
  - Sau khi phá: host đích mất 100%, đối chứng vẫn 0%.
  - Hàm: `link_path_baseline` / `link_path_lost`.
- Code biết trước chỗ lỗi và giữ trạng thái trong `problem._audit_…`, nên với giám sát thật chỉ mượn được các hàm đo (`ping_stats`, `echo`).

### 2.8 `mcp/servers/kathara/frr_server.py` + `service/lab/frr_api.py`
- `frr_server.py` có 1 tool `frr_get_rpki_status`. Chỉ được cắm khi tên kịch bản có `rpki` (`isp_abilene_ebgp_rpki`, `isp_geant_ebgp_rpki`; sự cố `bgp_rpki_invalid_route_leak`), nên **đóng với dc_clos**.
- `FRRAPIMixin` có hàm **đọc** FRR (bọc `vtysh -c`): `frr_show_running_config`, `frr_get_bgp_summary`, `frr_get_bgp_asn_number`, `frr_exec`. **Không có hàm ghi**.
- Mẫu ghi cấu hình FRR (từ `problems/routing_control_plane/bgp.py`):
  `vtysh -c 'configure terminal' -c 'router bgp <ASN>' -c 'address-family ipv4 unicast' -c '[no] network <prefix>' -c 'end' -c 'write memory'`, sau đó `vtysh -c 'clear ip bgp * soft out'`.

### Ba mức kiểm tra trong NIKA

| Mức | Hàm | Hỏi gì |
|---|---|---|
| Dấu vết | `verify_fault` | Đúng chỗ bị phá còn dấu vết không |
| Triệu chứng | `evaluate_symptom` | Lỗi này có làm mất kết nối thật không |
| Sức khỏe chung | `verify_lab` (đầy đủ) | Toàn mạng có khỏe không |

---

## 3. Thí nghiệm trên lab (đã chạy thật)

Lệnh gây lỗi: `nika failure inject link_down --set host_name=client_0 --set intf_name=eth0`

| # | Thao tác | Kết quả | Kết luận |
|---|---|---|---|
| 1 | `nika exec client_0 ip route` khi đang lỗi | rỗng | client_0 mất **mọi** route |
| 2 | Bật 2 đầu (`ip link set eth0 up` / `eth2 up`), `ip route` | chỉ còn `192.168.0.0/24 dev eth0 proto kernel …` | **Mất `default via 192.168.0.1`**, kernel không tự trả lại |
| 3 | `curl http://web0.pod0/` (chỉ bật cổng) | `000` | Chưa khỏe theo khám đầy đủ |
| 4 | `ip route add default via 192.168.0.1 dev eth0`, rồi `dig @10.0.0.2 ns0.pod0 A` / `curl` | `10.0.0.2` / `200` | Khỏe |
| 5 | `dns_pod0 ping 192.168.0.2` khi khỏe | 0% loss, `ttl=61` | Thông. 64 − 3 router |
| 6 | Xoá route default (cổng vẫn up), ping lại | TIMEOUT, không có trả lời | **Cổng up (verify_fault đạt) nhưng triệu chứng vẫn còn** |

**Kết luận đã kiểm chứng:**
- Sửa đúng link_down ở host = **bật 2 đầu + khôi phục `default via 192.168.0.1`**.
- `recover_fault` của NIKA chưa đủ.
- Kiểm tra sau khi sửa không thể chỉ dựa vào `verify_fault`.

Ghi chú lệnh: IP dns_pod0 = 10.0.0.2. Khi ping trong `nika exec` nên thêm `-W 1` để không bị timeout 10 s.

---

## 4. Đề xuất – mang về chat chính (CHƯA CHỐT)

1. **Snapshot vs trạng thái đúng:** lúc agent sửa, lỗi đã xảy ra rồi, nên snapshot chỉ phục vụ **rollback hành động của mình**. "Trạng thái đúng" lấy từ cấu hình gốc / hồ sơ mạng.
2. **Snapshot chia 2 kiểu:**
   - lỗi link/cổng: chụp operstate + `ip -4 route show dev X` (có thể mượn `capture_link_state`);
   - lỗi BGP: chụp `show running-config` (`frr_show_running_config`). Lưu ý `write memory`: rollback phải trả cả bản đã lưu.
   - Lưu snapshot ra ngoài bộ nhớ (file / session), không giữ trong biến như NIKA.
3. **Tool sửa link_down** phải bật cả 2 đầu và khôi phục route tĩnh trên host.
4. **Kiểm tra sau khi áp dụng:** `verify_fault` (phải False) + `verify_lab` **đầy đủ** (không dùng bản startup) + SLO. Có thể thêm hàm baseline triệu chứng.
5. **Lớp kiểm soát phải chặn ở tầng tool**, không trông vào prompt. `exec_shell` không chặn lệnh nào, kể cả ở vòng chẩn đoán. Tận dụng cơ chế lọc server theo vòng (`filter_phase_servers`) + gateway làm một chốt.
6. **Thêm vòng thứ 3 (đề xuất/áp dụng)** theo khuôn `diagnosis.py` / `submission.py`, với bộ server riêng chỉ gồm MCP server áp dụng, và đăng ký server mới trong `mcp/registry.py`.
7. **Đầu vào cho bước đề xuất biện pháp:** dùng `root_causes` trong phiếu nộp (chỗ + loại), không dựa vào toàn bộ bài văn, vì bài văn có thể có kết luận phụ sai.
8. **Ghi log hành động** của MCP server bằng `log_network_change` sẵn có, để có vết kiểm toán.
9. **Giám sát (27/11):** mượn các hàm đo của `validation/symptom` và mẫu người quan sát + đối chứng. Không dùng nguyên khối vì code đó biết trước chỗ lỗi.
10. **Ví dụ minh họa cho Ch2/Ch3:** ca 7abfe9 (điểm 1.0 nhưng có kết luận phụ sai; §5.1 đúng hệ quả) và thí nghiệm "cổng up nhưng mất route".

---

## 5. Việc còn lại tối 24/11 (theo lộ trình, làm ở chat chính)
- Bảng 33 loại sự cố, chọn nhóm tự sửa.
- Chưa đọc: chi tiết `task_server.py` (`submit`), gateway MCP, `agent/utils/template.py` (toàn văn prompt).
