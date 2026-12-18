---
name: azure-keyvault-secret-access
description: Read secrets from Azure Key Vault at runtime with OAuth2 client credentials (REST API, no SDK) or Azure CLI, without pasting secret values into chat, logs, or files. Use when an AI agent (Pickle, Grokbot, Claude Duet, Muse, etc.) needs an API key or token stored in Azure Key Vault, or when debugging Key Vault auth/RBAC errors (ForbiddenByRbac, AADSTS7000215).
---

# Azure Key Vault 시크릿 조회 — AI 에이전트 실행 지침서

Microsoft Entra ID 서비스 주체(Service Principal)로 Azure Key Vault에서 시크릿을 **런타임에만** 읽어 쓰기 위한 간결한 절차입니다. 전체 배경 설명은 [`README.md`](README.md), 실행 가능한 예제는 [`examples/`](examples/)를 참고하세요.

## 1. 언제 사용하나

- 사용자가 API 키·토큰·비밀번호를 Azure Key Vault에 보관해 두었고, 에이전트가 이를 사용해 외부 서비스를 호출해야 할 때
- 채팅창·프롬프트·커밋에 비밀 값을 붙여넣지 않고 안전하게 인증해야 할 때
- `az` CLI가 없는 샌드박스 환경에서도 표준 라이브러리만으로 시크릿을 가져와야 할 때

## 2. 절대 하지 말 것 (보안 수칙)

1. **시크릿 원문을 출력·로깅·저장하지 않는다.** `print`, `echo`, `console.log`, 디버그 로그, 오류 메시지, 임시 파일, 대화 기록에 값을 남기지 않는다. 검증은 존재 여부·문자열 길이·버전 정도만 출력한다.
2. **사용자에게 시크릿 값을 요청하거나 채팅으로 전달받지 않는다.** 필요한 것은 `<TENANT_ID>`, `<CLIENT_ID>`, `<CLIENT_SECRET>`, `<VAULT_NAME>`, `<SECRET_NAME>` 설정값뿐이다. `<CLIENT_SECRET>`은 환경변수·비밀 주입 수단으로만 받는다.
3. **플레이스홀더만 문서·코드·응답에 쓴다.** 실제 테넌트/클라이언트/볼트/시크릿 식별자를 예시나 커밋에 하드코딩하지 않는다.
4. **과도한 권한을 요구하거나 부여하지 않는다.** 대상 Key Vault에 `Key Vault Secrets User` 역할만 있으면 된다. `Key Vault Administrator`, `Owner`, `Contributor`를 요청하지 않는다.
5. **토큰도 자격 증명이다.** `access_token`을 로그·파일·응답에 노출하지 않는다.
6. 명령줄 인자로 시크릿을 넘기지 않는다(프로세스 목록·셸 히스토리에 남을 수 있음). 환경변수나 표준 입력을 사용한다.

## 3. 환경변수 규약

| 변수 | 의미 | 예시(플레이스홀더) |
| --- | --- | --- |
| `AZURE_TENANT_ID` | Entra ID 디렉터리(테넌트) ID | `<TENANT_ID>` |
| `AZURE_CLIENT_ID` | 앱 등록(클라이언트) ID | `<CLIENT_ID>` |
| `AZURE_CLIENT_SECRET` | 클라이언트 암호 **값(Value)** — 비밀 ID 아님 | `<CLIENT_SECRET>` |
| `AZURE_KEYVAULT_NAME` | Key Vault 이름 (`<VAULT_NAME>.vault.azure.net`) | `<VAULT_NAME>` |
| `AZURE_SECRET_NAME` | 읽을 시크릿 이름 (영문·숫자·하이픈) | `<SECRET_NAME>` |

누락된 변수가 있으면 추측하지 말고, 어떤 변수가 없는지만 사용자/운영자에게 알린다.

## 4. 실행 순서

1. **사전 조건 확인**
   - 위 5개 환경변수가 모두 설정되어 있는지 확인한다. 없으면 실행을 멈추고 누락 목록을 보고한다.
   - 아래 5번 표로 방법 A(REST) 또는 방법 B(`az`)를 고른다. 기본은 **방법 A**.
2. **액세스 토큰 획득 (방법 A)**
   - `POST https://login.microsoftonline.com/<TENANT_ID>/oauth2/v2.0/token`
   - `Content-Type: application/x-www-form-urlencoded`
   - 본문: `grant_type=client_credentials&client_id=<CLIENT_ID>&client_secret=<CLIENT_SECRET>&scope=https://vault.azure.net/.default`
   - 응답 JSON의 `access_token`을 메모리에서만 사용한다. 유효기간은 약 1시간(`expires_in` ≈ 3599초).
3. **시크릿 조회 (방법 A)**
   - `GET https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>?api-version=7.4`
   - 헤더: `Authorization: Bearer <access_token>`
   - 응답 JSON의 `value`를 메모리로 읽는다. 로그에는 `bool(value)`, `len(value)`, `attributes.enabled`, 버전(`id` 마지막 세그먼트)만 남긴다.
4. **결과 검증**
   - 값이 비어 있으면 오류로 처리한다.
   - 사용자에게는 "조회 성공, 길이 N자"처럼 비밀이 아닌 정보만 보고한다.
5. **정리**
   - 셸 변수·임시 객체를 즉시 해제(`unset`, 변수 소멸)하고, 값을 파일·대화에 남기지 않는다.
   - 실행 가능한 예제: `python3 examples/fetch_secret.py`, `bash examples/fetch_secret_cli.sh`

## 5. 방법 선택 기준 (REST vs Azure CLI)

| 환경 | 권장 방법 |
| --- | --- |
| `az` CLI가 없거나, 샌드박스·서버리스·컨테이너에서 가볍게 실행 | **방법 A — REST API 직접 호출** (Python `urllib` 또는 `curl`만 사용) |
| `az` CLI가 설치되어 있고 서비스 주체 로그인이 가능 | **방법 B — Azure CLI** (`az login --service-principal`, `az keyvault secret show`) |
| 토큰만 받아 직접 HTTP 요청을 보내고 싶다 | `az account get-access-token --resource https://vault.azure.net --query accessToken -o tsv` |

### 방법 A 최소 코드 (Python 표준 라이브러리)

```python
import json, os, urllib.parse, urllib.request

tenant = os.environ["AZURE_TENANT_ID"]
client_id = os.environ["AZURE_CLIENT_ID"]
client_secret = os.environ["AZURE_CLIENT_SECRET"]
vault = os.environ["AZURE_KEYVAULT_NAME"]
name = os.environ["AZURE_SECRET_NAME"]

body = urllib.parse.urlencode({
    "grant_type": "client_credentials",
    "client_id": client_id,
    "client_secret": client_secret,
    "scope": "https://vault.azure.net/.default",
}).encode()
req = urllib.request.Request(
    f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
    data=body,
    headers={"Content-Type": "application/x-www-form-urlencoded"},
    method="POST",
)
with urllib.request.urlopen(req, timeout=30) as r:
    token = json.load(r)["access_token"]

req = urllib.request.Request(
    f"https://{vault}.vault.azure.net/secrets/{urllib.parse.quote(name, safe='')}?api-version=7.4",
    headers={"Authorization": f"Bearer {token}"},
)
with urllib.request.urlopen(req, timeout=30) as r:
    secret = json.load(r)["value"]   # 메모리에서만 사용, 출력 금지
```

### 방법 B 최소 명령

```bash
az login --service-principal --username "$AZURE_CLIENT_ID" \
  --password "$AZURE_CLIENT_SECRET" --tenant "$AZURE_TENANT_ID" \
  --allow-no-subscriptions --output none

# 원문 대신 길이만 확인
SECRET_VALUE="$(az keyvault secret show --vault-name "$AZURE_KEYVAULT_NAME" \
  --name "$AZURE_SECRET_NAME" --query value -o tsv)"
printf 'length: %d\n' "${#SECRET_VALUE}"
unset SECRET_VALUE
```

## 6. 오류 코드별 대응

| 오류 | 원인 | 대응 |
| --- | --- | --- |
| `403 ForbiddenByRbac` (`secrets/getSecret/action` 권한 없음) | `Key Vault Secrets User` 미할당, RBAC 전파 지연(30초~1분), 또는 볼트가 액세스 정책 모델 | 볼트 범위 역할 할당 확인 → 30초~1분(최대 수 분) 후 재시도 → 권한 모델이 Azure RBAC인지 확인. 액세스 정책 모델이면 전환 또는 시크릿 Get 정책 부여를 운영자에게 요청 |
| `403 ForbiddenByPolicy` | Key Vault 방화벽/프라이빗 엔드포인트가 요청 IP 차단 | 실행 환경 아웃바운드 IP를 허용 목록에 추가하거나 허용된 네트워크에서 실행 |
| `AADSTS7000215` — Invalid client secret provided | 비밀 **값(Value)** 대신 비밀 ID를 사용, 오타·공백·줄바꿈, 만료된 암호 | 앱 등록 → 인증서 및 암호에서 새 암호를 만들어 **값**을 복사해 교체 |
| `AADSTS7000222` — client secret expired | 클라이언트 암호 만료 | 새 암호 발급 후 환경변수 갱신 |
| `AADSTS700016` — Application not found in directory | `CLIENT_ID` 오류 또는 다른 테넌트의 앱 | `CLIENT_ID`·`TENANT_ID` 재확인 |
| `AADSTS90002` — Tenant not found | `TENANT_ID` 오류 | 디렉터리(테넌트) ID 재확인 |
| `401 Unauthorized` / `Signature validation failed` | 토큰 만료 또는 `scope` 오류로 audience 불일치 | `scope=https://vault.azure.net/.default` 확인, 토큰 재발급, `Authorization: Bearer` 헤더 형식 확인 |
| `404 SecretNotFound` | 시크릿 이름 오타, 삭제됨, 다른 볼트 | `AZURE_KEYVAULT_NAME`·`AZURE_SECRET_NAME` 확인 |
| `SecretDisabled` / `403` (`enabled=false`) | 시크릿 버전 비활성 | 운영자에게 버전 활성화 또는 새 버전 추가 요청 |
| 응답 200인데 값이 빈 문자열 | 빈 값이 저장되었거나 다른 키 조회 | Key Vault에서 실제 값·버전 확인 |

## 7. 완료 전 체크리스트

- [ ] 시크릿 원문이 도구 출력·로그·파일·최종 응답에 포함되지 않았다
- [ ] `<CLIENT_SECRET>`과 `access_token`을 노출하지 않았다
- [ ] 실제 테넌트 ID·클라이언트 ID·볼트 이름·시크릿 이름을 문서에 하드코딩하지 않았다
- [ ] 요청한 시크릿만 조회했고 추가 권한을 요구하지 않았다
- [ ] 결과는 "조회 성공/길이/버전" 등 비밀이 아닌 정보로만 보고했다
