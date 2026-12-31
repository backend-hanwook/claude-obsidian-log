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
3. **결과 확인**: 완료 여부는 `reply`로 판단한다. 한 대화에 주제가 여럿이면 주제마다 마지막 `reply`를 본다. 부족하면 그 작업의 `agent-work/team/tasks/<slug>/STATE.md`를 읽는다. 발화만 보고 끝났다고 쓰지 않는다. 상태 문서는 나중에 고쳐지고 날짜가 틀리기도 하므로, 대상 날짜의 발화나 `choices`에 없는 결정은 `정한 것`에 쓰지 않는다.
4. **적지 않는 것**: 비밀번호·키·토큰, 소득·자산 같은 개인 수치. 이 볼트는 GitHub에 백업된다.
5. **작업 단위로 묶기**: 세션이 아니라 작업으로 정리한다. 같은 일을 여러 대화에서 했으면 하나로 합치고, 한 대화에서 다른 일을 했으면 나눈다. Hermes 대화는 폴더가 넓게 잡혀 있으므로 `project`가 아니라 제목과 발화로 어떤 일인지 정한다.
6. **작은 일**: 발화 1~2개의 단순 확인은 `그 밖에`에 한 줄로 쓴다. 남길 결과가 없으면 `기록 근거` 표에만 둔다.

### Phase 4: Obsidian 노트 생성

1. **저장 경로 확인**: 일별 로그는 `/Users/kimhanwook/Documents/Obsidian Value/agent-work/daily/`, 주간 요약(`--week` 또는 주간 범위)은 `/Users/kimhanwook/Documents/Obsidian Value/agent-work/weekly/` 폴더 존재 여부 확인
   - **반드시 이 절대경로에 쓴다.** 현재 작업 디렉토리가 Orca 워크트리(`~/orca/workspaces/...`)여도 그쪽에 쓰면 안 된다. 워크트리는 실행 후 삭제되므로 노트가 사라진다.
2. **파일명 결정**: `YYYY-MM-DD (Claude 작업 로그).md`
3. **기존 파일 확인**: 같은 이름의 파일이 있으면 사용자에게 덮어쓸지 물어보기
4. **노트 내용 생성**: 아래 양식에 따라 작성
5. **Write 도구로 파일 저장**

### Phase 5: 검증 및 안내

1. 생성된 파일 경로 출력
2. 대화 수와 작업 수 출력
3. Obsidian에서 확인하도록 안내

## 노트 양식

독자는 다음 날 아침의 사용자다. 위쪽만 읽어도 무엇이 끝났고 무엇을 해야 하는지 알 수 있어야 한다.

### 일별 로그

````markdown
# YYYY-MM-DD (월) 작업 로그

> [!summary] 한눈에
> - **결론 한 문장.** 필요하면 덧붙이는 한 문장.

## 할 일

**기한 있음**
- [ ] **MM-DD** 할 일

**내가 정할 것**
- [ ] 작업 이름: 정해야 할 것

**이어서 할 것**
- [ ] 작업 이름: 다음 행동

## 한 일

### 작업 이름
무엇을 했고 어떻게 됐는지 한두 문장.
- **정한 것:** 사용자가 내린 결정
- 알아 둘 사실이나 남은 문제
- 문서: [[agent-work/…/파일|보이는 이름]]

### 그 밖에
- 작은 일 한 줄

> [!info]- 기록 근거: 대화 N개 (Hermes N, Claude Code N)
> | 시각 | 도구 | 대화 | 발화 |
> |---|---|---|---|
> | HH:MM ~ HH:MM | Hermes | 대화 제목 | N |
>
> 수치와 판정은 대화와 보고서에 적힌 값이며 이 로그를 쓰면서 다시 확인하지 않았다.
````

작성 규칙:
- **분량**: `기록 근거`와 Jira 칸을 뺀 본문은 50줄 안팎으로 쓴다. 넘으면 자세한 수치와 과정부터 뺀다. 자세한 내용은 링크한 문서에 있다.
- **한눈에**: 최대 3줄. 결과가 큰 순서로 쓰고, 세션 수나 집계 방법은 쓰지 않는다.
- **할 일**: 노트에서 할 일은 여기 한 번만 쓴다. 한 항목에 한 가지, 한 줄로 쓴다. 대화에서 실제로 남은 일만 쓰고 새로 지어내지 않는다. 직전 노트의 `기한 있음` 항목은 기한이 지나지 않았고 끝났다는 기록이 없으면 옮겨 온다.
- **한 일**: 중요한 작업부터 쓴다. 작업마다 목록은 문서 링크를 포함해 3개까지, 한 항목은 한 문장으로 쓴다. 결정이 여럿이면 `정한 것` 한 항목에 모은다. 나중에 다시 찾을 사실만 남긴다. 요청 수, 소요 시간, 커밋 해시, 지시서 파일명은 쓰지 않는다. 끝나지 않았거나 확인하지 못한 것은 그렇다고 쓴다.
- **기록 근거**: 접힌 칸(`]-`) 하나로 맨 아래에 둔다. 같은 작업의 작업자 세션은 한 줄로 묶는다. 수집 `warnings`와 확인하지 못한 것은 표 아래에 쓴다. 다른 곳에는 집계 설명을 쓰지 않는다.
- 요일은 `(월)`처럼 한 글자로 쓴다. 내용이 없는 소제목은 뺀다. 구분선(`---`)은 쓰지 않는다.
- 문장은 짧은 `-다`체로 쓴다. `A7`, `C2` 같은 문서 안 번호는 풀어 쓴다.
- 볼트 안 문서는 볼트 루트부터의 전체 경로로 링크한다(같은 이름의 파일이 있어도 열리도록). 볼트 밖 파일은 백틱 경로로 쓴다. 표 안에는 링크를 넣지 않는다.
- 여러 날을 묶은 노트는 제목을 `# YYYY-MM-DD (금) ~ MM-DD (일) 작업 로그`로 하고, 작업 이름 뒤와 `시각` 칸에 날짜를 붙인다.

### 주간 요약 (`--week` 또는 주간 범위)

````markdown
# YYYY WXX 주간 요약 (MM-DD ~ MM-DD)

> [!summary] 한눈에
> - **이번 주의 결론 한 문장.** (최대 4줄)

## 다음 주 할 일
(일별 로그의 `할 일`과 같은 세 묶음. 주중에 끝난 것은 뺀다)

## 이번 주에 한 일

### 작업 이름
주말 기준으로 어디까지 갔는지 한두 문장. 날짜별 과정은 쓰지 않는다.
- **정한 것:** 사용자가 내린 결정

> [!info]- 날짜별 기록: 작업일 N일, 대화 N개 (Hermes N, Claude Code N)
> | 날짜 | 한 일 |
> |---|---|
> | MM-DD (월) | 작업 이름, 작업 이름 |
````

작성 규칙은 일별 로그와 같다. 여러 날 이어진 대화는 하나로 센다. 그 주의 일별 노트가 있으면 함께 읽어, 이미 끝난 할 일을 남기지 않는다.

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
- 작업 단위로 묶어 요약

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
2. 작업 단위로 묶고 위 양식을 지킨 노트 생성됨
3. `agent-work/daily/`(일별) 또는 `agent-work/weekly/`(주간) 폴더에 파일 저장 완료
4. 생성된 파일 경로와 통계 출력
