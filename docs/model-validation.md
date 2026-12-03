# 실제 모델 추론 검증

2026-12-03, macOS arm64 · Python 3.12.2 환경에서 [Wikimedia Commons의 서울시청 사진](https://commons.wikimedia.org/wiki/File:Front_of_Seoul_city_hall.jpg) 960×720 미리보기로 확인했습니다. 모델 가중치는 프로젝트 저장소에 넣지 않았으며, 사진과 테스트 사건은 임시 데이터 디렉터리에 보관했습니다.

| 항목 | 결과 |
| --- | --- |
| GeoCLIP 1.3.0 | 실제 모델 추론과 DB 저장 성공. 후보 위치 5개, 실행 기록 `ok`. |
| Florence-2-base-ft · Transformers 4.57.6 · PyTorch 2.7.0 | 실제 모델 추론과 DB 저장 성공. 시각 단서 7개, 실행 기록 `ok`. |
| 사진 자체의 GPS | 미리보기에는 GPS가 없어 모델 후보만 생성. |

Commons 페이지가 표시하는 촬영 위치(37.565681, 126.977783)와 GeoCLIP 1순위 후보의 거리는 약 0.96 km, 5개 후보 중 가장 가까운 후보와의 거리는 약 0.10 km였습니다. 이는 사진 한 장의 동작 확인 결과이며 정확도 평가가 아닙니다. 모델 점수도 촬영지일 확률로 해석하지 않습니다.

Florence-2는 장면 설명 1개, 건물 영역 2개, 간판 영역 1개, 간판 글자 후보 3개를 반환했습니다. 이 사진의 한글 글자 후보는 실제 간판 문구와 달라 사람이 검토하거나 기각해야 합니다. `photo clues`를 실행하면 추출 문구가 외부 Wikipedia 검색으로 전달되므로 이 검증에서는 실행하지 않았습니다.

재현 방법:

```bash
python -m pip install '.[geo,vision]'
pinboard --data-dir /tmp/osint-pinboard-model-check capabilities
pinboard --data-dir /tmp/osint-pinboard-model-check case create "Model check"
pinboard --data-dir /tmp/osint-pinboard-model-check photo add CASE_ID ./sample.jpg
pinboard --data-dir /tmp/osint-pinboard-model-check photo predict PHOTO_ID
pinboard --data-dir /tmp/osint-pinboard-model-check photo inspect PHOTO_ID
pinboard --data-dir /tmp/osint-pinboard-model-check case show CASE_ID
```

첫 실행에는 모델 파일 다운로드가 필요합니다. `capabilities`가 `true`여도 추론 성공을 뜻하지는 않으므로 두 명령의 응답과 사건의 `runs` 기록을 함께 확인합니다.

## GeoCLIP 소표본 위치 품질 확인

위의 서울시청 사진 한 장과, 촬영 좌표가 `camera` 유형으로 공개된 Wikimedia Commons 사진 9장을 더해 10장을 960px 미리보기로 평가했습니다. 추가 9장은 이번 추론 전에 선정했지만, 서울시청은 이미 위에서 결과를 알고 있던 사진이므로 독립 검증 표본이 아닙니다. 표본은 건축물·거리·표지·실내 등 **인공 환경 중심**이며 자연 풍경은 포함하지 않았습니다. 다운로드한 사진은 EXIF 회전을 적용하고 GPS를 포함한 EXIF를 제거한 JPEG로 변환했습니다. 정답은 파일 페이지의 **Camera location**이며 피사체나 랜드마크 좌표가 아닙니다. 10장 모두 실제 GeoCLIP 1.3.0 모델이 5개 후보를 반환했습니다. 다음 표의 거리는 촬영 좌표와 예측 좌표 사이의 대권 거리입니다.

| 사진 | 장면 | 1순위 거리 (km) | 상위 5개 중 최소 거리 (km) |
| --- | --- | ---: | ---: |
| [Paris Eiffel Tower](https://commons.wikimedia.org/wiki/File:The_Eiffel_Tower_in_Paris.jpg) | 랜드마크 | 0.571 | 0.563 |
| [Sydney Opera House](https://commons.wikimedia.org/wiki/File:The_Sydney_Opera_House._Australia.jpg) | 랜드마크 | 0.132 | 0.023 |
| [Jones Street, New York](https://commons.wikimedia.org/wiki/File:Jones_Street_NYC.jpg) | 거리 | 1.094 | 0.965 |
| [Tokyo Station area building](https://commons.wikimedia.org/wiki/File:Buildings_near_Tokyo_station.jpg) | 거리·건물 | 1.013 | 0.464 |
| [Cape Town sign](https://commons.wikimedia.org/wiki/File:Cape_Town_-_No_lifeguard_on_duty.jpg) | 표지 | 34.767 | 32.010 |
| [Wellington square](https://commons.wikimedia.org/wiki/File:Post_Office_Square_Wellington_New_Zealand_April_2019.jpg) | 거리 | 0.440 | 0.438 |
| [Seoul City Hall](https://commons.wikimedia.org/wiki/File:Front_of_Seoul_city_hall.jpg) | 랜드마크 | 0.956 | 0.096 |
| [Grindelwald station street](https://commons.wikimedia.org/wiki/File:5326_-_Grindelwald_-_Bahnhof_(street).JPG) | 산악 마을 거리 | 14.783 | 0.547 |
| [Singapore hotel interior](https://commons.wikimedia.org/wiki/File:Marina_Bay_Sands_hall_01.jpg) | 실내 | 8253.158 | 3709.303 |
| [Reykjavík building](https://commons.wikimedia.org/wiki/File:Reykjavik_-_panoramio_(13).jpg) | 일반 건물 | 1456.677 | 1456.007 |

- 1순위 거리의 중앙값은 **1.053 km**, 상위 5개 중 최소 거리의 중앙값은 **0.555 km**입니다. 집계는 반올림 전 거리로 계산했습니다.
- 1km 이내는 각각 **4/10**, **7/10**장이고, 25km 이내는 **7/10**, **7/10**장입니다. 200km 이내는 둘 다 **8/10**장입니다.
- 실내와 특징이 적은 건물 사진은 지역조차 크게 빗나갔습니다. 후보가 5개 나왔다는 사실이나 모델 점수만으로 촬영 위치를 확정하면 안 됩니다.

이 표본은 지역·장면 유형을 넓히려고 사람이 고른 작은 편의 표본입니다. 같은 장소의 반복 사진도 포함되지 않으며 Commons의 Camera location 자체가 부정확할 가능성도 있습니다. **일반 사용자 사진의 정확도 추정치가 아닙니다.** GPS가 있는 원본 사진을 그대로 모델에 넣어 GPS를 읽은 결과와 비교한 것도 아닙니다. GeoCLIP의 상위 5개 후보는 상위 100개 검색 결과에서 중복 좌표를 제외한 5개라 서로 다른 지역 5개를 뜻하지 않습니다.

파일 페이지·라이선스·촬영 좌표·입력 해시는 [평가 매니페스트](geoclip-evaluation-manifest.json)에, 각 후보의 좌표·점수·거리와 환경 버전은 [원시 결과](geoclip-evaluation-results.json)에 기록했습니다. 사진 파일은 저장소에 넣지 않았습니다. 같은 입력으로 다시 실행하려면 GeoCLIP 선택 의존성을 설치한 뒤 아래 명령을 사용하세요. 다운로드 시 Wikimedia Commons 서버에 요청이 발생합니다.

```bash
python -m pip install '.[geo]' 'Pillow==13.0.0'
HF_HUB_OFFLINE=1 python scripts/evaluate_geoclip.py --download --output docs/geoclip-evaluation-results.json
```

모델 가중치가 아직 캐시에 없으면 `HF_HUB_OFFLINE=1`을 빼고 실행합니다. 다운로드된 이미지는 기본적으로 `/tmp/osint-geoclip-benchmark/`에 남으며, `--image-dir`로 다른 임시 위치를 지정할 수 있습니다. 썸네일 원본과 EXIF 제거 후 입력 이미지의 SHA-256을 검사하므로 Pillow/libjpeg 버전이 다르면 입력 재인코딩 단계에서 중단될 수 있습니다. 어떤 사진이든 오류가 나면 기존 결과 파일을 덮지 않고 `.failed.json`에 부분 결과를 저장하며 실패 코드로 종료합니다.

## 독립 장면 유형 확인: 새 사진 6장

위의 10장 파일과 분리해, 추론 전에 자연 풍경 4장·야간 거리 1장·실내 1장을 선정하고 촬영 좌표와 입력 이미지 SHA-256을 [고정 매니페스트](geoclip-holdout-manifest.json)에 기록했습니다. Wikimedia Commons의 **Camera location**을 정답으로 사용하고, 사진은 GPS/EXIF를 제거한 JPEG로 입력했습니다. Florence-2 평가를 위한 글자·건물 존재 여부도 모델 결과를 보기 전에 사람이 사진을 보고 기록했습니다. 실내 사진의 글자 존재 여부는 애매해 평가에서 제외했습니다. 두 모델 모두 설치된 실제 가중치로 6장에 추론했으며 오류 없이 끝났습니다. [GeoCLIP 원시 결과](geoclip-holdout-results.json), [Florence-2 원시 결과](florence-holdout-results.json)를 별도로 보존합니다. **최종 검토에서 싱가포르 간판의 수기 전사가 틀렸고 실내 홀의 건물 검출 범주가 모호함을 확인해 두 라벨을 사후 정정했습니다.** 아래 Florence-2의 정확 문자열 지표와 건물 지표는 그 정정 후 집계이며 사전 고정 지표로 해석하면 안 됩니다. 원시 모델 출력은 바꾸지 않았습니다.

| 장면 | 사진 | GeoCLIP 1순위 거리 | 상위 5개 최소 거리 |
| --- | --- | ---: | ---: |
| 자연 | [핀란드 숲](https://commons.wikimedia.org/wiki/File:Forest_Scene.jpg) | 1,567.512 km | 1,391.630 km |
| 자연 | [나이지리아 산](https://commons.wikimedia.org/wiki/File:Mountain_landscape_in_Dry_season.jpg) | 2,952.615 km | 229.373 km |
| 야간 | [싱가포르 거리](https://commons.wikimedia.org/wiki/File:Late_night_street.jpg) | 314.433 km | 16.015 km |
| 실내 | [더블린 실내](https://commons.wikimedia.org/wiki/File:Building_Interior_-_geograph.org.uk_-_7082525.jpg) | 462.193 km | 462.176 km |
| 자연 | [미네소타 설경](https://commons.wikimedia.org/wiki/File:Snowy_Landscape_in_Minnesota.jpg) | 7,420.774 km | 6,636.270 km |
| 자연 | [유타 사막](https://commons.wikimedia.org/wiki/File:20200807_202406_Panoramic_photo_of_a_Utah_desert_landscape_near_sunset_2020-08-07.jpg) | 553.599 km | 433.711 km |

이 6장에서 GeoCLIP 1순위가 25 km 이내인 경우는 **0/6**, 상위 5개 중 가까운 후보가 25 km 이내인 경우는 **1/6**입니다. 1순위 거리 중앙값은 **1,060.555 km**, 상위 5개 최소 거리 중앙값은 **447.944 km**였습니다. 1순위의 90백분위 최근접 순위 값은 **7,420.774 km**입니다. 앞의 건물·거리 중심 10장 결과가 자연 풍경에도 이어지지 않는다는 신호입니다. 매우 작은 편의 표본이므로 전체 정확도 추정치는 아닙니다.

Florence-2의 **이미지 단위** 글자 존재 판정은 평가 가능한 5장 중 **3장**이 사람의 표기와 같았습니다. 글자가 없는 것으로 표기한 숲·설경에 글자 후보를 만들어낸 **거짓 양성 2건**이 있습니다. 외부 건물·건물 객체를 평가 가능한 5장의 건물 존재 판정은 **5/5**였고, 범주가 모호한 실내 홀은 제외했습니다. 싱가포르 사진은 화면에 보이는 `LONGEST POWE…`를 `LONGEST POINT`로 잘못 옮긴 사실을 뒤늦게 발견했습니다. 사후 수정한 가시 문구 `LONGEST POWE`는 Florence-2가 한 영역에서 정확히 반환해 **1/1**입니다. 이 1/1은 사후 정정한 단일 문구의 결과이며 독립적인 OCR 정확도 추정치가 아닙니다. 이 평가는 글자/건물이 있는지의 거친 판단이고, 경계 상자나 모든 문자의 OCR 정확도 평가는 아닙니다. 위치 후보와 시각 단서는 계속 사람의 출처 검토가 필요합니다.

로컬 입력 사진이 `/tmp/osint-geoclip-holdout/`에 있을 때 같은 해시를 확인하며 재실행하려면:

```bash
HF_HUB_OFFLINE=1 PYTHONPATH=. python scripts/evaluate_geoclip.py --manifest docs/geoclip-holdout-manifest.json --image-dir /tmp/osint-geoclip-holdout --output docs/geoclip-holdout-results.json
HF_HUB_OFFLINE=1 PYTHONPATH=. python scripts/evaluate_visual.py --manifest docs/geoclip-holdout-manifest.json --image-dir /tmp/osint-geoclip-holdout --output docs/florence-holdout-results.json
```

입력 사진은 저장소에 포함하지 않았습니다. 직접 다운로드하려면 첫 명령에 `--download`를 추가할 수 있고, 다운로드 중 Wikimedia Commons 서버에 요청이 발생합니다. 이미지 재인코딩 환경이 달라져 해시가 달라지면 평가를 중단합니다.
