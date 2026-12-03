import { useMemo } from 'react';
import { ReactFlow, Background, BackgroundVariant, Controls, Handle, Position, MarkerType } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { clueText, entityText, methodText } from './api.js';

const tone = { case: '#d8c6c6', photo: '#ef6c73', video: '#e88c79', clue: '#c88990', location: '#e1545c', person: '#f28b8b', person_record: '#f5bebf', place: '#e9ae86', domain: '#c9a7a8', ip: '#c9a7a8', username: '#a99295', email: '#a99295', other: '#ad9fa0' };

function IsometricSymbol({ kind }) {
  const color = tone[kind] || tone.other;
  return <svg viewBox="0 0 90 86" width="76" height="72" aria-hidden="true">
    <ellipse cx="45" cy="77" rx="29" ry="5" fill={color} opacity=".12" />
    <path d="M45 10 72 23 45 36 18 23Z" fill={color} opacity=".88" stroke={color} strokeWidth="1" />
    <path d="M18 23 45 36 45 66 18 53Z" fill={color} opacity=".18" stroke={color} strokeWidth="1.2" />
    <path d="M45 36 72 23 72 53 45 66Z" fill={color} opacity=".34" stroke={color} strokeWidth="1.2" />
    {kind === 'photo' && <><path d="M27 37 39 43 39 55 27 49Z" fill="#1a1113" stroke={color}/><circle cx="31" cy="41" r="2" fill={color}/><path d="m28 48 3-3 3 4 3-2" stroke={color} fill="none" /></>}
    {kind === 'video' && <><path d="M24 36h15v16H24z" fill="#1a1113" stroke={color}/><path d="m29 40 7 4-7 4z" fill={color}/><path d="M25 39h13M25 49h13" stroke={color} strokeWidth=".8"/></>}
    {kind === 'location' && <><path d="M52 40c0-8 11-8 11 0 0 5-5.5 10-5.5 10S52 45 52 40Z" fill="#1a1113" stroke={color}/><circle cx="57.5" cy="39" r="2" fill={color}/></>}
    {kind === 'clue' && <><path d="m25 36 12 6m-12 1 12 6m-12 1 8 4" stroke={color} strokeWidth="2"/><path d="m53 43 12-6m-12 13 12-6" stroke={color} strokeWidth="2"/></>}
    {kind === 'case' && <><path d="m26 37 12 6v11l-12-6Zm28 7 12-6v11l-12 6Z" fill="#1a1113" stroke={color}/><path d="m28 42 7 3m20 3 7-3" stroke={color}/></>}
    {!['case','photo','video','location','clue'].includes(kind) && <><path d="m25 36 12 6m-12 1 12 6m-12 1 12 6m17-13 12-6m-12 13 12-6" stroke={color} strokeWidth="1.6"/><circle cx="58" cy="52" r="2" fill={color}/></>}
  </svg>;
}

function NodeView({ data, selected }) {
  return <div className={`graph-node ${selected ? 'is-selected' : ''}`} style={{ '--node-color': tone[data.kind] || tone.other }}>
    <Handle type="target" position={Position.Left} className="graph-handle" />
    <div className="node-art"><IsometricSymbol kind={data.kind} /></div>
    <div className="node-info"><span>{data.typeLabel}</span><strong title={data.label}>{data.label}</strong><small>{data.meta}</small></div>
    <Handle type="source" position={Position.Right} className="graph-handle" />
  </div>;
}

const nodeTypes = { object: NodeView };

function graphData(snapshot) {
  if (!snapshot) return { nodes: [], edges: [] };
  const nodes = [];
  const edges = [];
  const caseId = `case:${snapshot.case.id}`;
  nodes.push({ id: caseId, type: 'object', position: { x: 24, y: 170 }, data: { kind: 'case', typeLabel: 'CASE FILE', label: snapshot.case.title, meta: 'Investigation' } });
  const entityById = new Map(snapshot.entities.map(e => [e.id, e]));
  const photos = snapshot.photos || [];
  const videos = snapshot.videos || [];
  const photoIds = new Set(photos.map(p => p.entity_id));
  const videoIds = new Set(videos.map(v => v.entity_id));
  const lane = { photo: [], clue: [], location: [], entity: [] };
  videos.forEach(video => lane.photo.push({ id: `video:${video.id}`, data: { kind: 'video', typeLabel: 'VIDEO EVIDENCE', label: video.original_name, meta: `${video.metadata.duration_seconds}s · ${(snapshot.video_frames || []).filter(frame => frame.video_id === video.id).length} sampled frames` }, ref: video }));
  photos.forEach((photo) => lane.photo.push({ id: `photo:${photo.id}`, data: { kind: 'photo', typeLabel: 'PHOTO EVIDENCE', label: photo.display_name || photo.original_name, meta: photo.ocr_text ? 'OCR text found' : 'Source image' }, ref: photo }));
  (snapshot.visual_clues || []).forEach(clue => lane.clue.push({ id: `clue:${clue.id}`, data: { kind: 'clue', typeLabel: clueText[clue.kind] || 'Visual clue', label: clue.label, meta: clue.review_status === 'confirmed' ? 'Confirmed clue' : clue.review_status === 'rejected' ? 'Rejected clue' : 'Review pending' }, ref: clue }));
  (snapshot.locations || []).forEach(loc => lane.location.push({ id: `location:${loc.id}`, data: { kind: 'location', typeLabel: methodText[loc.method] || 'Location candidate', label: loc.label || `${loc.latitude.toFixed(3)}, ${loc.longitude.toFixed(3)}`, meta: loc.source_visual_clue_review_status === 'rejected' ? 'Source clue rejected' : loc.source_visual_clue_review_status === 'missing' ? 'Source clue missing' : loc.review_status === 'confirmed' ? 'Confirmed candidate' : 'Location candidate' }, ref: loc }));
  (snapshot.entities || []).filter(entity => !photoIds.has(entity.id) && !videoIds.has(entity.id)).forEach(entity => lane.entity.push({ id: `entity:${entity.id}`, data: { kind: tone[entity.type] ? entity.type : 'other', typeLabel: entityText[entity.type] || entity.type, label: entity.label || entity.value, meta: entity.review_status === 'confirmed' ? 'Confirmed entity' : 'Public source' }, ref: entity }));
  (snapshot.person_records || []).forEach(person => lane.entity.push({ id: `person:${person.id}`, data: { kind: 'person_record', typeLabel: 'PERSON RECORD', label: person.display_name, meta: person.distinguishing_details }, ref: person }));
  const cols = [{ name: 'photo', x: 250 }, { name: 'clue', x: 490 }, { name: 'location', x: 730 }, { name: 'entity', x: 490 }];
  cols.forEach(({ name, x }) => lane[name].forEach((node, index) => nodes.push({ ...node, type: 'object', position: { x, y: name === 'entity' ? 360 + index * 102 : 24 + index * 102 } })));
  photos.forEach(photo => {
    edges.push({ id: `contains:${photo.id}`, source: caseId, target: `photo:${photo.id}`, style: { strokeDasharray: '4 5', stroke: '#766367' } });
  });
  videos.forEach(video => edges.push({ id: `contains-video:${video.id}`, source: caseId, target: `video:${video.id}`, style: { strokeDasharray: '4 5', stroke: '#766367' } }));
  (snapshot.video_frames || []).forEach(frame => edges.push({ id: `frame:${frame.video_id}:${frame.ordinal}`, source: `video:${frame.video_id}`, target: `photo:${frame.photo_id}`, label: `${frame.offset_seconds.toFixed(2)}s`, style: { stroke: '#df867c' } }));
  lane.entity.forEach(({ id }) => edges.push({ id: `contains:${id}`, source: caseId, target: id, style: { strokeDasharray: '4 5', stroke: '#766367' } }));
  const photoIdByEntity = new Map(photos.map(photo => [photo.entity_id, photo.id]));
  const videoIdByEntity = new Map(videos.map(video => [video.entity_id, video.id]));
  (snapshot.visual_clues || []).forEach(clue => edges.push({ id: `photo-clue:${clue.id}`, source: `photo:${clue.photo_id}`, target: `clue:${clue.id}`, style: { stroke: '#a86d73' } }));
  (snapshot.locations || []).forEach(loc => {
    const sourceClue = loc.evidence?.visual_clue_id;
    edges.push({ id: `photo-loc:${loc.id}`, source: sourceClue ? `clue:${sourceClue}` : `photo:${loc.photo_id}`, target: `location:${loc.id}`, style: { stroke: '#c88b8f' } });
  });
  (snapshot.links || []).forEach(link => {
    if (link.relation === 'sampled_frame') return;
    const source = photoIds.has(link.source_id) ? `photo:${photoIdByEntity.get(link.source_id)}` : videoIds.has(link.source_id) ? `video:${videoIdByEntity.get(link.source_id)}` : `entity:${link.source_id}`;
    const target = photoIds.has(link.target_id) ? `photo:${photoIdByEntity.get(link.target_id)}` : videoIds.has(link.target_id) ? `video:${videoIdByEntity.get(link.target_id)}` : `entity:${link.target_id}`;
    if (entityById.has(link.source_id) && entityById.has(link.target_id)) edges.push({ id: `link:${link.id}`, source, target, label: link.relation, style: { stroke: '#d96b73' } });
  });
  (snapshot.profile_matches || []).forEach(match => edges.push({
    id: `profile-match:${match.id}`, source: `person:${match.person_id}`, target: `entity:${match.profile_id}`,
    label: `PROFILE · ${match.review_status.toUpperCase()}`,
    style: { stroke: match.review_status === 'confirmed' ? '#ed626a' : match.review_status === 'rejected' ? '#756266' : '#b68a8e', strokeDasharray: match.review_status === 'unreviewed' ? '5 4' : undefined },
  }));
  (snapshot.relationship_claims || []).forEach(claim => edges.push({
    id: `claim:${claim.id}`, source: `person:${claim.source_person_id}`,
    target: claim.target_person_id ? `person:${claim.target_person_id}` : `entity:${claim.target_entity_id}`,
    label: `SOURCE CLAIM: ${claim.relation.replaceAll('_', ' ').toUpperCase()} · ${claim.review_status === 'confirmed' ? 'SOURCE REVIEWED' : claim.review_status.toUpperCase()}`,
    style: { stroke: claim.review_status === 'confirmed' ? '#ed626a' : claim.review_status === 'rejected' ? '#756266' : '#c79373', strokeDasharray: '5 4' },
  }));
  return { nodes, edges: edges.filter(e => nodes.some(n => n.id === e.source) && nodes.some(n => n.id === e.target)).map(edge => ({ ...edge, type: 'smoothstep', markerEnd: { type: MarkerType.ArrowClosed, color: edge.style?.stroke || '#766367' } })) };
}

export default function InvestigationGraph({ snapshot, onSelect }) {
  const { nodes, edges } = useMemo(() => graphData(snapshot), [snapshot]);
  if (!nodes.length) return <div className="graph-empty">Select a case to view its network.</div>;
  return <div className="graph-surface">
    <div className="graph-lane-labels"><span>CASE</span><span>SOURCE</span><span>CLUE</span><span>LOCATION</span></div>
    <ReactFlow key={snapshot.case.id} nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.14, maxZoom: 1 }} minZoom={0.3} maxZoom={1.6} nodesConnectable={false} elementsSelectable onNodeClick={(_, node) => onSelect(node.id)} onEdgeClick={(_, edge) => { if (edge.id.startsWith('claim:')) onSelect(edge.id); }} proOptions={{ hideAttribution: false }}>
      <Background variant={BackgroundVariant.Dots} color="#3a292c" gap={22} size={1} />
      <Controls showInteractive={false} />
    </ReactFlow>
  </div>;
}
