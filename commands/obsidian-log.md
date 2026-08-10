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
- **저장 폴더**: `agent-work/daily/`
- **파일명 형식**: `YYYY-MM-DD (Claude 작업 로그).md`
- **주간 요약 형식**: `YYYY-WXX 주간 Claude 요약.md`
- **세션 데이터 경로**: `~/.claude/projects/*/sessions-index.json`

## Behavioral Flow

### Phase 1: 인자 파싱 및 대상 날짜 결정

1. 사용자 입력에서 옵션 파싱:
   - 인자 없음 → 어제 날짜
   - `--date YYYY-MM-DD` → 특정 날짜
   - `--range YYYY-MM-DD YYYY-MM-DD` → 날짜 범위
   - `--week` → 이번 주 월~일
   - `--project 프로젝트명` → projectPath/cwd에 해당 문자열 포함 세션만 필터

### Phase 2: 세션 데이터 수집 (듀얼 소스)

**중요**: `sessions-index.json`은 최근 세션을 포함하지 않을 수 있다. 반드시 JSONL 파일 직접 스캔을 병행해야 한다.

#### 방법 1: JSONL 파일 직접 스캔 (기본, 항상 실행)

Bash에서 python3 인라인 스크립트로 모든 JSONL 파일의 첫 번째 사용자 메시지에서 날짜와 메타데이터를 추출한다.

```python
import json, glob, os

target_dates = ["YYYY-MM-DD"]  # Phase 1에서 결정
project_filter = None  # --project 옵션

projects_dir = os.path.expanduser("~/.claude/projects")
results = []

for jsonl_path in glob.glob(os.path.join(projects_dir, "*", "*.jsonl")):
    try:
        with open(jsonl_path) as f:
            first_user = None
            last_msg = None
            user_count = 0
            for line in f:
                obj = json.loads(line)
                if obj.get("type") == "user" and not obj.get("isMeta"):
                    if first_user is None:
                        first_user = obj
                    last_msg = obj
                    user_count += 1

            if first_user:
                ts = first_user.get("timestamp", "")[:10]
                if ts in target_dates:
                    cwd = first_user.get("cwd", "")
                    proj = cwd.split("/")[-1] if cwd else ""
                    if project_filter is None or project_filter in cwd:
                        content = first_user.get("message", {}).get("content", "")
                        if isinstance(content, list):
                            content = str(content[0].get("text", ""))[:100] if content else ""
                        elif isinstance(content, str):
                            content = content[:100]
                        results.append({
                            "jsonl_path": jsonl_path,
                            "sessionId": first_user.get("sessionId"),
                            "date": ts,
                            "created": first_user.get("timestamp"),
                            "modified": last_msg.get("timestamp") if last_msg else None,
                            "cwd": cwd,
                            "project": proj,
                            "gitBranch": first_user.get("gitBranch", ""),
                            "slug": first_user.get("slug", ""),
                            "firstPrompt": content,
                            "messageCount": user_count
                        })
    except:
        continue

results.sort(key=lambda x: x["created"])
print(json.dumps(results, ensure_ascii=False, indent=2))
```

#### 방법 2: sessions-index.json 보강 (인덱스에 summary가 있는 경우)

인덱스에 해당 세션의 `summary` 필드가 있으면 세션 요약 제목으로 활용한다. 인덱스에 없는 세션은 JSONL의 `slug`를 제목 대체로 사용한다.

### Phase 3: 세션 내용 분석 (핵심 파싱)

필터링된 각 세션에 대해:

1. **기본 메타데이터** (Phase 2에서 수집됨):
   - `sessionId` → 세션 식별자
   - `firstPrompt` → 첫 사용자 요청
   - `messageCount` → 사용자 메시지 수
   - `created`/`modified` → 시작/종료 시각, 소요 시간 계산
   - `gitBranch` → 작업 브랜치
   - `cwd`/`project` → 프로젝트 경로/이름
   - `summary` (인덱스) 또는 `slug` (JSONL) → 세션 제목

2. **JSONL 심화 파싱** (핵심 요청 추출):
   - 세션 JSONL에서 `type: "user"` 메시지의 `content`를 수집
   - IDE/시스템 메시지 제외: `<local-command-caveat>`, `<ide_selection>`, `<command-message>` 로 시작하는 것 필터링
   - `content`가 list 타입인 경우 첫 번째 `text` 항목 추출
   - 각 메시지 200자 제한으로 수집

```python
import json

def extract_user_prompts(jsonl_path):
    prompts = []
    skip_prefixes = ["<local-command-caveat>", "<ide_selection>", "<ide_opened_file>",
                     "<command-message>", "Caveat:", "[{'type': 'tool_result'"]
    with open(jsonl_path) as f:
        for line in f:
            try:
                obj = json.loads(line)
                if obj.get("type") == "user" and not obj.get("isMeta"):
                    content = obj.get("message", {}).get("content", "")
                    if isinstance(content, list):
                        for item in content:
                            if isinstance(item, dict) and item.get("type") == "text":
                                content = item.get("text", "")
                                break
                        else:
                            continue
                    if isinstance(content, str) and content.strip():
                        text = content.strip()
                        if not any(text.startswith(p) for p in skip_prefixes):
                            prompts.append(text[:200])
            except:
                pass
    return prompts
```

3. **프로젝트별/브랜치별 그룹핑**:
   - `project` (cwd의 마지막 경로)를 프로젝트명으로 사용
   - 같은 프로젝트 + 같은 브랜치의 세션을 묶기

### Phase 4: Obsidian 노트 생성

1. **저장 경로 확인**: `agent-work/daily/` 폴더 존재 여부 확인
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

#### HH:MM - 세션 요약 제목
- **메시지 수**: N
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
| **Bash(python3)** | sessions-index.json 파싱, 날짜 필터링, JSONL 핵심 파싱 |
| **Bash(ls)** | Obsidian vault 폴더 존재 여부 확인 |
| **Bash(mkdir)** | 필요 시 하위 폴더 생성 |
| **Read** | JSONL 파일 부분 읽기 (보조) |
| **Write** | Obsidian 마크다운 노트 파일 생성 |
| **Glob** | 기존 노트 파일 검색 (관련 노트 링크용) |

## Boundaries

**Will:**
- Claude Code 세션 히스토리를 읽고 분석
- Obsidian vault `agent-work/daily/` 폴더에 마크다운 노트 생성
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
3. `agent-work/daily/` 폴더에 파일 저장 완료
4. 생성된 파일 경로와 통계 출력
