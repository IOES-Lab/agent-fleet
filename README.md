# IOES-Lab 에이전트 작업 환경

WWW-POSIM 작업 환경을 연구실 구성원이 각자 재현하기 위한 가이드다. macOS 조율 호스트 한 대에서 Hermes가 Codex와 Claude Code를 워커로 실행한다. 데스크톱과 iPhone은 같은 워커를 볼 수 있다. 개인 운영 환경의 복제본이 아니라, 각자 계정과 장비로 시작하는 설정 예제다.

| 구성 | 역할 |
|---|---|
| Herdr TUI (`herdr`) | 데스크톱에서 프로젝트별 탭과 pane 관리 |
| herdr-core (`hc`) | 로컬·원격 워커 실행, 상태와 승인 요청 유지 |
| Herdr 앱 (`herdr-app`, iPhone Herdr) | 같은 core의 작업 화면과 워커 제어 |
| Hermes + Hermex | 작업을 배정하는 Hermes 대화를 터미널과 iPhone에서 공유(선택) |
| Fleet | 워커 등록, 워크스페이스 연결, 탭 배치 동기화 |
| Tailscale | 승인된 장비 간 사설 연결. SSH와 선택적 Hermes HTTPS 경로 |
| pstack | Codex·Claude Code의 개발 워크플로 플러그인(선택) |

## 1. 조율 Mac과 워커 설치

- 조율 호스트에 [Herdr TUI](https://github.com/herdrdev/herdr), [Herdr 데스크톱 앱](https://github.com/herdrdev/herdr-app), [herdr-core](https://github.com/herdrdev/herdr-core), [Hermes Agent](https://hermes-agent.nousresearch.com/docs/), Git과 Python 3.11 이상을 설치한다. Fleet 조율 호스트는 macOS 기준이다. Linux·Windows는 원격 워커 또는 데스크톱 클라이언트로 연결할 수 있다.
- 코드를 실행할 각 호스트에 [Codex CLI](https://developers.openai.com/codex/cli/)와 [Claude Code](https://code.claude.com/docs/en/setup)를 설치한다. `codex login`, Claude의 `/login`으로 본인의 계정에 로그인하고, Hermes는 조율 Mac에서 `hermes setup`으로 별도 설정한다. 경로가 안 잡히면 각 워커의 core가 사용하는 PATH를 확인하거나 Fleet 설정에 해당 호스트의 절대 실행 경로를 지정한다.
- `herdr`를 열고, `hc`가 필요하면 `hc server start`로 core를 시작한다. 이미 실행 중이면 재시작하지 않는다. `herdr status server`, `hc server status`로 확인한다.

```sh
git clone https://github.com/IOES-Lab/agent-fleet.git
cd agent-fleet
mkdir -p ~/.local/bin ~/.config/fleet
install -m 755 fleet/fleet ~/.local/bin/fleet
export PATH="$HOME/.local/bin:$PATH"
# 기존 설정을 덮어쓰지 않는다.
test -e ~/.config/fleet/config.json || cp templates/fleet.config.json.example ~/.config/fleet/config.json
fleet up
fleet status
```

셸 시작 파일에도 `~/.local/bin`을 PATH에 추가한다. 예제의 초기 모드는 `terminal`이다. Herdr 앱으로 워커를 쓰려면 Hermex나 Gateway 공유 모드를 먼저 설정할 필요는 없다.

## 2. Tailscale과 원격 접속

1. 조율 Mac, 워커, iPhone을 [Tailscale](https://tailscale.com/kb/)에 등록한다. 본인 장비 또는 연구실 관리자가 허용한 장비만 등록하고, 필요한 쌍의 연결만 승인한다. `tailscale status` 또는 앱에서 연결 상태를 확인한다.
2. SSH로 접근할 워커에 운영체제의 SSH 서버를 설정한다. 예제 `lab-worker`는 **본인의** SSH 별칭으로 바꾼다. MagicDNS 이름 또는 승인된 사설 주소를 사용하고, 최초 접속 전에 호스트 키 지문을 워커에서 확인한다. 키는 각자 발급하고 타인의 키나 인증 파일을 복사하지 않는다.
3. 조율 Mac에서 워커를 등록한다. iPhone Herdr의 연결 설정에서는 워커가 아니라 **조율 Mac**을 추가한다. 앱의 SSH/원격 호스트 추가 기능에서 조율 Mac의 tailnet 주소와 본인 SSH 계정을 지정한다. 다른 데스크톱에서도 Herdr 앱의 Settings → Machines에서 같은 Mac을 추가한다. CLI로 원격 TUI를 보려면 `herdr --remote <조율-Mac-SSH-별칭>`을 참고한다.

```sh
ssh lab-worker
# 위 접속을 종료한 다음 조율 Mac에서 실행
hc machine add lab-worker --name lab-worker
fleet machines
hc exec --on lab-worker git --version
```

SSH 연결 성공은 에이전트 로그인이 된 상태와 다르다. 워커 화면에 로그인 또는 신뢰 확인이 나오면 본인이 그 화면에서 승인한다. Windows에서 SSH 연결만 되고 core에 연결하지 못하면 해당 사용자로 로그인한 데스크톱에서 `hc server status`를 확인한다.

## 3. 사용자별 설정과 pstack

- Fleet: [설정 예제](templates/fleet.config.json.example)의 `machines` 아래에 `hc machine ls`에 보이는 이름을 둔다. 각 명령은 **인자 배열**이다. 호스트마다 실행 파일과 고정 플래그를 지정하고, 실험용 모델·추론 강도는 `fleet spawn` 호출의 `--agent-arg=...`로 추가한다. 자기 계정에서 사용 가능한 모델인지 워커 화면에서 확인한다. 인자에 토큰을 넣지 않는다.
- Codex: `CODEX_HOME`(기본 `~/.codex`)마다 관리한다. `templates/config.toml`은 개인 모델이나 공급자 대신 pstack 활성화만 예시로 포함한다. `settings.py preview/apply`는 기존 값을 우선하는 병합을 수행한다.
- Claude Code: `~/.claude/settings.json`이나 프로젝트 로컬 설정에서 관리한다. [안전한 기본 권한 예제](templates/claude.settings.json.example)는 직접 필요한 키만 병합한다. 조직 정책과 기존 설정을 유지한다. 공용 저장소에 개인 MCP, 환경변수, 글로벌 권한 우회 설정을 올리지 않는다.

Codex에서 pstack을 쓰려면 해당 프로필/호스트에서 실행한다. Windows에서 `python3` 대신 `py -3`을 사용할 수 있다.

```sh
python3 bootstrap.py plan
python3 bootstrap.py apply
python3 settings.py preview
python3 settings.py apply
python3 bootstrap.py verify
```

Codex 설치 스크립트는 [pstack-claude](https://github.com/michael-denyer/pstack-claude)의 `0.9.158` / `1ab6b82cbacb04897094e1a3870357882e1e616d`를 검증한다. 새 세션에서 `$poteto-mode`를 선택한다. Claude Code에서는 별도로 `/plugin marketplace add michael-denyer/pstack-claude`, `/plugin install pstack@pstack-claude`를 실행한 뒤 새 세션에서 `/poteto-mode`를 확인한다. Claude 쪽 명령은 Codex 스크립트와 달리 같은 커밋을 고정하지 않는다. 외부 플러그인은 설치 전에 배포 소스와 훅을 검토한다.

## 4. WWW-POSIM 워크스페이스와 첫 작업

```sh
mkdir -p ~/workspaces/www-posim
test -e ~/workspaces/www-posim/AGENTS.md || cp templates/www-posim.AGENTS.md ~/workspaces/www-posim/AGENTS.md
fleet workspace --cwd "$HOME/workspaces/www-posim" www-posim
fleet spawn --workspace www-posim --name probe-codex local codex '도구를 쓰지 말고 FLEET-OK만 답하세요.'
fleet spawn --workspace www-posim --name probe-claude local claude '도구를 쓰지 말고 FLEET-OK만 답하세요.'
fleet wait probe-codex
fleet read probe-codex --lines 30
fleet wait probe-claude
fleet read probe-claude --lines 30
fleet ls
```

위 경로는 Hermes의 로컬 작업 폴더다. 실제 개발은 권한을 받은 [`IOES-Lab/WWW-POSIM`](https://github.com/IOES-Lab/WWW-POSIM) 체크아웃에서 진행한다. 워커 호스트에 저장소를 준비하고 `hc exec --on lab-worker --cwd /경로/WWW-POSIM git status --short --branch` 및 `git rev-parse HEAD`로 확인한 뒤, 원격 워커는 `fleet spawn --workspace www-posim --cwd /경로/WWW-POSIM ... lab-worker codex ...` 형태로 실행한다. 실제 명령에서는 `...` 대신 이름과 작업을 넣는다. 워크스페이스 지침에는 실제 경로를 로컬로만 기록한다.

데스크톱에서 두 응답을 읽고 iPhone Herdr에서도 같은 공간과 두 워커를 확인한다. 권한 프롬프트를 만났다면 폰에서 해당 워커를 선택해 직접 승인하고, 데스크톱에서 해제 여부를 확인한다. 이 테스트는 연결과 응답 검증이며 프로젝트 빌드 검증은 아니다.

| 명령 | 동작 |
|---|---|
| `fleet status`, `fleet machines`, `fleet ls` | 조율자, 실행 호스트, 실제 워커 목록 |
| `fleet spawn --name review lab-worker claude '작업 내용'` | 등록된 호스트에서 대화형 워커 시작 |
| `fleet wait any`, `fleet read review --lines 80` | 상태 변화 대기, 실제 화면 확인 |
| `fleet send review '다음 작업'` | 워커에 후속 작업 전달. 승인 우회에는 쓰지 않는다 |
| `fleet interrupt review`, `fleet kill review` | 현재 턴 중단 / 작업 확인 후 워커 종료 |
| `fleet here codex`, `fleet here claude`, `fleet hermes` | 현재 Herdr pane에서 앱과 연결된 대화형 세션 열기 |

직접 실행한 `codex`나 `claude`가 앱에 없으면 중복 실행하기 전에 기존 작업을 확인한다. `fleet ls`의 워커와 `hc ls`의 viewer는 다른 객체다. 한 체크아웃에는 한 명만 쓰게 하고 리뷰 워커는 별도 체크아웃이나 읽기 전용으로 둔다.

## 5. 선택: Hermes 대화도 Hermex에서 열기

Herdr iPhone 앱은 워커 터미널용이고, [Hermex](https://hermexapp.com/)는 Hermes 대화용이다. 두 앱의 로그인은 다르다. 기존 TUI가 있는 환경을 무중단으로 덮어쓰는 설정은 제공하지 않는다.

- Gateway Webapp을 쓰는 경우 공식 문서에 따라 Gateway를 설치하고, `hermes webapp --build-only`로 번들을 준비한다. `hermes config set`으로 `webapp.host=127.0.0.1`, `webapp.port=9119`, `webapp.enabled=true`, `webapp.public_url`을 설정한다. `webapp.public_url`은 Tailscale Serve의 실제 `https://…` 주소다. 이미 독립형 Dashboard가 해당 포트를 쓰면 먼저 `hermes gateway migrate --backends --apply --dry-run`을 실행하고, 별도 전환 시간에 처리한다.
- Hermes에서 사용자 로그인을 구성한다. `dashboard.basic_auth`의 사용자 이름과 비밀번호 해시 또는 사용 중인 인증 제공자를 설치별로 설정한다. 문서에 맞춰 `HERMES_DASHBOARD_SESSION_TOKEN=file:<절대경로>`를 Hermes의 로컬 `.env`에 설정하고, 같은 토큰 파일을 Fleet `dashboard.token_file`에 지정한다. 토큰 파일은 충분히 긴 난수로 만들고 권한 `0600`을 적용한다. 토큰은 Fleet용이며 iPhone 사용자의 비밀번호가 아니다. Gateway가 직접 9119를 서비스할 때만 `dashboard.served_by`를 `gateway`로 설정한다. 커스텀 프로필의 `dashboard.hermes_home`과 Gateway 프로필은 일치해야 한다.
- [Tailscale Serve](https://tailscale.com/kb/1312/serve)로 tailnet 내부에만 프록시한다. 빈 장비에서의 예는 `tailscale serve --bg http://127.0.0.1:9119`이며 기존 Serve 구성이 있다면 먼저 충돌을 확인한다. Funnel이나 공인 포트 개방은 필요 없다. `tailscale serve status`로 실제 주소를 확인한다.
- Gateway를 계획된 시점에 시작한 뒤 `hermes webapp --status`, `hermes gateway ensure --json --timeout 12`, `fleet hermex status`로 확인한다. `fleet hermex on`으로 공유 모드를 켜고 Hermex에 Serve 주소와 본인 계정을 입력한다. iPhone에서 기존 Hermes 대화에 메시지를 보내 TUI에서 같은 응답을 보는지 확인한다. 401이면 같은 주소를 Safari에서 열어 자동완성 없이 로그인해 본다. 연결이나 토큰 승인 성공만으로 iPhone 로그인까지 검증되지는 않는다.

Fleet이 관리하는 독립형 Dashboard(`served_by=dashboard`)에서는 `fleet hermex on`이 백엔드를 재시작할 수 있고 durable admission은 제공되지 않는다. Gateway 모드에서도 서비스를 바꾸기 전에는 진행 중인 턴과 워커에 대한 영향을 검토한다. 기존 배치를 이전할 때는 설정·세션을 비공개로 백업하고, 되돌릴 경우 Gateway가 포트를 반환한 뒤 독립형 Dashboard를 복원한다.

## 6. 탭 배치 동기화

```sh
fleet layout sync --workspace www-posim --dry-run
fleet layout sync --workspace www-posim --apply
fleet layout watch --workspace www-posim
# 별도 터미널에서 상태만 읽기
fleet layout watch --workspace www-posim --once
```

수동 sync는 TUI → 앱이다. 양방향 watch는 두 배치가 처음 일치하면 기준을 저장하고, 한쪽에서 탭 이름·순서·pane 위치/방향/비율을 바꾸면 반대편에 반영한다. 양쪽의 변경이 다르거나 pane 목록이 다르면 정지하므로 어느 배치가 맞는지 먼저 정한다. 자동 전송 중에는 동시에 편집하지 않는다. TUI에 여러 이동을 한 번에 쓰는 트랜잭션이 없어 전송 중 충돌 시 일부 이동이 남을 수 있다. 확대·포커스·픽셀 수·워커 생성/종료는 동기화하지 않는다. 조율 Mac의 일반 로그인 세션에서 항상 실행하려면 [launchd 예제](fleet/ai.fleet.layout-sync.plist.example)의 `__HOME__`을 바꾸고 수동 watcher를 먼저 종료한 뒤 `~/Library/LaunchAgents/`에 `.plist`로 설치한다.

## 검증과 보안 범위

TUI에서 기존 Fleet pane을 다른 워크스페이스로 옮기면 앱 viewer는 원래 공간에 남을 수 있다. 이때 `fleet layout sync --workspace www-posim --adopt-viewers --dry-run`으로 이동 대상을 확인하고, TUI 배치를 유지하려면 `--dry-run` 대신 `--apply`를 사용한다. 일대일로 식별된 단독 viewer 탭만 옮기며 워커의 부모나 실행 위치는 바꾸지 않는다. 평소에는 새 워커에 `fleet spawn --workspace www-posim`을 사용한다.

```sh
python3 -m unittest discover -s fleet -p 'test_*.py'
fleet --help
```

배포물에는 Fleet 소스, 예제와 검증 코드만 포함한다. 개인 설정 원본, 키, 토큰, SSH/Tailscale 장비 목록, 세션 ID, 기존 대화, 로그와 백업은 포함하지 않는다. 본인 장비의 인증 및 iPhone 접근은 위 절차로 별도 검증한다. 이 가이드는 공개되어 있지만 비공개 프로젝트나 연구실 장비에 대한 접근 권한은 별도로 받아야 한다.
