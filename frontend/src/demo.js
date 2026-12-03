const created = '2026-12-03T09:20:00+09:00';

export const demoCases = [
  { id: 'demo-case', title: 'Urban street photo inquiry', notes: 'Illustrative case for interface preview. This is not real investigative data.', created_at: created, updated_at: created },
];

export const demoSnapshot = {
  case: demoCases[0],
  entities: [
    { id: 'photo-entity', type: 'photo', value: 'demo-photo', label: 'street-photo-01.jpg', review_status: 'unreviewed', created_at: created },
    { id: 'domain-entity', type: 'domain', value: 'sample.example', label: 'sample.example', review_status: 'unreviewed', created_at: created },
    { id: 'user-entity', type: 'username', value: 'urban_observer', label: 'urban_observer', review_status: 'confirmed', created_at: created },
  ],
  observations: [
    { id: 'ob-1', entity_id: 'photo-entity', source: 'local_file', claim: 'Photo imported', captured_at: created, data: {} },
    { id: 'ob-2', entity_id: 'domain-entity', source: 'manual', claim: 'Public source recorded by investigator', captured_at: created, data: {} },
  ],
  links: [{ id: 'link-1', source_id: 'user-entity', target_id: 'domain-entity', relation: 'Related account', created_at: created }],
  person_records: [],
  profile_matches: [],
  relationship_claims: [],
  social_suggestions: [],
  solar_checks: [],
  location_comparisons: [{ photo_id: 'demo-photo', latest_solar_check_id: null, candidates: [
    { location_id: 'loc-2', review_order: 1, source_types: ['GeoCLIP'], source_concerns: [], source_review_status: null, gps_distance_km: null, model_distance_km: 0, solar_check_id: null, solar_result: null, solar_compared: false, model_score: 0.42 },
    { location_id: 'loc-1', review_order: 2, source_types: ['Wikipedia place clue'], source_concerns: ['More than 25 km from every GeoCLIP alternative'], source_review_status: null, gps_distance_km: null, model_distance_km: 325.111, solar_check_id: null, solar_result: null, solar_compared: false, model_score: null },
    { location_id: 'loc-3', review_order: 3, source_types: [], source_concerns: ['More than 25 km from every GeoCLIP alternative'], source_review_status: null, gps_distance_km: null, model_distance_km: 588.214, solar_check_id: null, solar_result: null, solar_compared: false, model_score: null },
  ] }],
  photos: [{ id: 'demo-photo', entity_id: 'photo-entity', original_name: 'street-photo-01.jpg', mime: 'image/jpeg', size: 1840234, metadata: { Make: 'Demo camera' }, ocr_text: 'CENTRAL STATION', ocr_status: 'ok', created_at: created }],
  visual_clues: [
    { id: 'clue-1', photo_id: 'demo-photo', kind: 'storefront_sign', label: 'CENTRAL STATION', bbox: [120, 80, 380, 160], review_status: 'unreviewed', evidence: { model: 'illustrative' }, created_at: created },
    { id: 'clue-2', photo_id: 'demo-photo', kind: 'building', label: 'Glass facade and arched entrance', bbox: [75, 25, 510, 420], review_status: 'unreviewed', evidence: { model: 'illustrative' }, created_at: created },
  ],
  locations: [
    { id: 'loc-1', photo_id: 'demo-photo', latitude: 37.5665, longitude: 126.978, label: 'Seoul City Hall area', method: 'ocr_wikipedia', score: null, review_status: 'unreviewed', evidence: { phrase: 'CENTRAL STATION', note: 'Text-match candidate; capture site unverified' }, created_at: created },
    { id: 'loc-2', photo_id: 'demo-photo', latitude: 35.1796, longitude: 129.0756, label: 'Central Busan', method: 'geoclip', score: 0.42, review_status: 'unreviewed', evidence: { model: 'illustrative', note: 'Score is a ranking signal, not a probability' }, created_at: created },
    { id: 'loc-3', photo_id: 'demo-photo', latitude: 34.6937, longitude: 135.5023, label: 'Central Osaka', method: 'manual', score: null, review_status: 'rejected', evidence: { note: 'Illustrative manual comparison' }, created_at: created },
  ],
  runs: [{ id: 'run-1', provider: 'geoclip', status: 'ok', message: '3 candidates', started_at: created, finished_at: created }],
};
