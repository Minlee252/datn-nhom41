"""GIÁM KHẢO cho thực nghiệm (KHÔNG thuộc hệ thống của nhóm – hệ thống không được gọi file này).

Dựng lại đối tượng sự cố của NIKA với đúng tham số đã inject rồi gọi verify_fault:
  verified=True  → dấu vết lỗi CÒN (chưa sửa được)
  verified=False → dấu vết lỗi HẾT
Một số loại sự cố của NIKA giữ trạng thái trong bộ nhớ lúc inject; nếu dựng lại không kiểm
được thì trả {"cham_duoc": False, "error": ...} và thực nghiệm dựa vào SLO.
"""

from __future__ import annotations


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
        r = p.verify_fault(params=params) if params is not None else p.verify_fault()
        return {"cham_duoc": True, "loi_con": bool(r.get("verified")), "details": r.get("details")}
    except Exception as exc:  # noqa: BLE001
        return {"cham_duoc": False, "loi_con": None, "error": f"{type(exc).__name__}: {exc}"}
