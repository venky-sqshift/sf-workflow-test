from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_PATH = ROOT / "automation" / "BUILD_STATE.json"
PROMPT_PATH = ROOT / "automation" / "NEXT_PROMPT.md"
RUN_LOG_PATH = ROOT / "automation" / "RUN_LOG.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_state() -> dict:
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    state["updated_at"] = now_utc()
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def append_log(message: str) -> None:
    with RUN_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(f"\n## {now_utc()}\n- {message}\n")


def run_cmd(cmd: str) -> tuple[int, str]:
    proc = subprocess.run(
        cmd,
        shell=True,
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, output.strip()


def print_status() -> None:
    state = load_state()
    print("\n=== BUILD STATUS ===")
    print(f"Project        : {state['project_name']}")
    print(f"Phase          : {state['current_phase']}")
    print(f"Batch          : {state['current_batch']}")
    print(f"Status         : {state['status']}")
    print(f"Last step      : {state['last_completed_step']}")
    print(f"Next goal      : {state['next_goal']}")
    print(f"Last tests     : {state['last_test_result']}")
    print(f"Last boundaries: {state['last_boundary_result']}")
    print(f"Updated at     : {state['updated_at']}")
    print("====================\n")


def show_resume_prompt() -> None:
    state = load_state()
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    print("\n=== PASTE THIS INTO CLAUDE ===\n")
    print(prompt)
    print("\n=== CURRENT STATE JSON ===\n")
    print(json.dumps(state, indent=2))
    print("\n==============================\n")


def mark_progress(
    *,
    phase: str,
    completed_step: str,
    next_goal: str,
    status: str = "paused",
) -> None:
    state = load_state()
    state["current_phase"] = phase
    state["last_completed_step"] = completed_step
    state["next_goal"] = next_goal
    state["status"] = status
    if phase not in state["completed_phases"] and status == "done":
        state["completed_phases"].append(phase)
    save_state(state)
    append_log(f"Completed step: {completed_step}\n- Next goal: {next_goal}")


def run_tests() -> None:
    state = load_state()
    code, output = run_cmd('python3 -m pytest -m "not integration"')
    state["last_test_command"] = 'python3 -m pytest -m "not integration"'
    state["last_test_result"] = "PASS" if code == 0 else "FAIL"
    save_state(state)
    print(output)
    if code != 0:
        raise SystemExit(code)


def run_boundaries() -> None:
    state = load_state()
    code, output = run_cmd("python3 scripts/check_import_boundaries.py")
    state["last_boundary_command"] = "python3 scripts/check_import_boundaries.py"
    state["last_boundary_result"] = "PASS" if code == 0 else "FAIL"
    save_state(state)
    print(output)
    if code != 0:
        raise SystemExit(code)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Workflow Intel resume helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status")
    sub.add_parser("resume-prompt")
    sub.add_parser("test")
    sub.add_parser("boundaries")

    mark = sub.add_parser("mark")
    mark.add_argument("--phase", required=True)
    mark.add_argument("--completed-step", required=True)
    mark.add_argument("--next-goal", required=True)
    mark.add_argument("--status", default="paused")

    args = parser.parse_args()

    if args.cmd == "status":
        print_status()
    elif args.cmd == "resume-prompt":
        show_resume_prompt()
    elif args.cmd == "test":
        run_tests()
    elif args.cmd == "boundaries":
        run_boundaries()
    elif args.cmd == "mark":
        mark_progress(
            phase=args.phase,
            completed_step=args.completed_step,
            next_goal=args.next_goal,
            status=args.status,
        )


if __name__ == "__main__":
    main()
