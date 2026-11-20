---
description: "Claude Code 작업 세션을 Obsidian 노트로 요약 정리"
allowed-tools: Bash(python3:*), Bash(ls:*), Bash(mkdir:*), Read, Write, Glob
---

# /obsidian-log - Claude Code 작업 로그를 Obsidian에 기록

> Claude Code 세션 히스토리를 분석하여 Obsidian 노트로 자동 정리합니다.

## 사용법

```
/obsidian-log                                    # 어제 세션 요약 (기본값)
/obsidian-log --date 2026-01-30                 # 특정 날짜 세션 요약
/obsidian-log --range 2026-01-27 2026-01-30     # 날짜 범위 요약
/obsidian-log --week                             # 이번 주 요약
/obsidian-log --project mysticbox-backend        # 특정 프로젝트만 필터링
```

## 설정

- **Obsidian Vault 경로**: `/Users/kimhanwook/Documents/Obsidian Value`
- **저장 폴더**: `/Users/kimhanwook/Documents/Obsidian Value/agent-work/daily/` (절대경로 고정, 워크트리 아님)
- **파일명 형식**: `YYYY-MM-DD (Claude 작업 로그).md`
- **주간 요약 저장 폴더**: `/Users/kimhanwook/Documents/Obsidian Value/agent-work/weekly/` (일별 로그와 폴더가 다름. 없으면 생성)
- **주간 요약 형식**: `YYYY-WXX 주간 Claude 요약.md`
- **세션 데이터 경로**: `~/.claude/projects/*/*.jsonl`
- **타임존**: 모든 날짜/시각은 KST(UTC+9). JSONL 타임스탬프는 UTC이므로 변환 필요

## Behavioral Flow

### Phase 1: 인자 파싱 및 대상 날짜 결정

**대상 날짜는 KST 기준으로 결정한다.** JSONL 타임스탬프는 UTC이므로 Phase 2에서 변환 후 비교한다.

1. 사용자 입력에서 옵션 파싱:
   - 인자 없음 → 어제 날짜
   - `--date YYYY-MM-DD` → 특정 날짜
   - `--range YYYY-MM-DD YYYY-MM-DD` → 날짜 범위
   - `--week` → 이번 주 월~일
   - `--project 프로젝트명` → projectPath/cwd에 해당 문자열 포함 세션만 필터

### Phase 2: 세션 데이터 수집 (JSONL 단일 소스)

**`sessions-index.json`은 사용하지 않는다.** 실측 결과 현재 JSONL 세션 178개 중 인덱스에 등록된 것이 0개다(인덱스는 과거 세션만 보관). 제목은 인덱스의 `summary`가 아니라 JSONL의 `aiTitle`에서 얻는다.

Bash에서 python3 인라인 스크립트로 모든 JSONL을 **한 번만** 읽어 메타데이터·제목·사용자 발화를 동시에 추출한다.

#### 반드시 지킬 규칙

- **날짜(KST)**: 타임스탬프는 UTC(`...Z`). `[:10]`으로 자르면 안 된다. KST(UTC+9)로 변환 후 날짜를 비교한다. 안 그러면 새벽 0~9시 KST 세션이 전날로 분류된다.
- **제목**: `type: "ai-title"` 레코드의 `aiTitle` 필드가 진짜 제목(약 78% 존재). **`slug`는 쓰지 않는다** — 첫 user 레코드에 없고, 있어도 `melodic-pondering-ullman` 같은 랜덤 코드네임이다. `aiTitle`이 없으면 첫 실제 프롬프트로 대체한다.
- **발화 수**: `type: "user"` 레코드에는 tool_result가 섞여 있다(표본 90개 중 86개가 tool_result). `content` 안에 `type: "text"` 블록이 있는 것만 사용자 발화로 센다.
- **노이즈 제거**: 시스템이 끼워넣은 태그 블록(`<local-command-caveat>`, `<command-name>`, `<local-command-stdout>`, `<system-reminder>`, `<ide_selection>` …)을 정규식으로 통째 제거하고 **남은 실제 발화만** 쓴다. 프리픽스 목록 방식은 새 태그가 생길 때마다 뚫리므로 쓰지 않는다. 태그만 있고 남는 게 없으면 그 메시지는 발화로 세지 않는다.
- **서브에이전트 제외**: `isSidechain: true` 레코드는 사용자 발화가 아니다.
- **예외 처리**: 깨진 줄 하나로 세션 전체를 버리지 않는다. 줄 단위로만 건너뛰고, 읽기 실패한 파일 수는 `unreadable`로 보고한다.

```python
import json, glob, os, re
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

# <local-command-caveat>, <command-name>, <local-command-stdout>, <system-reminder>,
# <ide_selection> 등 시스템이 끼워넣은 태그 블록을 통째로 제거한다.
# 프리픽스 목록을 늘리는 대신 태그 자체를 지우므로 새 태그가 생겨도 자동 대응된다.
TAG_BLOCK = re.compile(r"<([a-z][a-z0-9_-]*)>.*?</\1>", re.S)

target_dates = ["YYYY-MM-DD"]   # Phase 1에서 결정 (KST 기준)
project_filter = None           # --project 옵션

def kst(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KST)

def clean(text):
    """태그 블록 제거 후 남은 실제 사용자 발화. 남는 게 없으면 빈 문자열."""
    return TAG_BLOCK.sub("", text).strip()

results, failed = [], 0
for path in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")):
    first = last = ai_title = None
    prompts = []
    try:
        with open(path) as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue                                   # 줄 단위로만 건너뜀
                if obj.get("aiTitle") and ai_title is None:
                    ai_title = obj["aiTitle"]
                if obj.get("type") != "user" or obj.get("isMeta") or obj.get("isSidechain"):
                    continue
                content = obj.get("message", {}).get("content", "")
                if isinstance(content, list):
                    content = next((i.get("text", "") for i in content
                                    if isinstance(i, dict) and i.get("type") == "text"), "")
                if not isinstance(content, str):
                    continue                                   # tool_result 등 제외
                body = clean(content)
                if not body:
                    continue                                   # 시스템 태그뿐인 메시지 제외
                if first is None:
                    first = obj
                last = obj
                prompts.append(body[:200])
    except OSError:
        failed += 1
        continue

    if not first:
        continue
    start = kst(first["timestamp"])
    if start.strftime("%Y-%m-%d") not in target_dates:
        continue
    cwd = first.get("cwd", "")
    if project_filter and project_filter not in cwd:
        continue
    end = kst(last["timestamp"])

    results.append({
        "jsonl_path": path,
        "sessionId": first.get("sessionId"),
        "date": start.strftime("%Y-%m-%d"),
        "startKST": start.strftime("%H:%M"),
        "endKST": end.strftime("%H:%M"),
        # --resume으로 며칠 뒤 이어붙인 세션은 소요 시간이 무의미하다 → None 처리
        "durationMin": (round((end - start).total_seconds() / 60)
                        if end.date() == start.date() else None),
        "resumedLater": end.date() != start.date(),
        "endDate": end.strftime("%Y-%m-%d"),
        "cwd": cwd,
        "project": cwd.split("/")[-1],
        "gitBranch": first.get("gitBranch", ""),
        "aiTitle": ai_title,                  # 영어가 많음 → 노트에는 한국어로 재작성
        "firstPrompt": prompts[0][:100],
        "promptCount": len(prompts),          # 실제 사용자 발화 수
        "prompts": prompts,
    })

results.sort(key=lambda x: (x["date"], x["startKST"]))
print(json.dumps({"sessions": results, "unreadable": failed}, ensure_ascii=False, indent=2))
```

### Phase 3: 세션 내용 분석 (핵심 파싱)

필터링된 각 세션에 대해:

1. **기본 메타데이터** (Phase 2에서 수집 완료):
   - `sessionId` → 세션 식별자
   - `aiTitle` → 세션 제목. **영어인 경우가 많으므로 그대로 쓰지 말고 노트에는 한국어 제목으로 재작성한다.** `null`이면 `firstPrompt`와 `prompts`를 근거로 제목을 직접 만든다
   - `firstPrompt` → 첫 실제 요청 (시스템 노이즈 제거됨)
   - `promptCount` → 사용자 발화 수 (tool_result 제외한 실제 요청 횟수)
   - `startKST`/`endKST`/`durationMin` → 시작·종료 시각(KST)과 소요 시간
   - `resumedLater` → `true`면 `claude --resume`으로 다른 날 이어붙인 세션. `durationMin`이 `null`이므로 "소요 시간" 줄 대신 `(N일 후 이어서 작업, ~ MM-DD)` 로 표기한다
   - `gitBranch` → 작업 브랜치
   - `cwd`/`project` → 프로젝트 경로/이름

2. **사용자 발화 활용** (핵심 요청 추출):
   - Phase 2가 반환한 `prompts` 배열(각 200자)을 그대로 쓴다. **JSONL을 다시 읽지 않는다.**
   - `prompts`에서 실제 지시에 해당하는 것을 골라 "핵심 요청" 목록으로 정리
   - 전체 흐름을 읽고 "작업 내용" 서술문 작성
   - `promptCount`가 1~2이고 내용이 단순 확인성이면 "유의미하지 않은 세션"으로 분류해 개요에만 반영

3. **프로젝트별/브랜치별 그룹핑**:
   - `project` (cwd의 마지막 경로)를 프로젝트명으로 사용
   - 같은 프로젝트 + 같은 브랜치의 세션을 묶기

### Phase 4: Obsidian 노트 생성

1. **저장 경로 확인**: 일별 로그는 `/Users/kimhanwook/Documents/Obsidian Value/agent-work/daily/`, 주간 요약(`--week` 또는 주간 범위)은 `/Users/kimhanwook/Documents/Obsidian Value/agent-work/weekly/` 폴더 존재 여부 확인
   - **반드시 이 절대경로에 쓴다.** 현재 작업 디렉토리가 Orca 워크트리(`~/orca/workspaces/...`)여도 그쪽에 쓰면 안 된다. 워크트리는 실행 후 삭제되므로 노트가 사라진다.
2. **파일명 결정**: `YYYY-MM-DD (Claude 작업 로그).md`
3. **기존 파일 확인**: 같은 이름의 파일이 있으면 사용자에게 덮어쓸지 물어보기
4. **노트 내용 생성**: 아래 템플릿에 따라 작성
5. **Write 도구로 파일 저장**

### Phase 5: 검증 및 안내

1. 생성된 파일 경로 출력
2. 세션 수, 프로젝트 수 등 간단한 통계 출력
3. Obsidian에서 확인하도록 안내

## 노트 템플릿

### 일별 로그

```markdown
# YYYY-MM-DD Claude Code 작업 로그

## 개요
- **총 세션**: N개
- **프로젝트**: project1, project2
- **시간대**: HH:MM ~ HH:MM (KST)

---

## 프로젝트명

### 🔀 `branch-name`

#### HH:MM - 세션 요약 제목 (한국어)
- **요청 수**: N
- **소요 시간**: 약 N분

**작업 내용**:
(세션 분석 결과를 바탕으로 Claude가 요약)

**핵심 요청**:
- 사용자가 요청한 내용 1
- 사용자가 요청한 내용 2

---

(세션 반복...)

---

## 오늘의 요약

### 완료한 작업
- [x] 작업 항목 1
- [x] 작업 항목 2

### 배운 점 / 메모
(세션에서 발견된 인사이트)

### 다음에 할 일
- [ ] 후속 작업
```

### 주간 요약 (--week 옵션)

```markdown
# YYYY W{XX} 주간 Claude Code 작업 요약

## 주간 통계
- **총 세션 수**: N
- **작업일**: N일
- **프로젝트**: project1, project2

---

## YYYY-MM-DD (요일)
- **프로젝트명** / `branch`: 세션 요약 (N건)
- **프로젝트명** / `branch`: 세션 요약 (N건)

## YYYY-MM-DD (요일)
...

---

## 주요 성과
- 성과 1
- 성과 2

## 다음 주 계획
- [ ] 계획 1
- [ ] 계획 2
```

## Tool Coordination

| 도구 | 용도 |
|------|------|
| **Bash(python3)** | JSONL 단일 패스 파싱 (KST 변환, aiTitle 추출, 발화 카운트, 날짜/프로젝트 필터) |
| **Bash(ls)** | Obsidian vault 폴더 존재 여부 확인 |
| **Bash(mkdir)** | 필요 시 하위 폴더 생성 |
| **Read** | JSONL 파일 부분 읽기 (보조) |
| **Write** | Obsidian 마크다운 노트 파일 생성 |
| **Glob** | 기존 노트 파일 검색 (관련 노트 링크용) |

## Boundaries

**Will:**
- Claude Code 세션 히스토리를 읽고 분석
- Obsidian vault `agent-work/daily/` 폴더에 일별 로그, `agent-work/weekly/` 폴더에 주간 요약 노트 생성
- 한국어와 영어 혼합 사용 (사용자 스타일)
- 프로젝트/브랜치별 그룹핑 요약

**Will Not:**
- 기존 Obsidian 노트 수정
- 세션 JSONL 파일 수정/삭제
- Git 명령어 실행 (커밋, 푸시 등)
- 외부 API 호출
- `.obsidian/` 설정 파일 수정
- 코드 변경

## CRITICAL BOUNDARIES

**DOCUMENTATION ONLY - NO CODE CHANGES**

이 커맨드는 문서 생성만 수행합니다. 코드 변경, git 조작, 테스트 실행 등은 절대 수행하지 않습니다.

**Output**: Obsidian vault에 마크다운 노트 파일 생성

**Completion Criteria**:
1. 대상 날짜의 모든 세션이 분석됨
2. 프로젝트/브랜치별로 그룹핑된 노트 생성됨
3. `agent-work/daily/`(일별) 또는 `agent-work/weekly/`(주간) 폴더에 파일 저장 완료
4. 생성된 파일 경로와 통계 출력
