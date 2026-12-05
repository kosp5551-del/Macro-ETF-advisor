Macro-ETF 발표용 파일 묶음 (Windows)

이 묶음에는 뉴스 내용이 들어 있습니다. 본인 노트북에서만 쓰고,
GitHub에 올리거나 다른 사람에게 보내지 마세요.


[처음 한 번: 발표 전날까지]

1. 압축 풀기
   C:\macro-etf 처럼 짧은 폴더에 모두 풀어 주세요. OneDrive 폴더는 피하세요.
   압축 파일 안에서 바로 실행하면 안 됩니다. 설치한 뒤에는 폴더를 옮기지 마세요.
   옮겼다면 macro-etf-app 안의 .venv 폴더를 지우고 1_setup.bat 을 다시 실행하세요.

2. uv 설치
   PowerShell을 열고 아래 명령을 실행하세요.
   winget install --id=astral-sh.uv -e

3. Claude Code 설치와 로그인
   Claude 앱이 있어도 데모에는 claude 명령이 필요합니다.
   새 PowerShell 창에서 먼저 확인하세요.
   claude --version

   명령을 찾을 수 없다면 설치하세요.
   irm https://claude.ai/install.ps1 | iex

   새 PowerShell 창에서 claude 를 실행하고 브라우저에서 로그인하세요.
   무료 요금제로는 쓸 수 없습니다. Pro, Max 같은 구독 계정으로 로그인하세요.
   API 키는 만들거나 입력하지 마세요. API 요금이 나갈 수 있어 앱이 실행을 막습니다.
   로그인 확인:  claude auth status

4. 1_setup.bat 더블클릭
   필요한 프로그램을 내려받습니다. 인터넷이 필요하고 몇 분 걸릴 수 있습니다.

5. 2_check.bat 더블클릭
   앱과 Claude를 점검하고, 실제 데모를 한 번 실행합니다 (Claude 호출 1번).
   마지막에 "이 PC 에서 라이브 데모를 실행했습니다"가 나와야 합니다.
   '주의'나 '실패'가 있으면 그 줄의 설명을 확인하세요.


[발표 날]

1. 발표할 인터넷(안 되면 휴대폰 핫스팟)에 연결하고 전원을 꽂으세요.
2. 2_check.bat 을 실행해 다시 점검하세요.
3. 3_start.bat 을 실행하세요. 브라우저에 앱이 열립니다.
   검은 창을 닫으면 앱이 꺼지므로 발표가 끝날 때까지 열어 두세요.
4. 오늘 뉴스로 데모하려면 뉴스 탭에서 '지금 수집'을 먼저 누르세요.
5. 데모 탭에서 데모를 시작하세요.


[문제가 생기면]

- Windows가 파일 실행을 막으면: 본인이 만든 묶음이 맞는지 먼저 확인하세요.
- uv 나 claude 를 찾지 못하면: 모든 검은 창을 닫고 새로 열거나 PC를 다시 시작하세요.
- Claude 호출이 실패하면: 인터넷, claude auth status, 구독 사용량을 확인하세요.
- 8010 포트를 쓰고 있다고 나오면: 먼저 켜 둔 앱을 끄세요. 그래도 나오면
  macro-etf-app\.env 의 APP_PORT 를 8011 로 바꾸고, 3_start.bat 대신
  macro-etf-app 폴더의 PowerShell에서 uv run app 을 실행하세요.


[API 키]

.env 파일의 API 키는 묶음에 없습니다. 가상 예시 데모와 RSS 뉴스 수집에는 필요 없습니다.
금리를 새로 받거나 DART 공시를 모으려면 FRED, ECOS, DART 키를 USB 등으로 직접 옮겨
macro-etf-app\.env 에 넣으세요. 키를 메신저나 이메일로 보내지 마세요.


설치 명령 출처 (2026-12-01 확인)
  https://docs.astral.sh/uv/getting-started/installation/
  https://code.claude.com/docs/en/setup
