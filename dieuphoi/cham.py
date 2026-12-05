"""GIÁM KHẢO cho thực nghiệm (KHÔNG thuộc hệ thống của nhóm – hệ thống không được gọi file này).

Dựng lại đối tượng sự cố của NIKA với đúng tham số đã inject rồi gọi verify_fault:
  verified=True  → dấu vết lỗi CÒN (chưa sửa được)
  verified=False → dấu vết lỗi HẾT
Một số loại sự cố của NIKA giữ trạng thái trong bộ nhớ lúc inject; nếu dựng lại không kiểm
được thì trả {"cham_duoc": False, "error": ...} và thực nghiệm dựa vào SLO.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _chi_tiet_luc_inject(session_id: str) -> dict[str, str]:
    """Đọc details={...} của dòng [failure_verified] lúc inject, trong chay.log của lần chạy.

    v2.4.1 (05/12): host_static_blackhole chọn dải bị blackhole lúc inject (prefix BGP đầu tiên
    trên router) và chỉ giữ trong bộ nhớ (_blackhole_network). Đối tượng dựng lại để chấm không
    có giá trị này nên verify kiểm nhầm dải của chính router → luôn báo 'lỗi hết'. Lấy lại dải
    đã inject từ nhật ký NIKA để chấm đúng. bgp_hijacking cũng giữ _target_network lúc inject
    (dải mặc định tính lại được nên dữ liệu cũ chấm đúng), lấy lại từ nhật ký cho chắc.
    """
    for log in sorted(ROOT.glob(f"ketqua/*/*_{session_id}/chay.log")):
        m = re.search(r"\[failure_verified\][^\n]*?details=\{([^}\n]*)\}", log.read_text(errors="replace"))
        if m:
            return dict(kv.strip().split("=", 1) for kv in m.group(1).split(",") if "=" in kv)
    return {}


def verify_fault_con(session_id: str, problem: str, overrides: dict[str, str]) -> dict:
    try:
        from nika.problems.registry import get_problem_instance, resolve_problem_name
        from nika.runtime.factory import resolve_backend
        from nika.utils.session import Session

        s = Session()
        s.load_running_session(session_id=session_id)
        sp = dict(getattr(s, "scenario_params", {}) or {})
        sp.setdefault("backend", resolve_backend({k: v for k, v in s.__dict__.items() if k != "store"}))
        name = resolve_problem_name(problem, s.scenario_name)
        p = get_problem_instance(problem_names=[name], scenario_name=s.scenario_name, **sp)
        params = p.resolve_params(dict(overrides)) if hasattr(p, "resolve_params") else None
        # loại sự cố giữ dải đã inject trong bộ nhớ: lấy lại từ nhật ký inject
        bien = {"host_static_blackhole": ("network", "_blackhole_network"),
                "bgp_hijacking": ("target_network", "_target_network")}.get(problem)
        if bien:
            mang = _chi_tiet_luc_inject(session_id).get(bien[0])
            if not mang and problem == "host_static_blackhole":  # hijack: thiếu thì dùng dải mặc định của NIKA như cũ
                return {"cham_duoc": False, "loi_con": None, "error": f"không thấy {bien[0]} đã inject trong chay.log"}
            if mang:
                setattr(p, bien[1], mang)
        r = p.verify_fault(params=params) if params is not None else p.verify_fault()
        return {"cham_duoc": True, "loi_con": bool(r.get("verified")), "details": r.get("details")}
    except Exception as exc:  # noqa: BLE001
        return {"cham_duoc": False, "loi_con": None, "error": f"{type(exc).__name__}: {exc}"}
