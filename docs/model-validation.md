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
