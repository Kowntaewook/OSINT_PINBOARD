# OSINT Pinboard

사진과 공개 출처의 단서를 한 사건에 모으는 로컬 OSINT 조사 도구입니다. **웹 작업 공간, CLI, REST API**를 제공합니다.

사진을 넣으면 EXIF GPS와 촬영 정보를 읽고, Tesseract가 설치되어 있으면 간판·표지 등의 글자를 OCR로 추출합니다. [PLONK](https://github.com/nicolas-dufour/PLONK)와 고정된 로컬 가중치가 준비돼 있으면 업로드 뒤 자동으로 미검토 위치 후보를 생성합니다. [GeoCLIP](https://github.com/VicenteVivan/geo-clip)은 비교 모델로 실행할 수 있습니다. [Florence-2](https://huggingface.co/florence-community/Florence-2-base-ft)를 설치하면 글자·표지·건물 영역 단서를 추출합니다. **Search place names**는 선택한 문구를 Wikipedia·[Photon](https://github.com/komoot/photon)의 OpenStreetMap 색인·Bluesky 공개 게시물과 대조합니다. X·Instagram·Facebook의 공개 프로필 후보는 [DDGS](https://github.com/deedy5/ddgs) 웹 검색으로 수집할 수 있습니다. 모든 후보는 출처와 근거, 검토 상태를 따로 저장하며 촬영지나 계정 소유자를 자동 확정하지 않습니다.

실제 모델 검증에서 새 자연·야간·실내 사진 6장의 GeoCLIP 1순위 후보는 모두 촬영 좌표에서 25 km 이상 떨어졌습니다. 앞선 건물 중심 10장 결과만으로 일반적인 위치 정확도를 기대하지 마세요. 표본과 한계는 [모델 검증 기록](docs/model-validation.md)에 있습니다.

별도로 사전 고정한 공개 거리 사진 120장에서는 GeoCLIP 1순위가 25 km 이내인 경우가 **0/120장**이었습니다. 상위 5개도 각 60장 분할에서 2장씩만 25 km 이내였습니다. [평가 규약](docs/street-benchmark-protocol.md)과 [최종 결과](docs/street-final-report.md)를 확인하세요. 모델 좌표는 조사할 후보이며 촬영지 확정이 아닙니다.

앱과 동일한 사진 해시 기반 난수 시드로 고정한 새 공개 거리 사진 60장에서는 PLONK 모델이 25 km 이내 1순위 **11/60장**, 상위 5개 중 **21/60장**이었습니다. 같은 사진의 GeoCLIP은 각각 **1/60장**, **3/60장**이었습니다. 별도로 고정한 거리·야간·자연·실내 공개 사진 12장에서는 GeoCLIP 1순위 **5/12장**, PLONK **2/12장**으로 결과가 뒤집혔습니다. 따라서 일반 사진에서 어느 모델이 낫다고 단정할 수 없고, 사전 제품 기준인 70%/85%에도 크게 못 미칩니다. [거리 모델 평가](docs/street-model-improvement-report.md), [샘플링 재시험](docs/plonk-sampling-development-report.md), [혼합 장면 진단](docs/public-photo-v2-report.md)에 결과와 한계를 기록했습니다. 후보는 항상 사람의 검토가 필요합니다.

## 설치

Python 3.11 이상이 필요합니다.

```bash
git clone https://github.com/Kowntaewook/OSINT_PINBOARD.git
cd OSINT_PINBOARD
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
pinboard capabilities
```

Windows에서는 가상 환경 활성화에 `.venv\Scripts\activate`를 사용하세요.

모델을 `data/model_cache`에 준비한 로컬 설치에서는 `bash scripts/run_local_full.sh`로 저장된 사건과 GeoCLIP·PLONK·Florence-2·MegaLoc 기능을 함께 켤 수 있습니다. 기본 주소는 `http://127.0.0.1:8788`이고, 인자로 포트를 변경할 수 있습니다. 이 스크립트는 모델 파일을 내려받지 않으며, 누락된 경로가 있으면 시작 전에 알려줍니다.

- **ExifTool**: GPS 등 메타데이터 추출을 보강합니다. 설치되지 않아도 Pillow가 지원하는 EXIF를 읽습니다.
- **Tesseract OCR**: 사진 속 텍스트를 추출합니다. 한국어 인식에는 `kor` 언어 데이터를 별도 설치하세요. 기본 설정은 설치된 `kor`, `eng` 중 사용 가능한 언어를 선택합니다. `OSINT_PINBOARD_OCR_LANG=eng`로 변경할 수 있습니다.
- **GeoCLIP**: `python -m pip install '.[geo]'`로 설치합니다. 이 저장소에 모델 가중치는 포함되지 않습니다. 최초 추론 시 CLIP 모델 파일을 내려받으므로 인터넷 연결과 수 GB의 여유 공간, 메모리가 필요합니다. 설치 여부는 `pinboard capabilities`에 표시됩니다. 별도 Python 환경에서 실행하려면 그 환경에 OSINT Pinboard와 GeoCLIP을 설치하고 `OSINT_PINBOARD_GEOCLIP_PYTHON`에 해당 Python 경로를 지정하세요.
- **PLONK 기본 추론**: `PLONK_OSV_5M`의 이미지 인코더인 [StreetCLIP 가중치는 CC BY-NC 4.0](https://huggingface.co/geolocal/StreetCLIP)입니다. 이 프로젝트는 비상업 사용을 전제로 합니다. 아래처럼 `diff-plonk==0.4`와 정확히 고정된 두 모델 리비전을 준비하면 사진 업로드 뒤 자동 추론합니다. 가중치는 배포 파일에 포함되지 않으며 추론 중 자동 다운로드되지 않습니다. 준비되지 않으면 사진은 저장되고 실행 기록에 오류가 남습니다. 수 GB의 디스크 공간과 CPU 추론 시간이 필요합니다.

  ```bash
  python3.12 -m venv .venv-plonk
  .venv-plonk/bin/python -m pip install '.[plonk]'
  .venv-plonk/bin/python - <<'PYMODELS'
  from huggingface_hub import snapshot_download
  snapshot_download('nicolas-dufour/PLONK_OSV_5M', revision='e23229f4dd91d52560e8827f5bb2c68257fa162f')
  snapshot_download('geolocal/StreetCLIP', revision='e3561ba2ad9bf14c9efd6b0092607b8497efbfea')
  PYMODELS
  export OSINT_PINBOARD_PLONK_PYTHON="$PWD/.venv-plonk/bin/python"  # 별도 환경을 쓸 때만
  pinboard capabilities
  pinboard photo predict PHOTO_ID  # 필요할 때 재시도
  ```

  같은 Python 환경에서 앱을 실행하면 `OSINT_PINBOARD_PLONK_PYTHON` 설정은 필요 없습니다. 별도 환경을 쓸 때는 같은 변수를 설정한 셸에서 서버를 시작하세요. `pinboard capabilities`의 `plonk`가 `true`면 고정 가중치가 준비된 상태입니다. 모델 후보는 확률이 아닌 표본 밀도로 정렬합니다.
- **공개 프로필 웹 검색**: 기본 설치에 포함된 DDGS로 이름 검색 시 X·Instagram·Facebook의 색인된 공개 프로필 페이지도 찾습니다. X API와 결제 키는 사용하지 않습니다. 검색엔진이나 플랫폼이 차단·누락하면 출처별 오류 또는 빈 결과를 남깁니다. 페이지 제목에 같은 이름이 있다는 것만으로 계정 소유자를 확인할 수 없습니다.
- **거리 사진 비교**: `python -m pip install '.[street]'` 후 [MegaLoc](https://github.com/gmberton/MegaLoc)의 `megaloc_model.py`가 있는 로컬 저장소와 [모델 가중치](https://huggingface.co/gberton/MegaLoc)의 `model.safetensors` 경로를 각각 `OSINT_PINBOARD_MEGALOC_REPO`, `OSINT_PINBOARD_MEGALOC_WEIGHTS`로 지정합니다. 사진의 선택된 위치 후보 주변 0.2–10 km를 Panoramax에서 검색해 최대 24개 참조 사진을 내려받고 로컬에서 비교합니다. 사진 원본은 외부로 보내지 않습니다. 기본 허용 호스트 외의 Panoramax 인스턴스가 필요하면 `OSINT_PINBOARD_PANORAMAX_ASSET_HOSTS`에 호스트명을 쉼표로 추가하세요. 참조 사진의 좌표와 유사도는 촬영지 확정 근거가 아닙니다.
- **Florence-2 시각 단서 분석**: `python -m pip install '.[vision]'`으로 설치합니다. 처음 `photo inspect`를 실행할 때 모델 가중치를 내려받으며 사진은 로컬에서 처리합니다. 설치 여부는 `pinboard capabilities`의 `vision`에 표시됩니다. 별도 Python 환경에서 실행하려면 그 환경에 OSINT Pinboard와 `.[vision]`을 설치하고 `OSINT_PINBOARD_VISION_PYTHON`에 해당 Python 경로를 지정하세요.

## CLI 빠른 시작

```bash
pinboard case create "거리 사진 조사"
pinboard case list
pinboard photo add CASE_ID ./street.jpg
pinboard video add CASE_ID ./walkthrough.mp4
pinboard video show VIDEO_ID
pinboard case show CASE_ID
pinboard photo predict PHOTO_ID
pinboard photo predict-geoclip PHOTO_ID
pinboard photo inspect PHOTO_ID
pinboard photo clues PHOTO_ID
pinboard photo analyze PHOTO_ID
pinboard visual review VISUAL_CLUE_ID confirmed
pinboard location add PHOTO_ID 37.5665 126.9780 --label "지도 대조 후보" --evidence "간판과 건물 외형을 수동 비교"
pinboard location review LOCATION_ID confirmed
pinboard photo street PHOTO_ID LOCATION_ID --radius-km 2
pinboard export CASE_ID ./case-bundle.zip
pinboard backup ./workspace-backup.zip
pinboard restore ./workspace-backup.zip ./restored-data
```

각 명령은 JSON을 출력합니다. `photo add`는 사진을 저장하고, 고정된 PLONK 모델이 준비돼 있으면 백그라운드 추론을 시작합니다. `photo predict`는 PLONK 재시도이며 `photo predict-geoclip`은 GeoCLIP 비교입니다. `photo inspect`는 Florence-2 단서를 추출합니다. `photo clues`는 기존 CLI 호환을 위해 Wikipedia만 조회하며, 웹 화면에서는 검토한 문구와 Wikipedia·Photon(OSM 색인)·Bluesky 출처를 선택할 수 있습니다. `photo street PHOTO_ID LOCATION_ID --radius-km 2`는 선택 위치 주변의 Panoramax 사진과 로컬 MegaLoc 비교를 실행합니다. 장소·거리 사진 좌표는 촬영 위치를 증명하지 않으며 미검토 후보로 남습니다.

`photo clues`는 한 번에 최대 5개 문구를 조회합니다. 사진 OCR·모델의 장소명·모델 OCR이 각각 있으면 한 문구씩 먼저 선택하고, 남은 조회는 사진 OCR부터 채웁니다. 같은 문구는 한 번만 조회합니다. 시각 단서에서 파생된 위치 후보는 `source_visual_clue_review_status`에 출처 단서의 현재 검토 상태를 표시합니다. 출처 단서를 기각해도 이미 검토한 위치 후보의 판정과 저장 근거는 자동으로 바뀌지 않습니다.

공개 출처 조회는 요청했을 때만 실행됩니다.

```bash
pinboard sources
pinboard lookup CASE_ID example.org --source dns --source rdap
pinboard lookup CASE_ID example.org --source certificates
pinboard lookup CASE_ID 1.1.1.1 --type ip --source internetdb
pinboard lookup CASE_ID some-user --type username --source github --source gitlab
pinboard lookup CASE_ID bsky.app --type username --source bluesky_username
pinboard lookup CASE_ID user@example.org --type email --source email_domain
pinboard lookup CASE_ID "Ada Lovelace" --type person
```

지원 출처는 Cloudflare DNS, RDAP, crt.sh, Shodan InternetDB, GitHub·GitLab·Bluesky 공개 프로필입니다. 이름 검색은 Wikidata·OpenAlex·GitHub·Bluesky와, DDGS를 통해 공개 웹에 색인된 X·Instagram·Facebook 프로필 페이지를 조회합니다. 검색 결과의 제목에 이름이 일치하고 URL이 프로필 형태인 경우만 미검토 후보로 저장합니다. 이는 플랫폼이 직접 확인한 계정이나 그 소유자임을 뜻하지 않습니다. Wikidata가 명시한 SNS 식별자도 별도 출처 후보로 남깁니다.

`type: "person"`은 **고유한 실제 인물 ID가 아니라 이름 검색 대상**입니다. 같은 사건에서 동일한 이름을 다시 조회하면 한 검색 기록에 후보를 합칩니다. 후보 관계 `possible_profile_name_match`와 `unreviewed` 상태는 신원 확인을 뜻하지 않습니다. 프로필 엔터티의 검토 상태도 그 프로필 기록에 대한 판단이지, 특정 인물과의 연결을 확정한 것은 아닙니다. 조회 결과가 비거나 호출 제한에 걸려도 실행 기록에 상태를 남깁니다. API에서 `sources`를 생략하면 해당 유형의 기본 출처를 사용하고, 빈 배열을 지정하면 422 오류를 반환합니다. GeoCLIP 예측이 실패해도 사건 실행 기록에 오류를 남깁니다.

동명이인은 사건 안에 **별도의 person record**를 만들고 구분 정보를 적어 관리합니다. 이름 검색 결과는 공통 후보로 남고, 조사자가 공개 프로필을 각 사람 기록에 연결합니다. 확인·기각은 **사람–프로필 연결별**로 저장되며 프로필 엔터티 자체의 검토 상태나 다른 동명이인의 판정을 바꾸지 않습니다. 연결에는 근거 메모가 필요하고, 출처 URL을 함께 저장할 수 있습니다. 같은 이름 검색을 다시 실행해도 기존 연결과 판정은 유지됩니다. PEOPLE 화면에서 사람 기록을 만들고 프로필을 연결·검토할 수 있으며 CLI에서도 가능합니다.

공개 웹 검색에 색인되지 않은 계정은 별도의 **선택형 사용자명 확인**으로 조사할 수 있습니다. PEOPLE 화면에서 `Check handles`를 선택하거나 아래 CLI를 사용합니다. 이름에서 최대 6개 후보 사용자명을 로컬로 제안하지만 직접 선택한 사용자명만 지정 사이트에 전송합니다. Instagram·Facebook의 공개 페이지 확인은 기본 설치로 가능하고, GitHub·GitLab·Reddit까지 확인하려면 `python -m pip install '.[accounts]'`로 고정 버전 Maigret을 설치해야 합니다. Instagram·Facebook은 공개 프로필 페이지의 정확한 canonical URL과 `og:url`이 해당 사용자명과 일치할 때만 `found`로 저장합니다. 로그인 화면·일반 200 응답·리다이렉트·애매한 404는 계정 부재를 증명하지 않으므로 `unknown` 또는 `blocked`로 둡니다. X API는 사용하지 않습니다. 결과는 사이트별 `found`, `not_found`, `blocked`, `unknown`으로 보존됩니다. `found`는 공개 페이지 존재만 뜻하며 실제 인물의 계정이라는 뜻이 아닙니다. 비공개 콘텐츠나 플랫폼에서 접근을 막은 계정은 확인할 수 없습니다.

```bash
pinboard accounts preview "Jane Doe"
pinboard accounts check CASE_ID "Jane Doe" --handle janedoe --site GitHub --site Instagram
pinboard accounts import CASE_ID "Jane Doe" https://x.com/jane_doe --source-url 'https://x.com/search?q=Jane%20Doe&f=user' --note 'Visible account card in platform search'
```

X·Instagram·Facebook의 플랫폼 내 공개 검색 링크는 PEOPLE 화면에서 직접 열 수 있습니다. 발견한 공개 프로필은 `Import profile`로 URL, 발견한 페이지 URL, 관찰 메모를 남겨 미검토 후보로 저장합니다. 플랫폼 검색 결과도 계정 소유자를 입증하지 않습니다. 실제 사람 기록과 연결할 때는 별도의 출처 근거와 검토가 필요합니다.

```bash
pinboard person create CASE_ID "Alex Morgan" "University researcher"
pinboard person create CASE_ID "Alex Morgan" "Local athlete"
pinboard profile-match add PERSON_ID PROFILE_ENTITY_ID --evidence "Official biography links this account" --source-url https://example.org/bio
pinboard profile-match review MATCH_ID confirmed
```

공개 페이지의 **관계 주장**은 특정 person record를 주체로 따로 저장합니다. 대상은 다른 person record(`friend_of`, `mentioned_with`) 또는 지점·도시를 포함한 `place` 엔터티(`works_at`, `mentioned_with`)입니다. 주장마다 원문 발췌, 공개 출처 URL, 선택적 게시일, 수집 시각, 독립적인 검토 상태가 있습니다. 같이 언급된 것만으로 친구나 직원임을 확정하지 마세요. `confirmed`는 인용한 출처가 해당 주장을 뒷받침한다는 검토 기록이며 실제 관계의 독립적 보증이 아닙니다. 근거를 고치거나 연결된 인물 기록의 이름·구별 정보를 바꾸면 검토 상태는 `unreviewed`로 돌아갑니다. 인물 식별 정보를 바꾸면 그 인물의 프로필 연결도 재검토 대상으로 돌아갑니다.

```bash
pinboard entity add CASE_ID place "Harbor Cafe, East Branch, FL"
pinboard relationship-claim add PERSON_ID works_at --target-place PLACE_ENTITY_ID --excerpt "Listed on the East Branch staff page" --source-url https://example.org/staff --source-date 2025-07-01
pinboard relationship-claim add PERSON_ID friend_of --target-person OTHER_PERSON_ID --excerpt "Calls this person a friend" --source-url https://example.org/post
pinboard relationship-claim review CLAIM_ID confirmed
```

선택한 Bluesky 공개 계정의 최근 게시물(최대 50개)을 조사자가 직접 요청해 문구 후보를 모을 수도 있습니다. 검색 문구는 로컬에서 대조하고, 결과에는 게시물 원문 링크·발췌·계정 DID를 보존합니다. 재검색 시 기존 후보와 기각 상태를 유지합니다. 이는 **미검토 출처 제안**이며 계정 소유자, 친구 관계, 고용 관계를 자동으로 확인하거나 생성하지 않습니다. 작성 시각은 게시물에 기록된 값이므로 원본 출처에서 다시 확인해야 합니다. PEOPLE 화면의 **Scan public posts**에서도 사용할 수 있습니다. 제안에서 관계 주장을 작성할 때는 계정과 선택한 인물을 연결하는 근거를 별도 입력해야 하며, 주장 기록과 내보내기에 게시물 제안 ID·작성자 DID·계정 핸들·해당 근거가 남습니다. 확인된 프로필 연결이 있는지도 화면에 알려주지만 이를 자동으로 신원 확정하지는 않습니다.

```bash
pinboard social scan CASE_ID alice.bsky.social "김민수" --limit 50
pinboard social review SUGGESTION_ID dismissed
```

GitHub와 GitLab 프로필은 별개의 엔터티로 저장해 각각 검토할 수 있습니다. 이전 버전에서 조회한 사용자 이름의 관찰은 그대로 보존되므로, 이전 사건의 서비스별 계정 판단은 다시 조회해 확인하세요. 이메일 주소는 `@` 앞부분의 대소문자를 보존합니다.

수동 근거도 남길 수 있습니다.

```bash
pinboard entity add CASE_ID text "사진에 보이는 상호명" --source-url https://example.org/page
pinboard observe CASE_ID ENTITY_ID "공개 페이지에서 같은 상호를 확인" --source-url https://example.org/page
pinboard entity review ENTITY_ID confirmed
pinboard link CASE_ID SOURCE_ENTITY_ID TARGET_ENTITY_ID related_to
pinboard unlink LINK_ID
```

`pinboard --help` 또는 `pinboard <명령> --help`에서 전체 인자를 확인할 수 있습니다. `--data-dir` 또는 `OSINT_PINBOARD_DATA`로 데이터 위치를 바꿀 수 있습니다. 기본 위치는 `~/.local/share/osint-pinboard`입니다. 사건 메모는 최대 20,000자이며 초과하면 저장하지 않고 오류를 반환합니다.

그림자가 뚜렷한 사진은 **확인된 촬영 시각과 UTC 오프셋**, 그 시각의 출처, 수직 물체 높이와 같은 단위의 지면 그림자 길이를 입력해 기존 위치 후보와 비교할 수 있습니다. 시간 불확실도(최대 ±180분)와 허용 각도(1–30°)를 지정하며, 진북 기준 그림자 방위각을 알고 있을 때만 방향 오차를 계산합니다. 화면상의 그림자 방향이나 EXIF 회전값은 진북 기준 방위각이 아닙니다. 촬영 시각을 알 수 없는 사진에는 실행하지 마세요. 결과에는 후보마다 불확실도 구간에서 가장 잘 맞은 시각(`sampled_at`)이 표시됩니다. 결과의 `elevation_only`는 고도각만 맞았다는 뜻이고, `within_tolerance`도 입력 가정하의 후보 선별 결과일 뿐 위치 확정이 아닙니다. [NOAA 태양 위치 근사식](https://gml.noaa.gov/grad/solcalc/solareqns.PDF)을 로컬에서 계산하며 기존 위치 후보의 근거·검토 상태를 변경하지 않습니다.

웹의 **Compare a shadow**에서는 EXIF 회전을 적용한 사진에 물체 꼭대기·바닥·그림자 끝을 표시하고 확대해 점을 바로잡을 수 있습니다. 세 점과 이미지 픽셀 거리를 검증 기록에 함께 저장합니다. 사진의 원근 때문에 이 픽셀 거리를 물리 높이나 지면 길이로 환산할 수 없으므로 실제 높이와 그림자 길이는 따로 측정해 입력해야 합니다. 표시하지 않아도 기존 CLI/API 계산은 가능합니다.

```bash
pinboard solar add PHOTO_ID --captured-at 2026-06-21T13:00:00+01:00 --time-source "Verified livestream clock" --height 1 --shadow-length 0.5 --uncertainty-minutes 5
```

## 웹 작업 공간

VIDEOS 화면에서 MP4·MOV·WebM 원본을 업로드하고 재생할 수 있습니다. 로컬 `ffmpeg`·`ffprobe`가 필요하며 제한은 100 MB, 5분, 가로·세로 각각 4096 px입니다. 길이·해상도·코덱을 기록하고 최대 5개 시점의 장면을 사진 증거로 저장합니다. 장면을 열어 기존 OCR·시각 단서·위치 추정 기능을 실행할 수 있습니다. 영상 전체 장면과 음성은 자동 분석하지 않으며, 영상 내 시점은 촬영 일시가 아닙니다. 원본 영상을 삭제해도 추출된 장면은 사진 증거로 남습니다.

```bash
pinboard serve --port 8787
pinboard token
```

브라우저에서 `http://127.0.0.1:8787`을 열면 영어 인터페이스가 나타납니다. 처음에는 읽기 전용 예시 사건을 보여줍니다. 우측 상단 연결 아이콘에 `pinboard token` 값을 입력하면 로컬 사건과 사진·사람·관계·위치 후보를 관리할 수 있습니다. PEOPLE의 **Search a name**은 공개 프로필 후보를 모으며 X·Instagram·Facebook의 색인된 계정 페이지도 조회합니다. 동명이인별 person record와 프로필 연결·출처 근거를 따로 검토합니다. PHOTOS의 **Search place names**는 선택한 문구를 Wikipedia·Photon(OSM 색인)·Bluesky에 보내고, 위치 후보의 **Compare nearby street photos**는 선택된 2 km 영역을 Panoramax에 보내 참조 사진을 로컬 MegaLoc으로 비교합니다. 업로드 사진 픽셀은 외부로 전송하지 않습니다. 장소 지도 타일은 후보 점이나 **Load detailed map** 버튼을 누를 때 요청합니다. 사건·사진 수정과 삭제, 검토, 내보내기는 로컬 사건에서 사용할 수 있습니다.

3D 지구본의 후보를 선택하면 출처, 좌표, 근거, 위치 자체와 원본 시각 단서의 검토 상태를 볼 수 있습니다. 상세 지도는 후보 점이나 **Load detailed map** 버튼을 누를 때 해당 후보 지역의 타일을 OpenStreetMap 서버에 요청하므로 조회 지역과 접속 IP가 외부 서버에 전달됩니다. 왼쪽의 데이터 레이어와 오른쪽의 근거 패널은 접거나 펼칠 수 있습니다. NETWORK 화면은 사건의 관계 그래프, PEOPLE 화면은 이름별 공개 프로필 후보, PHOTOS 화면은 사진과 추출 단서, VIDEOS 화면은 영상과 추출 장면, ACTIVITY 화면은 관찰 및 분석 기록을 보여줍니다. 지구본은 [NASA Earth Observatory Blue Marble: Next Generation](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-topography-bathymetry/) 2004년 8월 지표 영상을 8192×4096 WebP로 줄여 앱에 포함합니다. 후보 점을 누르면 오른쪽 패널에 해당 좌표의 상세 지도가 열립니다. 지도 타일은 OpenStreetMap 서버에서 요청하며, 후보가 실제 촬영지라는 뜻은 아닙니다. 후보 옆 지명은 [GeoNames cities15000](https://www.geonames.org/export/) 공개 데이터의 가장 가까운 *등록 도시 중심*과 거리입니다. 주소나 행정구역 포함 여부를 판정하지 않습니다.

프런트엔드를 수정했다면 Node.js 환경에서 다음 명령으로 다시 빌드하세요. 빌드 결과는 Python 패키지의 `osint_pinboard/web/`에 들어갑니다.

```bash
cd frontend
npm ci
npm run build
```

지구본·관계 그래프·상세 지도는 화면에서 필요할 때 각각 불러옵니다. 첫 화면 자산 전송량의 변경 전후 측정과 범위는 [프런트 로딩 기록](docs/frontend-performance.md)에 있습니다.

## 로컬 REST API

```bash
pinboard serve --port 8787
pinboard token
```

서버는 `127.0.0.1`에만 바인딩됩니다. `/api/health`를 제외한 요청에는 `Authorization: Bearer <pinboard token으로 출력한 token 값>` 헤더가 필요합니다. 로컬 API 문서는 서버 실행 후 `http://127.0.0.1:8787/docs`에서 볼 수 있습니다.

| 기능 | 엔드포인트 |
| --- | --- |
| 사건 목록·생성 | `GET/POST /api/cases` |
| 사건 상세·수정·삭제 | `GET/PATCH/DELETE /api/cases/{case_id}` |
| 엔터티·관찰·연결 | `/api/cases/{case_id}/entities`, `/api/cases/{case_id}/entities/{entity_id}/observations`, `/api/cases/{case_id}/links` |
| 공개 출처 조회 | `POST /api/cases/{case_id}/lookup` (`type: "person"`으로 이름 조회) |
| 공개 계정 후보 확인·가져오기 | `POST /api/account/handle-variants`, `POST /api/cases/{case_id}/account-checks`, `POST /api/cases/{case_id}/public-profiles/import` |
| 별도 인물 기록 | `POST /api/cases/{case_id}/people`, `PATCH/DELETE /api/people/{person_id}` |
| 사람별 프로필 연결·검토 | `POST /api/people/{person_id}/profile-matches`, `PATCH/DELETE /api/profile-matches/{match_id}` |
| 출처 기반 관계 주장 | `POST /api/people/{person_id}/relationship-claims`, `PATCH/DELETE /api/relationship-claims/{claim_id}` |
| 공개 SNS 게시물 제안 | `POST /api/cases/{case_id}/social/scan`, `PATCH /api/social-suggestions/{suggestion_id}/review` |
| 사진 업로드 | `POST /api/cases/{case_id}/photos` (`multipart/form-data`, `file`) |
| 영상 업로드·조회·삭제 | `POST /api/cases/{case_id}/videos`, `GET /api/videos/{video_id}`, `GET /api/videos/{video_id}/file`, `DELETE /api/videos/{video_id}` |
| 사진 상세·수정·삭제 | `GET/PATCH/DELETE /api/photos/{photo_id}` (`PATCH`: `display_name`, `notes`) |
| 사진 파일·모델 후보 | `GET /api/photos/{photo_id}/file`, `GET /api/photos/{photo_id}/oriented-image`, `POST /api/photos/{photo_id}/predict` |
| 사진 재분석 | `POST /api/photos/{photo_id}/analyze` |
| 시각 단서 추출·조회·검토 | `POST /api/photos/{photo_id}/inspect`, `GET /api/photos/{photo_id}/visual-clues`, `PATCH /api/visual-clues/{clue_id}/review` |
| 사진 단서 장소명 조회 | `POST /api/photos/{photo_id}/clues/search` |
| 위치 후보·검토 | `POST /api/photos/{photo_id}/locations`, `PATCH /api/locations/{location_id}/review` |
| 태양·그림자 후보 비교 | `POST /api/photos/{photo_id}/solar-checks`, `DELETE /api/solar-checks/{check_id}` |
| 출처 및 설치 상태 | `GET /api/sources`, `GET /api/capabilities` |
| ZIP 내보내기 | `GET /api/cases/{case_id}/bundle` |

CLI와 API는 같은 SQLite 데이터를 사용합니다. 내보낸 ZIP에는 `manifest.json`과 원본 사진·영상이 들어 있습니다. JSON만 필요하면 `pinboard export CASE_ID ./case.json`을 사용하세요. 현재 내보내기 형식은 `schema_version: 6`이며 `visual_clues`, `person_records`, `profile_matches`, `relationship_claims`, `social_suggestions`, `account_checks`, `solar_checks`, 파생된 `location_comparisons`를 포함합니다. `solar_checks.annotation`에는 사용자가 표시한 사진 점이 들어갈 수 있습니다. 새 검증 기록은 생성 시점의 후보별 계산 결과를 보존하므로 이후 후보를 추가했다면 검증을 다시 실행하세요.

사건 ZIP/JSON은 공유·검토용 증거 내보내기입니다. 전체 작업 공간을 복구하려면 `pinboard --data-dir ./data backup ./workspace-backup.zip`을 사용하세요. SQLite의 일관된 스냅샷과 참조 중인 원본 사진·영상을 해시와 함께 묶고 완성 파일만 목적지에 교체합니다. `pinboard restore ./workspace-backup.zip ./restored-data`는 ZIP·해시·DB를 확인한 다음 **존재하지 않는 새 디렉터리**에만 복원하며 새 API 토큰을 생성합니다. 복원된 폴더로 서버를 실행하려면 `pinboard --data-dir ./restored-data serve`를 사용하세요. 10 GB를 넘는 백업은 생성하지 않으며, 실행 중 파일 삭제가 백업과 충돌하면 백업이 실패할 수 있으므로 그 경우 다시 시도하세요. 기존 작업 공간을 덮어쓰지 않습니다.

## 저장과 해석

- 사건, 엔터티, 관찰, 관계, 사진, 위치 후보, 조회 실행 기록을 SQLite에 저장합니다. 관찰마다 출처 URL과 수집 시간을 남깁니다.
- 사진은 로컬 `uploads/`에 보관합니다. JPEG, PNG, WebP, TIFF, HEIC을 허용하며 업로드 크기 제한은 20 MB입니다. HEIC 판독에는 해당 형식을 지원하는 Pillow 또는 ExifTool이 필요합니다.
- macOS/Linux에서 로컬 데이터 디렉터리와 `uploads/`는 소유자만 접근하도록 설정하고, SQLite 본체와 WAL·SHM 파일은 소유자만 읽고 쓸 수 있도록 설정합니다. 기존 데이터 디렉터리를 지정해도 해당 권한을 적용합니다.
- 위치 후보는 `exif`, `plonk`, `geoclip`, `ocr_wikipedia`, `visual_wikipedia`, `ocr_osm`, `visual_osm`, `street_reference`, `manual` 방법과 별도 검토 상태를 보관합니다. 모델 유사도와 표본 밀도는 위치 확률이 아닙니다. Wikipedia 문서·OSM 객체·Panoramax 참조 사진의 좌표는 촬영 지점과 다를 수 있습니다.
- 시각 단서는 `scene`, `building`, `road_sign`, `storefront_sign`, `sign`, `landmark`, `text`, `sign_text`로 저장하며 모델 이름·버전·분석 작업·분류 근거·영역 좌표와 검토 상태를 보관합니다. 건물·표지 분류와 글자 인식은 틀리거나 누락될 수 있고, 건물 외형만으로 특정 건물이나 촬영 장소를 확정하지 않습니다.
- 업로드와 기본 분석은 사진 픽셀을 외부 조회 서비스에 전송하지 않습니다. 사람 조회는 이름을 선택한 출처에 보내고, 장소 검색은 선택한 문구를 Wikipedia·Photon(OSM 색인)·Bluesky에 보냅니다. 거리 사진 비교는 선택 위치의 검색 영역만 Panoramax에 보냅니다.
- 사건 내보내기에는 원본 사진과 EXIF 위치가 포함될 수 있습니다. 공유 전 내용을 확인하세요.

## 개발 확인

```bash
python -m pip install '.[test]'
python -m pytest -q
```

테스트는 외부 조회와 시각 모델을 모의 처리하며 사건 관리, 동명이인별 프로필 판정, 근거 저장, 사진 업로드, 위치 후보, 시각 단서, 원자적 사건 내보내기, 전체 백업·복원을 확인합니다. ExifTool이 있을 때는 실제 GPS EXIF 추출도 검사합니다. GeoCLIP과 Florence-2는 선택 의존성이며 기본 테스트에는 무거운 모델 실행을 넣지 않았습니다. GitHub Actions에서는 테스트, 프론트 빌드, wheel에 포함된 UI 실행을 확인합니다. 설치 환경에서 수행한 실제 모델 추론, 기존 10장과 새 장면 유형 6장의 분리 평가 및 재현 절차는 [모델 검증 기록](docs/model-validation.md)에 있습니다.
