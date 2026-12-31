<h1 align="center">claude-obsidian-log</h1>

<p align="center">
  Claude Code와 Hermes에서 하루 동안 나눈 대화를<br>
  다음 날 아침에 읽을 <b>Obsidian 노트 한 장</b>으로 정리하는 슬래시 커맨드
</p>

<p align="center">
  <img alt="Claude Code 슬래시 커맨드" src="https://img.shields.io/badge/Claude_Code-slash_command-0b7a75?style=flat-square">
  <img alt="Obsidian 마크다운 노트" src="https://img.shields.io/badge/Obsidian-markdown-0b7a75?style=flat-square">
  <img alt="Python 3.9 이상, 외부 패키지 없음" src="https://img.shields.io/badge/Python-3.9+_·_no_dependencies-0b7a75?style=flat-square">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/note-dark.png">
    <img alt="일별 로그 예시. 맨 위에 한눈에 요약이 있고 할 일, 한 일, 접힌 기록 근거가 이어진다" src=".github/assets/note-light.png" width="860">
  </picture>
  <br>
  <sub>일별 로그 예시 (내용은 가상입니다)</sub>
</p>

## 이런 점이 다릅니다

- **작업 단위로 묶습니다.** 세션을 시간순으로 늘어놓지 않고, 여러 대화에서 한 같은 일을 하나로 합칩니다.
- **할 일이 위에 있습니다.** 기한이 있는 것, 내가 정할 것, 이어서 할 것으로 나눠 한 번만 적습니다.
- **말한 날짜로 셉니다.** 며칠째 이어 쓰는 대화도 그날 말한 만큼 그날 로그에 들어갑니다.
- **내린 결정이 남습니다.** 질문 창에서 고른 답까지 모아 "정한 것"으로 적습니다.

## 설치

`VAULT`에 자신의 Obsidian 볼트 경로를 넣고 실행합니다.

```bash
VAULT="$HOME/Documents/My Vault"

git clone https://github.com/backend-hanwook/claude-obsidian-log.git
cd claude-obsidian-log
mkdir -p ~/.claude/commands ~/.claude/scripts "$VAULT/agent-work/daily" "$VAULT/agent-work/weekly"
cp commands/obsidian-log.md ~/.claude/commands/
cp scripts/obsidian-log-collect.py ~/.claude/scripts/

# 커맨드에 적힌 볼트 경로를 내 경로로 바꾼다
VAULT="$VAULT" perl -pi -e 's|/Users/kimhanwook/Documents/Obsidian Value|$ENV{VAULT}|g' ~/.claude/commands/obsidian-log.md
```

> [!NOTE]
> Hermes는 선택 사항입니다. 설치되어 있지 않으면 Claude Code 대화만 정리하고, 노트 아래쪽에 Hermes 기록을 찾지 못했다고 적습니다.

## 사용법

Claude Code에서 실행합니다.

| 명령 | 정리하는 범위 |
|---|---|
| `/obsidian-log` | 어제 |
| `/obsidian-log --date 2026-03-12` | 특정 날짜 |
| `/obsidian-log --range 2026-03-09 2026-03-12` | 날짜 범위 |
| `/obsidian-log --week` | 이번 주 (주간 요약) |
| `/obsidian-log --project my-app` | 경로나 제목에 `my-app`이 든 대화만 |

노트는 볼트 안에 저장됩니다.

```
agent-work/
├── daily/    2026-03-12 (Claude 작업 로그).md
└── weekly/   2026-W11 주간 Claude 요약.md
```

## 동작 방식

1. **수집**: [`obsidian-log-collect.py`](scripts/obsidian-log-collect.py)가 `~/.claude/projects`의 세션 파일과 `~/.hermes/state.db`를 읽어, 해당 날짜의 발화와 답변을 JSON으로 모읍니다. 시스템 메시지와 서브에이전트 대화는 뺍니다.
2. **정리**: Claude가 [`obsidian-log.md`](commands/obsidian-log.md)의 규칙에 따라 작업별로 묶고 요약합니다.
3. **저장**: 볼트에 마크다운 파일을 만듭니다. 같은 이름의 노트가 있으면 덮어쓰기 전에 묻습니다.

## 개인 정보

- 대화 기록은 읽기만 하고 고치지 않습니다.
- 수집한 내용은 `~/.claude/cache/obsidian-log.json`에 본인만 읽을 수 있는 권한으로 저장하고, 다음 실행 때 덮어씁니다.
- 비밀번호·API 키·토큰처럼 보이는 문자열은 수집할 때 `***`로 가립니다. 모든 형식을 잡지는 못하므로, 볼트를 공개 저장소에 올린다면 노트를 한 번 확인하세요.
- 요약은 Claude가 합니다. 수집한 발화와 답변 일부가 Claude Code를 통해 모델에 전달되며, Hermes 대화도 포함됩니다.

## 내 환경에 맞추기

| 바꿀 것 | 위치 |
|---|---|
| 노트 양식과 작성 규칙 | `commands/obsidian-log.md`의 "노트 양식" |
| 저장 폴더와 파일 이름 | `commands/obsidian-log.md`의 "설정"과 "Phase 4" |
| 시간대 (기본 한국 시간) | `scripts/obsidian-log-collect.py`의 `KST` |
| 모을 발화·답변 길이 | 같은 파일의 `PROMPT_LEN`, `REPLY_LEN`, `TURN_REPLY_LEN` |
