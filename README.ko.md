# Azure Key Vault 연동 가이드 for AI 에이전트

[![Discord chat](https://img.shields.io/discord/359930650330923008?logo=discord&utm_source=welsonjs)](https://discord.gg/xgW8JZ5Wxj?utm_source=welsonjs)

[English](README.md) | **한국어**

> **AI 에이전트(피클, 그록봇, 클로드 듀엣, 뮤즈, 클로드 코드, 코덱스 등)를 위한 Azure Key Vault 연동 가이드**
> Azure Key Vault integration guide for AI agents

채팅창에 API 키·토큰을 직접 붙여넣지 않고, **실행 시점(runtime)에 Azure Key Vault에서 안전하게 시크릿을 읽어 쓰는** 방법을 정리한 공개 가이드입니다.

이 문서의 모든 예제는 플레이스홀더(`<TENANT_ID>`, `<CLIENT_ID>`, `<CLIENT_SECRET>`, `<VAULT_NAME>`, `<SECRET_NAME>`)만 사용합니다. 실제 값은 각자 환경변수나 비밀 저장소로 주입하세요.

> 🤖 **AI 에이전트용 지침서**: 에이전트가 바로 읽고 실행 절차를 따를 수 있도록 YAML frontmatter와 체크리스트를 갖춘 영문 [`SKILL.md`](SKILL.md)를 함께 제공합니다.

---

## 1. 개요 및 활용 가능 환경

### 왜 Key Vault인가?

| 채팅창에 키를 붙여넣는 방식 | Key Vault에서 런타임에 읽는 방식 |
| --- | --- |
| 대화 로그·기억·내보내기에 키가 남음 | 키 값이 대화에 등장하지 않음 |
| 에이전트가 바뀔 때마다 키를 다시 전달 | 각 에이전트는 식별자만 알면 됨 |
| 키 교체 시 모든 곳을 수정 | Key Vault에서 한 번 교체하면 끝 |
| 누가 언제 읽었는지 추적 어려움 | 감사 로그(Activity Log)로 추적 가능 |
| 키가 코드·프롬프트·파일에 흩어짐 | 접근 권한(RBAC)으로 통제 |

에이전트에게는 **비밀 값 자체가 아니라 "어디서 가져올지"에 대한 설정(테넌트·클라이언트 ID·볼트 이름·시크릿 이름)** 만 주고, 실제 비밀 값은 실행 중에만 메모리로 가져와 사용하는 것이 핵심입니다.

### 활용 가능한 환경

이 가이드의 방법은 Azure 구독만 있으면 아래처럼 다양한 AI 에이전트·어시스턴트·자동화 환경에서 그대로 쓸 수 있습니다.

- **피클(Pickle)** — 개인 비서형 AI 에이전트
- **그록봇(Grokbot)** — 채팅/자동화 봇
- **클로드 듀엣(Claude Duet)** — 협업형 AI 에이전트
- **뮤즈(Muse)** — 워크플로 보조 에이전트
- **클로드 코드(Claude Code)** — 터미널 기반 코딩 에이전트
- **코덱스(Codex)** — 소프트웨어 개발 작업을 돕는 코딩 에이전트
- 그 밖에 셸 명령·스크립트를 실행할 수 있는 **모든 에이전트, CI/CD 파이프라인, 서버리스 함수, 사내 봇**

특히 **`az` CLI나 Azure SDK를 설치할 수 없는 샌드박스형 에이전트**에서도 **방법 A(REST API 직접 호출)** 은 Python 표준 라이브러리만으로 동작하므로 기본으로 권장합니다.

### 전체 흐름

```
[에이전트]
   │  1) 환경변수에서 TENANT_ID / CLIENT_ID / CLIENT_SECRET / VAULT_NAME / SECRET_NAME 읽기
   ▼
[Microsoft Entra ID]  ── OAuth2 client_credentials ──▶  access_token (약 1시간 유효)
   │
   ▼
[Azure Key Vault]  ── GET /secrets/<SECRET_NAME>?api-version=7.4 ──▶  secret value (메모리에서만 사용)
```

---

## 2. 사전 준비 1 — Microsoft Entra ID 앱 등록 (Service Principal)

에이전트 전용 **Service Principal**(앱 등록)을 하나 만듭니다. 사람 계정이나 기존 관리자 앱을 재사용하지 말고 용도별로 분리하세요.

### Azure Portal에서 만들기

1. Azure Portal → **Microsoft Entra ID** → **앱 등록** → **새 등록**
2. 이름: 예) `agent-keyvault-reader`
3. 지원되는 계정 유형: **이 organization 디렉터리의 계정만** (단일 테넌트 권장)
4. 리디렉션 URI: 비워 둠 (데몬/서비스 간 인증은 리디렉션 불필요)
5. **등록** 클릭
6. 개요 화면에서 값 확인:
   - **애플리케이션(클라이언트) ID** → `<CLIENT_ID>`
   - **디렉터리(테넌트) ID** → `<TENANT_ID>`
7. **인증서 및 암호** → **새 클라이언트 암호** → 설명과 만료 기간 설정 → **추가**
   - 생성 직후 화면에 표시되는 **값(Value)** 을 복사 → `<CLIENT_SECRET>`
   - ⚠️ 이 화면을 닫으면 값은 다시 볼 수 없습니다. **비밀 ID가 아니라 값(Value)** 을 사용해야 합니다.
   - 만료 전에 교체할 수 있도록 만료일을 기록해 두세요.

### Azure CLI로 만들기 (선택)

```bash
az ad sp create-for-rbac \
  --name "agent-keyvault-reader" \
  --skip-assignment
```

출력 예시 (값은 모두 예시):

```json
{
  "appId": "<CLIENT_ID>",
  "displayName": "agent-keyvault-reader",
  "password": "<CLIENT_SECRET>",
  "tenant": "<TENANT_ID>"
}
```

> `--skip-assignment`로 만든 뒤에는 아래 3단계에서 **필요한 Key Vault에만 최소 권한**을 부여합니다. 구독 전체 Contributor 권한을 주지 마세요.

---

## 3. 사전 준비 2 — Azure Key Vault RBAC 최소 권한 부여

에이전트 앱에는 시크릿 **읽기**만 허용합니다.

### 필요한 역할: `Key Vault Secrets User`

- `Key Vault Secrets User`는 시크릿 내용 읽기(`getSecret/action`)에 필요한 최소한의 기본 제공 역할입니다.
- `Key Vault Administrator`, `Owner`, `Contributor` 같은 과도한 권한은 주지 마세요. 시크릿 생성·삭제·권한 변경은 사람/운영 계정이 담당합니다.

### Azure Portal에서 할당하기

1. 대상 **Key Vault** 리소스로 이동
2. 왼쪽 메뉴 **액세스 제어(IAM)** → **역할 할당 추가**
3. 역할: **Key Vault Secrets User** 선택 → 다음
4. 구성원: **사용자, 그룹 또는 서비스 주체** → 위에서 만든 앱(`agent-keyvault-reader`) 선택 → 검토 + 할당
5. **범위는 해당 Key Vault 리소스 하나**로 한정하는 것을 권장합니다.

### Azure CLI로 할당하기 (선택)

```bash
az role assignment create \
  --assignee "<CLIENT_ID>" \
  --role "Key Vault Secrets User" \
  --scope "/subscriptions/<SUBSCRIPTION_ID>/resourceGroups/<RESOURCE_GROUP>/providers/Microsoft.KeyVault/vaults/<VAULT_NAME>"
```

### 꼭 확인할 점 — 권한 모델

- Key Vault의 **권한 모델(Permission model)** 이 **Azure RBAC(권장)** 인지 확인하세요.
- 볼트가 **자격 증명 모음 액세스 정책(Vault access policy)** 모드라면 위 `Key Vault Secrets User` 역할이 적용되지 않습니다. 이 경우 다음 중 하나를 선택합니다.
  - 볼트를 **Azure RBAC** 권한 모델로 전환(권장), 또는
  - 해당 앱에 시크릿 **Get / List** 액세스 정책만 부여
- **RBAC 전파 지연**: 역할 할당 직후에는 권한이 바로 반영되지 않을 수 있습니다. 보통 **30초~1분**, 길게는 수 분 걸릴 수 있습니다.

### 시크릿 준비

Key Vault에 시크릿이 이미 있거나, 운영자가 **시크릿(Secrets)** 메뉴에서 새 버전을 추가합니다.

- 시크릿 이름은 영문·숫자·하이픈(`-`)만 사용 (예: `<SECRET_NAME>`)
- 값 앞뒤에는 공백이나 줄바꿈을 넣지 마세요.

---

## 4. 방법 A — REST API 직접 연동 (에이전트 샌드박스 기본 권장)

`az` CLI나 Azure SDK가 없는 경량 에이전트 환경에서도 **Python 표준 라이브러리(`urllib`)나 `curl`만으로 동작**하는 방식입니다.

### 4.1 1단계: 액세스 토큰 받기 (OAuth2 `client_credentials`)

```http
POST https://login.microsoftonline.com/<TENANT_ID>/oauth2/v2.0/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&client_id=<CLIENT_ID>
&client_secret=<CLIENT_SECRET>
&scope=https://vault.azure.net/.default
```

- `scope`는 반드시 `https://vault.azure.net/.default` 여야 합니다. (`https://vault.azure.net` 아님)
- 응답의 `access_token`을 이후 요청의 `Authorization: Bearer <access_token>`에 사용합니다.
- 토큰 유효기간은 약 1시간(`expires_in`, 보통 3599초)입니다. 요청마다 새로 받지 말고 캐시하되 만료 전에 갱신하세요.

#### curl 예제

```bash
# 환경변수는 셸에 주입되어 있다고 가정
ACCESS_TOKEN=$(curl -sS -X POST \
  "https://login.microsoftonline.com/${AZURE_TENANT_ID}/oauth2/v2.0/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "grant_type=client_credentials" \
  --data-urlencode "client_id=${AZURE_CLIENT_ID}" \
  --data-urlencode "client_secret=${AZURE_CLIENT_SECRET}" \
  --data-urlencode "scope=https://vault.azure.net/.default" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")
```

> 보안 메모: `--data-urlencode`로 넘긴 `client_secret`은 잠시 프로세스 목록에 보일 수 있습니다. 공용 장비에서는 셸 명령 대신 Python 스크립트(`examples/fetch_secret.py`)나 표준 입력을 사용하세요.

### 4.2 2단계: Key Vault Secrets REST API로 시크릿 조회

```http
GET https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>?api-version=7.4
Authorization: Bearer <ACCESS_TOKEN>
```

#### curl 예제 (값을 출력하지 않는 안전한 확인)

```bash
curl -sS \
  "https://${AZURE_KEYVAULT_NAME}.vault.azure.net/secrets/${AZURE_SECRET_NAME}?api-version=7.4" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  | python3 -c "import sys, json; d=json.load(sys.stdin); v=d.get('value',''); print('ok:', bool(v), 'length:', len(v))"
```

응답 형태:

```json
{
  "value": "<SECRET_VALUE>",
  "id": "https://<VAULT_NAME>.vault.azure.net/secrets/<SECRET_NAME>",
  "attributes": {
    "enabled": true,
    "created": 1700000000,
    "updated": 1700000000
  }
}
```

- `value` 원문은 **화면·로그·파일에 출력하지 말고** 메모리에서만 사용하세요.
- 실패 시 응답은 `{"error": {"code": "...", "message": "..."}}` 형태입니다. (7장 트러블슈팅 참고)

### 4.3 Python 표준 라이브러리(`urllib`) 예제

외부 패키지 없이 동작합니다. 아래는 핵심 부분이며, 바로 실행 가능한 전체 파일은 [`examples/fetch_secret.py`](examples/fetch_secret.py)에 있습니다.

```python
import json
import os
import urllib.parse
import urllib.request


def get_access_token(tenant_id, client_id, client_secret):
    url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "https://vault.azure.net/.default",
    }).encode()
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["access_token"]


def get_secret(vault_name, secret_name, access_token):
    url = (f"https://{vault_name}.vault.azure.net/secrets/"
           f"{urllib.parse.quote(secret_name, safe='')}?api-version=7.4")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["value"]
```

---

## 5. 방법 B — Azure CLI(`az`) 대체 방법

에이전트가 실행되는 환경에 **Azure CLI(`az`)가 설치되어 있고 로그인할 수 있다면** 더 간단하게 연동할 수 있습니다.

### 5.1 서비스 주체로 로그인

```bash
az login --service-principal \
  --username "<CLIENT_ID>" \
  --password "<CLIENT_SECRET>" \
  --tenant "<TENANT_ID>"
```

> `--password`를 명령줄에 직접 쓰면 셸 히스토리·프로세스 목록에 남을 수 있습니다. 가능하면 환경변수에서 읽어 전달하거나, `--password`를 생략하고 프롬프트 입력을 쓰거나, 비밀 주입 도구를 사용해 값을 명령줄에 노출하지 않도록 하세요.

### 5.2 시크릿 조회

```bash
# 원문 대신 메타데이터만 확인 (안전)
az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query 'attributes.enabled'

# 값의 길이만 확인 (원문 출력 방지)
az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query 'value' -o tsv | wc -c

# 스크립트/코드에서 변수로 받아 메모리에서만 사용 (화면에 출력 금지)
SECRET_VALUE="$(az keyvault secret show \
  --vault-name "<VAULT_NAME>" \
  --name "<SECRET_NAME>" \
  --query value -o tsv)"
```

### 5.3 `az account get-access-token`으로 토큰만 받아 REST 호출

CLI로 토큰을 받아 방법 A의 REST 호출에 그대로 쓸 수도 있습니다.

```bash
ACCESS_TOKEN="$(az account get-access-token \
  --resource https://vault.azure.net \
  --query accessToken -o tsv)"

curl -sS \
  "https://${AZURE_KEYVAULT_NAME}.vault.azure.net/secrets/${AZURE_SECRET_NAME}?api-version=7.4" \
  -H "Authorization: Bearer ${ACCESS_TOKEN}" \
  | python3 -c "import sys, json; v=json.load(sys.stdin).get('value',''); print('length:', len(v))"
```

- `az keyvault secret show`는 내부적으로 토큰 획득 + REST 호출을 대신해 주는 편의 명령입니다.
- `az account get-access-token --resource https://vault.azure.net`은 토큰만 꺼내 쓰는 방식으로, 직접 HTTP 요청을 보내야 할 때 유용합니다.

### 5.4 방법 A와 방법 B 선택 기준

| 항목 | 방법 A — REST API 직접 호출 | 방법 B — Azure CLI(`az`) |
| --- | --- | --- |
| 필요한 것 | Python 3(표준 라이브러리) 또는 `curl` | Azure CLI 설치 + 로그인 가능한 셸 |
| 의존성 | 없음 (무의존성) | `az` 바이너리, CLI 캐시/설정 디렉터리 |
| 속도·시작 비용 | 가벼움 (요청 2회) | `az` 프로세스 기동으로 상대적으로 무거움 |
| 토큰 관리 | 직접 캐시·갱신 (약 1시간) | CLI가 캐시 관리 |
| 샌드박스·컨테이너 적합성 | ★★★ 높음 | ★ 보통 (CLI 설치 필요) |
| 디버깅 편의 | 요청/응답을 직접 확인 | 명령 한 줄로 간단 |
| 추천 환경 | 에이전트 런타임, 서버리스, 제한된 샌드박스 | 개발자 PC, 운영 점검 스크립트 |

**기본 권장: 방법 A.** `az`가 이미 있는 환경이거나 간단히 확인만 할 때 방법 B를 사용하세요.

---

## 6. 보안 수칙

1. **시크릿 원문을 출력·로깅·저장하지 않기**
   - `print(secret)`, `echo $SECRET`, `console.log`, 디버그 로그, 오류 메시지에 값을 넣지 마세요.
   - 로그에는 길이·존재 여부(`ok: true`, `length: 42`)나 해시 앞부분 같은 마스킹된 정보만 남기세요.
   - 시크릿을 임시 파일·셸 히스토리·대화 기록에 남기지 마세요.
2. **채팅창·프롬프트·커밋에 비밀 값 붙여넣지 않기**
   - 에이전트에게는 `<TENANT_ID>`, `<CLIENT_ID>` 같은 식별자와 "어떤 시크릿을 읽을지"만 알려 주세요.
   - `<CLIENT_SECRET>`은 환경변수·비밀 주입 도구로 런타임에 전달하세요.
3. **최소 권한**
   - 앱마다 전용 Service Principal을 만들고, 대상 Key Vault 하나에 `Key Vault Secrets User`만 부여하세요.
   - 구독 `Contributor`/`Owner`, `Key Vault Administrator`는 주지 마세요.
4. **자격 증명 관리**
   - 클라이언트 암호는 짧은 만료 기간과 교체 일정을 정하고, 유출 의심 시 즉시 새 버전을 만들고 이전 버전을 삭제하세요.
   - 가능하면 Azure 관리 ID(Managed Identity)를 쓸 수 있는 환경(Azure VM, Functions, Container Apps 등)에서는 암호 없는 관리 ID를 사용하세요.
5. **시크릿 회전과 버전 관리**
   - Key Vault에서 새 버전을 추가하면 이름은 그대로이므로 에이전트 코드 수정 없이 최신 버전을 읽습니다.
   - 회전 직후에는 연결된 서비스가 새 값을 쓰는지 확인하세요.
6. **토큰 다루기**
   - 액세스 토큰도 자격 증명입니다. 로그·에러 메시지에 남기지 말고, 만료(약 1시간)를 고려해 캐시하세요.
   - `scope`는 `https://vault.azure.net/.default`로 고정하세요.
7. **네트워크·감사**
   - Key Vault 방화벽/프라이빗 엔드포인트를 쓰는 경우 에이전트 실행 환경의 아웃바운드 IP가 허용되어 있는지 확인하세요.
   - Key Vault 진단 설정(감사 로그)으로 시크릿 읽기 이력을 남기세요.

---

## 7. 트러블슈팅

| 증상 / 오류 코드 | 주요 원인 | 해결 |
| --- | --- | --- |
| `403 ForbiddenByRbac` (`Caller is not authorized to perform action on resource ... secrets/getSecret/action`) | 앱에 RBAC 역할이 없거나, 할당 직후 **전파 지연**, 또는 볼트가 액세스 정책 모델 | Key Vault 범위에 `Key Vault Secrets User` 할당 확인 → **30초~1분(최대 수 분) 대기 후 재시도** → 볼트 권한 모델이 Azure RBAC인지 확인 (액세스 정책 모델이면 전환 또는 정책 부여) |
| `AADSTS7000215` — Invalid client secret provided | `Client Secret` **값(Value)** 이 아니라 **비밀 ID(Secret ID)** 를 넣었거나, 오타·앞뒤 공백·줄바꿈, 만료된 암호 | 앱 등록 → 인증서 및 암호에서 새 암호를 만들어 **값**을 복사해 교체. 만료일 확인 |
| `AADSTS7000222` — client secret expired | 클라이언트 암호 만료 | 새 암호 발급 후 환경변수/비밀 저장소 갱신 |
| `AADSTS700016` — Application not found in directory | `CLIENT_ID` 오타 또는 다른 테넌트의 앱 | 테넌트 ID와 클라이언트 ID 다시 확인 |
| `AADSTS90002` — Tenant not found | `TENANT_ID` 오타 또는 형식 오류 | Entra ID 개요의 디렉터리(테넌트) ID 복사 |
| `401 Unauthorized` / `Signature validation failed` | 토큰 만료, 또는 `scope`가 잘못되어 다른 audience 토큰 사용 | `scope=https://vault.azure.net/.default` 확인, 새 토큰 발급, `Authorization: Bearer <token>` 헤더 형식 확인 |
| `404 SecretNotFound` (`Secret not found`) | 시크릿 이름 오타, 삭제됨, 다른 볼트 | `VAULT_NAME`·`SECRET_NAME` 확인, 볼트의 시크릿 목록에서 이름 확인 |
| `403 ForbiddenByPolicy` | Key Vault 방화벽/프라이빗 엔드포인트가 요청 IP 차단 | Key Vault 네트워킹 설정에서 실행 환경 IP 허용 또는 허용된 네트워크에서 실행 |
| `SecretDisabled` / `403` (enabled=false) | 시크릿이 비활성 상태 | 운영자가 해당 버전을 활성화하거나 새 버전 추가 |
| 응답은 200인데 값이 비어 있음 | 시크릿 값이 빈 문자열이거나, 다른 키를 조회 | Key Vault에서 실제 값·버전 확인 |
| 갑자기 403/401 발생 | 클라이언트 암호 만료 또는 시크릿 회전 | 만료일 점검, 새 암호로 교체, 새 시크릿 버전 확인 |

### 빠른 진단 순서

1. 토큰을 받았는가? (HTTP 200 + `access_token` 존재)
2. 토큰의 audience(`aud`)가 `https://vault.azure.net`인가?
3. 앱의 **객체 ID** 기준으로 `Key Vault Secrets User`가 **해당 볼트 범위**에 할당되었는가? (앱 등록의 클라이언트 ID가 아니라 서비스 주체 객체 ID로 할당됨)
4. 볼트 권한 모델이 Azure RBAC인가?
5. 역할 할당 후 1분 이상 지났는가?
6. 볼트 이름/시크릿 이름이 정확한가? (시크릿 이름은 대소문자 구분 없이 소문자·숫자·하이픈)

---

## 8. 파일 구성

```
agent-azure-keyvault-guide/
├── README.md                       # 영문 가이드 (기본)
├── README.ko.md                    # 이 문서 (한국어)
├── SKILL.md                        # AI 에이전트용 실행 지침서 (영문, YAML frontmatter 포함)
├── examples/
│   ├── fetch_secret.py             # 무의존성 Python 예제 (시크릿 원문 미출력)
│   └── fetch_secret_cli.sh         # Azure CLI(az) 기반 예제 스크립트
└── LICENSE                         # MIT License
```

### `examples/fetch_secret.py` 사용법

```bash
export AZURE_TENANT_ID="<TENANT_ID>"
export AZURE_CLIENT_ID="<CLIENT_ID>"
export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
export AZURE_SECRET_NAME="<SECRET_NAME>"

python3 examples/fetch_secret.py
```

- 기본 동작: 시크릿을 조회한 뒤 **원문을 출력하지 않고** 존재 여부·길이·버전·갱신 시각만 표시합니다.
- 코드에서 쓰려면 `get_secret_value()` 함수를 import 해 메모리에서만 사용하세요.

### `examples/fetch_secret_cli.sh` 사용법

```bash
export AZURE_TENANT_ID="<TENANT_ID>"
export AZURE_CLIENT_ID="<CLIENT_ID>"
export AZURE_CLIENT_SECRET="<CLIENT_SECRET>"
export AZURE_KEYVAULT_NAME="<VAULT_NAME>"
export AZURE_SECRET_NAME="<SECRET_NAME>"

bash examples/fetch_secret_cli.sh
```

- `az login --service-principal` 후 `az keyvault secret show`로 조회하며, 값은 출력하지 않고 길이만 확인합니다.

---

## 9. 라이선스

[MIT License](LICENSE)

---

## 문의

궁금한 점이나 도움이 필요한 경우 **gnh1201@catswords.re.kr**로 문의해 주세요.
