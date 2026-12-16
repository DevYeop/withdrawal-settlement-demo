# 탈퇴 후 정산

디지털 상품 판매자가 회원 탈퇴 후에도 이미 발생한 미정산 내역을 조회하고 지급을 요청하는 로컬 실습입니다. 운영자는 회원 상태와 무관하게 판매자별 미정산액과 요청액을 확인합니다.

[HTML 시연 책자](https://devyeop.github.io/withdrawal-settlement-demo/)에서 흐름도와 실제 화면을 케이스별로 넘겨 볼 수 있습니다. 복제한 저장소에서는 `docs/index.html`을 브라우저로 열면 됩니다.

[Visual Explainer 기획안](https://devyeop.github.io/withdrawal-settlement-demo/settlement-overview.html)에서는 인증 분기, 계정 복구, 관리자 집계를 한 페이지에서 비교합니다. 수정할 때는 `docs/settlement-overview.src.html`을 편집하고, 설치된 Visual Explainer의 `kit/render.mjs`에 이 파일 경로를 전달합니다.

[사용자 스토리맵](https://devyeop.github.io/withdrawal-settlement-demo/user-story-map.html)에서 사용자 행동과 기능을 현재 구현, 후속 검토, 실서비스 범위로 나눠 볼 수 있습니다. 카드를 더블클릭해 편집하거나 드래그해 옮기면 이 브라우저에 저장됩니다. **Export**로 JSON을 내려받을 수 있습니다.

## 실행

저장소를 복제한 뒤 해당 폴더를 Claude Code에서 열고 **“해줘”**라고 입력하면 `CLAUDE.md`와 프로젝트 스킬에 따라 로컬 시연을 준비합니다.

```sh
git clone https://github.com/DevYeop/withdrawal-settlement-demo.git
cd withdrawal-settlement-demo
```

Python 3.11에서 아래 명령을 이 프로젝트 폴더에서 실행합니다.

```powershell
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

macOS·Linux에서는 `./.venv/bin/python`을 사용합니다.

첫 실행 때 `demo.sqlite3`가 생성됩니다. 다시 시작해도 접수 내역이 남습니다. 초기 상태로 별도 실행하려면 `SETTLEMENT_DB` 환경변수에 새 SQLite 파일 경로를 지정합니다.

## 처음부터 들어 있는 거래

| 판매자 | 회원 상태 | 정산번호 | 정산 예정액 | 확인 경로 |
| --- | --- | --- | ---: | --- |
| 김활성 | 활성 | S-101 | 110,000원 | 회원 정산 · `active-01` / `Demo-2026!` |
| 이탈퇴 | 탈퇴 처리 완료 | S-102 | 29,000원 | 탈퇴 후 정산 · 이탈퇴 / `010-0000-0002` |
| 박파기 | 회원 프로필 파기 완료 | S-103 | 19,000원 | 탈퇴 후 정산 · 박파기 / `010-0000-0003` |
| 카카오 판매자 | 탈퇴 | S-104 | 42,000원 | 카카오 · `kakao-seller@example.com` |
| Google 판매자 | 탈퇴 | S-105 | 36,000원 | Google · `google-seller@example.com` |
| 이메일 미제공 판매자 | 탈퇴 | S-106 | 24,000원 | 카카오 · 이메일 이용 불가 · 운영팀 확인 요청 |

## 시연 순서

[로컬 앱을 엽니다](http://127.0.0.1:8501). 기본 데모 모드에서는 문자·이메일 인증번호가 화면에 표시됩니다.

1. **직접 가입자** — **탈퇴 후 정산 → 직접 가입**에서 이탈퇴 / `010-0000-0002`로 인증합니다. **29,000원**을 확인하고 **정산 요청**을 누릅니다. 접수 시각이 표시되며 같은 건은 한 번만 접수됩니다.
2. **소셜 가입자** — **조회 종료** 후 **카카오**에서 `kakao-seller@example.com`으로 인증해 **42,000원**을 확인합니다. **Google**에서는 `google-seller@example.com`으로 **36,000원**을 확인합니다.
3. **이메일 미제공** — 소셜 가입 경로에서 **이메일을 제공하지 않았거나 사용할 수 없습니다**를 열고 **운영팀 확인 요청**을 누릅니다. 화면에 접수번호가 표시됩니다.
4. **기존 계정 복구** — 이탈퇴로 다시 문자 인증하고 **새 아이디로 다시 이용하기**를 엽니다. 새 아이디와 비밀번호를 설정한 뒤 **회원 정산**에서 로그인합니다. 기존 정산액과 접수 내역을 확인합니다. 인증번호를 다시 요청할 때는 이전 발급 시점에서 1분을 기다립니다.
5. **관리자** — `Admin-2026!`로 로그인합니다. 전체 미정산액 **260,000원**, 판매자별 금액과 정산 요청 상태를 확인합니다. 접수한 거래는 **정산 요청 접수 건만 보기**, 이메일 미제공 접수는 **이메일 확인이 어려운 판매자 접수**에서 봅니다.

프로필 파기도 보여주려면 관리자에서 **실습 계정 상태 변경 → 김활성 → 탈퇴 처리 → 회원 프로필 파기** 순서로 진행합니다. 탈퇴 후 조회에는 김활성 / `010-0000-0001`을 사용합니다. 처음부터 다시 시연할 때는 `SETTLEMENT_DB`에 아직 생성되지 않은 새 SQLite 파일 경로를 지정합니다.

## 삭제와 지급의 범위

**새 아이디로 다시 이용하기**는 탈퇴 후 문자 인증을 마친 화면에 표시됩니다. 미정산 거래와 회원 프로필이 남아 있으면 기존 계정을 복구합니다. 새 아이디로 로그인해도 판매자 번호, 정산액, 접수 내역은 유지됩니다. 프로필이 파기된 계정은 탈퇴 후 정산 메뉴를 이용합니다.

- **소프트 삭제**는 판매자 식별자에 탈퇴 시각을 기록하고 로그인 자격 증명을 폐기합니다. 회원 프로필 행은 남습니다.
- **하드 삭제**는 회원 프로필 행을 SQLite에서 삭제합니다. 별도 보관된 거래, 지급 요청, 정산 조회에 사용하는 이름과 수신번호는 이 실습에서 계속 사용합니다.
- 인증번호는 5분 후 만료되며, 확인에 성공하면 재사용할 수 없습니다. 잘못된 6자리 번호를 5회 입력하면 새 번호가 필요합니다. 발송은 계정당 1분에 한 번, 한 시간에 5회까지입니다. 조회 인증은 15분 동안 유지됩니다.
- 지급 요청의 범위는 **접수**까지입니다. 정산액은 가상 데이터이며 이체·계좌 등록 기능은 없습니다. 실습은 기본 비밀번호와 가상 데이터가 포함된 루프백 전용입니다. 실제 개인정보 처리에 적용하려면 보관 근거·기간과 별도 연락처의 필요성을 먼저 검토해야 합니다.

## 솔라피 문자로 시연

솔라피에 발신번호를 등록하고, API Key와 API Secret을 준비합니다. 아래 환경변수를 실행할 PowerShell에서 설정합니다. 실제 수신번호는 동의받은 테스트 휴대폰을 사용합니다.

| 환경변수 | 설정값 |
| --- | --- |
| `SMS_MODE` | `solapi` |
| `SOLAPI_API_KEY`, `SOLAPI_API_SECRET` | 솔라피에서 발급받은 두 값 |
| `SOLAPI_SENDER` | 등록된 발신번호, 숫자만 |
| `DEMO_SMS_RECIPIENT` | 테스트 수신번호, 하이픈 없이 010으로 시작하는 11자리 |
| `OTP_SECRET` | 32바이트 이상의 별도 무작위 문자열. `python -c "import secrets; print(secrets.token_hex(32))"`로 생성 가능 |
| `SETTLEMENT_ADMIN_PASSWORD` | 실습 관리자용 별도 강력한 비밀번호, 16자 이상 |

PowerShell에서는 `$env:SMS_MODE = 'solapi'` 형식으로 설정합니다. 이후 같은 터미널에서 위 실행 명령을 사용합니다. 실제 문자 모드는 `live.sqlite3`를 사용합니다. **이탈퇴** 계정만 지정한 번호로 발송할 수 있고 인증번호는 화면에 표시되지 않습니다. 번호를 변경하면 `SETTLEMENT_DB`에 새 파일 경로를 지정합니다. HTTP 응답으로 발송 접수 여부를 확인하며, 휴대폰 수신 여부는 실제 단말에서 확인합니다.

[솔라피 발송 API](https://solapi.com/developers/api/messages) · [API 키 인증 방식](https://solapi.com/developers/api/authentication-api-key)

실제 이메일 발송도 시연하려면 솔라피 모드에 `DEMO_EMAIL_PROVIDER`(카카오 또는 Google), `DEMO_EMAIL_RECIPIENT`, `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`를 설정합니다. SMTP는 TLS 465 포트를 사용합니다. 지정한 가입 경로와 테스트 주소에만 발송합니다. 기본 모드에서는 이메일 인증번호도 화면에 표시합니다.

## 프로젝트 파일

- `app.py` · 회원, 탈퇴자, 관리자 화면
- `store.py` · 예제 데이터, SQLite 조회와 변경, 일회용 인증번호, 솔라피 요청
- [PROMPT_LOG.md](PROMPT_LOG.md) · 구현에 사용한 사용자 프롬프트
- [settlement-flow.docx](settlement-flow.docx) · 정산 및 계정 복구 기획과 흐름
- [docs/index.html](docs/index.html) · 목차와 이전·다음 링크가 있는 HTML 시연 책자
- [FLOW.md](FLOW.md) · 편집 가능한 Mermaid 원본
- [POLICY.md](POLICY.md) · 가입 경로와 동의 여부별 판단 기준
