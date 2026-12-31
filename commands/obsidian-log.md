---
description: "Claude Code·Hermes 작업 대화를 Obsidian 노트로 요약 정리"
allowed-tools: Bash(python3:*), Bash(ls:*), Bash(mkdir:*), Read, Write, Glob
---

# /obsidian-log - Claude Code·Hermes 작업 로그를 Obsidian에 기록

> Claude Code와 Hermes의 대화 기록을 분석하여 Obsidian 노트로 자동 정리합니다.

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
- **수집 스크립트**: `~/.claude/scripts/obsidian-log-collect.py` (읽기 전용)
- **대화 데이터**: Claude Code `~/.claude/projects/*/*.jsonl`, Hermes `~/.hermes/state.db`
- **타임존**: 모든 날짜/시각은 KST(UTC+9). 변환은 스크립트가 한다

## Behavioral Flow

### Phase 1: 인자 파싱 및 대상 날짜 결정

**대상 날짜는 KST 기준으로 결정한다.**

1. 사용자 입력에서 옵션 파싱:
   - 인자 없음 → 어제 날짜
   - `--date YYYY-MM-DD` → 특정 날짜
   - `--range YYYY-MM-DD YYYY-MM-DD` → 날짜 범위
   - `--week` → 이번 주 월~일
   - `--project 프로젝트명` → 작업 경로나 제목에 해당 문자열이 든 세션만 필터

### Phase 2: 세션 데이터 수집

수집은 스크립트로만 한다. 인라인 파이썬을 새로 짜거나 JSONL·DB를 직접 열지 않는다.

```bash
python3 ~/.claude/scripts/obsidian-log-collect.py 2026-12-30 --out ~/.claude/cache/obsidian-log.json
python3 ~/.claude/scripts/obsidian-log-collect.py 2026-12-25 2026-12-27 --out ~/.claude/cache/obsidian-log.json   # 범위
```

`--project <글자>`를 붙이면 경로나 제목으로 거른다. 화면에는 세션 목록만 나오므로, 이어서 Read로 `--out` 파일을 **끝까지** 읽는다(길면 나눠 읽는다).

스크립트가 이미 처리하는 것:
- **날짜는 발화 기준이다.** 며칠에 걸쳐 이어 쓰는 대화도 그날 말한 만큼 그날 항목으로 나온다.
- Hermes의 압축 요약·완료 알림·되돌린 발화·중복 저장과, Claude Code의 tool_result·시스템 태그·서브에이전트를 뺀다.
- Hermes 서브에이전트와 예약 실행(cron) 세션을 뺀다.

실행이 실패하거나 `warnings`가 비어 있지 않으면 노트에 그 내용을 적는다. 한쪽을 읽지 못했는데 "작업 없음"으로 쓰지 않는다.

### Phase 3: 세션 내용 분석

세션 항목의 필드:

| 필드 | 뜻 |
|---|---|
| `tool` | `Claude Code` 또는 `Hermes` |
| `role` | `user` 사용자가 직접 한 대화 / `worker` Hermes 리드가 지시서로 맡긴 작업자 / `auto` 모델 확인·아침 브리핑 |
| `title` | 세션 제목. 영어면 한국어로 고쳐 쓰고, 없으면 발화로 만든다 |
| `promptCount` | 그날의 사용자 발화 수 |
| `turns` | 발화 목록. `at` 시각, `prompt` 발화(1000자), `choices` 질문 창에서 고른 답(있을 때만), `reply` 그 발화에 대한 마지막 답변(300자, 그날의 마지막 것만 900자). `reply`가 어디까지 끝났는지 보는 근거 |
| `startKST`, `endKST` | 그날 첫 발화와 마지막 발화 시각. 작업 시간이 아니다 |
| `continued` | 전날 이전에 시작해 이어진 대화 |
| `cwd`, `project`, `gitBranch` | 작업 위치 |

1. **제외**: `auto`는 노트에 쓰지 않는다. `auto`만 있는 날은 세션이 없는 날로 본다.
2. **작업자 묶기**: `worker` 세션은 따로 늘어놓지 않고, 그 일을 맡긴 Hermes 대화와 한 작업으로 묶는다. 맡긴 대화를 찾지 못하면 그 프로젝트의 작업으로 쓴다.
3. **결과 확인**: 완료 여부는 `reply`로 판단한다. 한 대화에 주제가 여럿이면 주제마다 마지막 `reply`를 본다. 부족하면 그 작업의 `agent-work/team/tasks/<slug>/STATE.md`를 읽는다. 발화만 보고 끝났다고 쓰지 않는다.
4. **적지 않는 것**: 비밀번호·키·토큰, 소득·자산 같은 개인 수치. 이 볼트는 GitHub에 백업된다.
5. **작은 대화**: 발화가 1~2개이고 단순 확인이면 한 줄로만 쓴다.

6. **프로젝트별/브랜치별 그룹핑**:
   - `project` (cwd의 마지막 경로)를 프로젝트명으로 사용. Hermes 대화는 폴더가 넓게 잡혀 있을 수 있으므로 제목과 발화로 정한다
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
# YYYY-MM-DD 작업 로그

## 개요
- **총 세션**: N개 (Hermes N, Claude Code N)
- **프로젝트**: project1, project2
- **시간대**: HH:MM ~ HH:MM (KST)

---

## 프로젝트명

### 🔀 `branch-name`

#### HH:MM - 세션 요약 제목 (한국어)
- **요청 수**: N
- **시각**: HH:MM ~ HH:MM (Hermes 또는 Claude Code)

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
| **Bash(python3)** | 수집 스크립트 실행 |
| **Bash(ls)** | Obsidian vault 폴더 존재 여부 확인 |
| **Bash(mkdir)** | 필요 시 하위 폴더 생성 |
| **Read** | 수집 결과 JSON, 팀 작업 상태 문서, 기존 노트 확인 |
| **Write** | Obsidian 마크다운 노트 파일 생성 |
| **Glob** | 기존 노트 파일 검색 (관련 노트 링크용) |

## Boundaries

**Will:**
- Claude Code와 Hermes 대화 기록을 읽고 분석
- Obsidian vault `agent-work/daily/` 폴더에 일별 로그, `agent-work/weekly/` 폴더에 주간 요약 노트 생성
- 한국어와 영어 혼합 사용 (사용자 스타일)
- 프로젝트/브랜치별 그룹핑 요약

**Will Not:**
- 기존 Obsidian 노트 수정
- 세션 JSONL 파일·Hermes DB 수정/삭제
- Git 명령어 실행 (커밋, 푸시 등)
- 외부 API 호출
- `.obsidian/` 설정 파일 수정
- 코드 변경

**Output**: Obsidian vault에 마크다운 노트 파일 생성

**Completion Criteria**:
1. 대상 날짜의 모든 세션이 분석됨
2. 프로젝트/브랜치별로 그룹핑된 노트 생성됨
3. `agent-work/daily/`(일별) 또는 `agent-work/weekly/`(주간) 폴더에 파일 저장 완료
4. 생성된 파일 경로와 통계 출력
