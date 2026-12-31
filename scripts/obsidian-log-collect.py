#!/usr/bin/env python3
"""/obsidian-log 용 세션 수집기. Claude Code 와 Hermes 의 사용자 발화를 날짜(KST)별로 모은다.

사용:
  python3 obsidian-log-collect.py 2026-12-30
  python3 obsidian-log-collect.py 2026-12-25 2026-12-27        # 범위(양 끝 포함)
  python3 obsidian-log-collect.py 2026-12-30 --project oracle  # 경로·제목 필터

읽기 전용이다. 결과는 표준 출력의 JSON 하나다.
세션의 시작일이 아니라 발화 하나하나의 날짜로 고른다. 며칠에 걸쳐 이어 쓰는 대화도
그날 말한 만큼 그날 로그에 들어간다.
"""
import argparse
import glob
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HOME = os.path.expanduser("~")
PROMPT_LEN = 1000
REPLY_LEN = 900
TURN_REPLY_LEN = 300

# 시스템이 끼워 넣은 태그 블록(<system-reminder>, <command-name> ...)을 통째로 지운다.
TAG_BLOCK = re.compile(r"<([a-z][a-z0-9_-]*)>.*?</\1>", re.S)
# Hermes 가 발화 뒤에 붙이는 첨부 본문·경고.
HERMES_TAIL = re.compile(r"\n+--- (?:Attached Context|Context Warnings) ---.*", re.S)
# Hermes 가 user 역할로 저장하는 압축 요약·완료 알림. display_kind 가 비어 있을 때의 대비책이다.
HERMES_NOTICE = re.compile(r"^\[(?:CONTEXT COMPACTION|ASYNC DELEGATION|IMPORTANT: Background process)")
# 작업 도중 보낸 발화를 감싸는 표시. 안의 글만 남긴다.
STEER_MARK = re.compile(r"\[/?OUT-OF-BAND USER MESSAGE[^\]]*\]")
SECRET = re.compile(
    r"(?i)\b(sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]{20,}|xox[abprs]-[a-z0-9-]{10,}|AKIA[0-9A-Z]{16}"
    r"|eyJ[a-z0-9_-]{10,}\.[a-z0-9_-]{10,}\.[a-z0-9_-]+)"
)
SECRET_KV = re.compile(
    r"(?i)((?:password|passwd|secret|token|api[_-]?key|appcode|비밀번호)\s*[:=]\s*)[^\s,;'\"`]+"
)


def mask(text):
    return SECRET_KV.sub(r"\1***", SECRET.sub("***", text))


def shorten(text, limit):
    text = mask(text.strip())
    return text if len(text) <= limit else text[:limit] + "…"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            i.get("text", "") for i in content if isinstance(i, dict) and i.get("type") == "text"
        )
    return ""


def hermes_choices(content):
    """질문 창(clarify) 결과에서 사용자가 답한 것만 `질문 → 답` 으로 뽑는다."""
    try:
        data = json.loads(content)
        if isinstance(data, str):
            data = json.loads(data)
    except json.JSONDecodeError:
        return []  # 압축 뒤 남은 사본. 같은 시각의 원본에서 읽는다
    if not isinstance(data, dict):
        return []
    return [f"{shorten(q.get('question', ''), 500)} → {q.get('user_response')}"
            for q in data.get("responses") or [] if q.get("status") == "answered"]


def summarize(base, turns, replies, choices, dates):
    """날짜별로 나눠 세션 항목을 만든다. turns/replies/choices 는 (KST 시각, 글) 목록."""
    out = []
    for date in dates:
        day = [(t, x) for t, x in turns if t.strftime("%Y-%m-%d") == date]
        if not day:
            continue
        answers = [(t, x) for t, x in replies if t.strftime("%Y-%m-%d") == date]
        # 발화마다 다음 발화 전까지의 마지막 답변을 붙인다. 한 대화에서 주제가 바뀌어도
        # 앞 작업이 어떻게 끝났는지 알 수 있다.
        pairs = []
        for i, (at, prompt) in enumerate(day):
            until = day[i + 1][0] if i + 1 < len(day) else None
            mine = [x for t, x in answers if t >= at and (until is None or t < until)]
            is_last = i + 1 == len(day)
            picked = [shorten(x, PROMPT_LEN) for t, x in choices
                      if t.strftime("%Y-%m-%d") == date and t >= at and (until is None or t < until)]
            pairs.append({
                "at": at.strftime("%H:%M"),
                "prompt": shorten(prompt, PROMPT_LEN),
                "reply": shorten(mine[-1], REPLY_LEN if is_last else TURN_REPLY_LEN) if mine else None,
                **({"choices": picked} if picked else {}),
            })
        out.append({
            **base,
            "date": date,
            "startKST": day[0][0].strftime("%H:%M"),
            "endKST": day[-1][0].strftime("%H:%M"),
            "continued": turns[0][0].strftime("%Y-%m-%d") < date,
            "promptCount": len(day),
            "turns": pairs,
        })
    return out


def collect_claude(dates, warnings):
    out = []
    oldest = datetime.strptime(dates[0], "%Y-%m-%d").replace(tzinfo=KST).timestamp()
    for path in glob.glob(f"{HOME}/.claude/projects/*/*.jsonl"):
        title, cwd, branch, sid = None, "", "", None
        turns, replies, choices = [], [], []
        try:
            if os.path.getmtime(path) < oldest:
                continue  # 대상 날짜 이전에 끝난 파일
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # 깨진 줄만 건너뛴다
                    if not isinstance(obj, dict):
                        continue
                    title = obj.get("aiTitle") or title
                    kind = obj.get("type")
                    if kind not in ("user", "assistant") or obj.get("isMeta") or obj.get("isSidechain"):
                        continue
                    if not obj.get("timestamp"):
                        continue
                    at = datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00")).astimezone(KST)
                    result = obj.get("toolUseResult")
                    if isinstance(result, dict) and isinstance(result.get("answers"), dict):
                        choices += [(at, f"{shorten(q, 500)} → {v}") for q, v in result["answers"].items()]
                    body = text_of((obj.get("message") or {}).get("content", ""))
                    body = TAG_BLOCK.sub("", body).strip()
                    if not body:
                        continue  # tool_result 나 시스템 태그뿐인 줄
                    if kind == "assistant":
                        replies.append((at, body))
                        continue
                    if not turns:
                        cwd, sid = obj.get("cwd", ""), obj.get("sessionId")
                        branch = obj.get("gitBranch", "")
                    turns.append((at, body))
        except OSError as e:
            warnings.append(f"Claude Code 세션 파일을 읽지 못함: {path} ({e.strerror})")
            continue
        if not turns:
            continue
        first = turns[0][1]
        if "/.hermes/cache/scratch" in cwd or first.startswith("/hw:brief"):
            role = "auto"  # 모델 확인용 일회성 실행, 아침 브리핑 자신
        elif "agent-work/team/tasks/" in first or "/briefs/" in first:
            role = "worker"  # Hermes 리드가 지시서로 맡긴 작업자
        else:
            role = "user"
        base = {
            "tool": "Claude Code", "role": role, "title": title, "sessionId": sid,
            "cwd": cwd, "project": os.path.basename(cwd), "gitBranch": branch,
        }
        out += summarize(base, turns, replies, choices, dates)
    return out


def collect_hermes(dates, warnings):
    dbs = [f"{HOME}/.hermes/state.db"] + sorted(glob.glob(f"{HOME}/.hermes/profiles/*/state.db"))
    dbs = [p for p in dbs if os.path.exists(p)]
    if not dbs:
        warnings.append("Hermes 세션 DB(~/.hermes/state.db)가 없음")
    start = datetime.strptime(dates[0], "%Y-%m-%d").replace(tzinfo=KST).timestamp()
    end = datetime.strptime(dates[-1], "%Y-%m-%d").replace(tzinfo=KST).timestamp() + 86400
    out = []
    for path in dbs:
        try:
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
            con.row_factory = sqlite3.Row
            # active=0 이면서 compacted=0 인 줄은 사용자가 되돌리거나 고쳐 보낸 옛 발화다.
            rows = con.execute(
                """
                select s.id sid, s.source, s.title, s.cwd, s.git_branch, s.started_at,
                       m.role, m.content, m.timestamp, m.display_kind, m.tool_name
                from messages m join sessions s on s.id = m.session_id
                where (m.role in ('user', 'assistant') or m.tool_name = 'clarify')
                  and s.source not in ('subagent', 'cron')
                  and m.timestamp >= ? and m.timestamp < ?
                  and (m.active = 1 or m.compacted = 1 or m.tool_name = 'clarify')
                  and coalesce(m._compressed_summary, 0) = 0
                order by s.id, m.timestamp, m.id
                """,
                (start, end),
            ).fetchall()
            con.close()
        except sqlite3.Error as e:
            warnings.append(f"Hermes DB를 읽지 못함: {path} ({e})")
            continue

        sessions = {}
        for r in rows:
            s = sessions.setdefault(r["sid"], {"row": r, "turns": [], "replies": [], "choices": [], "seen": set()})
            body = r["content"] or ""
            if r["role"] == "tool":
                at = datetime.fromtimestamp(r["timestamp"], KST)
                for x in hermes_choices(body):
                    if (at, x) not in s["choices"]:
                        s["choices"].append((at, x))
                continue
            if body.startswith("["):
                try:
                    body = text_of(json.loads(body)) or body  # 이미지가 섞인 발화는 JSON 배열로 저장된다
                except json.JSONDecodeError:
                    pass
            at = datetime.fromtimestamp(r["timestamp"], KST)
            if r["role"] == "assistant":
                if body.strip():
                    s["replies"].append((at, body))
                continue
            if r["display_kind"] not in (None, "steer") or HERMES_NOTICE.match(body):
                continue
            body = STEER_MARK.sub("", HERMES_TAIL.sub("", TAG_BLOCK.sub("", body))).strip()
            # 압축할 때 같은 발화가 다시 저장된다. 같은 날 같은 글은 한 번만 센다.
            key = (at.strftime("%Y-%m-%d"), body)
            if not body or key in s["seen"]:
                continue
            s["seen"].add(key)
            s["turns"].append((at, body))

        for sid, s in sessions.items():
            if not s["turns"]:
                continue
            r = s["row"]
            base = {
                "tool": "Hermes", "role": "user", "title": r["title"], "sessionId": sid,
                "source": r["source"], "cwd": r["cwd"] or "",
                "project": os.path.basename(r["cwd"] or ""), "gitBranch": r["git_branch"] or "",
            }
            began = datetime.fromtimestamp(r["started_at"], KST).strftime("%Y-%m-%d")
            for item in summarize(base, s["turns"], s["replies"], s["choices"], dates):
                item["continued"] = began < item["date"]
                out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start")
    ap.add_argument("end", nargs="?")
    ap.add_argument("--project", help="경로나 제목에 이 글자가 든 세션만")
    ap.add_argument("--out", help="JSON 을 쓸 파일. 없으면 표준 출력")
    a = ap.parse_args()
    d0 = datetime.strptime(a.start, "%Y-%m-%d")
    d1 = datetime.strptime(a.end or a.start, "%Y-%m-%d")
    if d1 < d0:
        ap.error("끝 날짜가 시작 날짜보다 빠르다")
    dates = [(d0 + timedelta(days=i)).strftime("%Y-%m-%d") for i in range((d1 - d0).days + 1)]

    warnings = []
    sessions = collect_claude(dates, warnings) + collect_hermes(dates, warnings)
    if a.project:
        q = a.project.lower()
        sessions = [s for s in sessions if q in f"{s['cwd']} {s['title'] or ''}".lower()]
    sessions.sort(key=lambda s: (s["date"], s["startKST"]))
    counts = {}
    for s in sessions:
        k = f"{s['tool']}/{s['role']}"
        counts[k] = counts.get(k, 0) + 1
    result = json.dumps({"dates": dates, "counts": counts, "warnings": warnings, "sessions": sessions},
                        ensure_ascii=False, indent=1)
    if not a.out:
        print(result)
        return
    # 하루치도 3만 자에 가까워 터미널 출력이 잘릴 수 있다. 파일로 쓰고 목록만 출력한다.
    out = os.path.expanduser(a.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(result)
    print(json.dumps({"out": out, "lines": result.count("\n") + 1, "counts": counts,
                      "warnings": warnings}, ensure_ascii=False))
    for s in sessions:
        print(s["date"], f"{s['startKST']}~{s['endKST']}", s["tool"], s["role"], s["promptCount"],
              s["title"] or s["turns"][0]["prompt"][:40].replace("\n", " "), sep=" | ")


if __name__ == "__main__":
    main()
