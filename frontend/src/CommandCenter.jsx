import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, ArrowDownToLine, ArrowLeft, ArrowRight, Camera, Check, ChevronDown, CircleDot, Compass, Crosshair, Database, Film, FileImage, FileSearch, GitBranch, Globe2, ImagePlus, Info, Layers3, Link2, LoaderCircle, LockKeyhole, MapPin, Network, Pencil, Plus, Radar, RefreshCcw, Search, ShieldCheck, Sparkles, Trash2, Upload, Users, X } from 'lucide-react';
import { api, clueText, entityText, jsonBody, methodText, statusText } from './api.js';
import { demoCases, demoSnapshot } from './demo.js';

const StageGlobe = lazy(() => import('./StageGlobe.jsx'));
const InvestigationGraph = lazy(() => import('./InvestigationGraph.jsx'));
const DetailMap = lazy(() => import('./DetailMap.jsx'));

class LoadBoundary extends Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <div className="cc-deferred-state" role="alert"><strong>{this.props.label} could not load</strong><p>Reload this page to try again.</p><button onClick={() => window.location.reload()}><RefreshCcw size={14}/> Reload page</button></div>;
    return this.props.children;
  }
}

function DeferredView({ label, children }) {
  return <LoadBoundary label={label}><Suspense fallback={<div className="cc-deferred-state" role="status"><LoaderCircle size={18} className="cc-spin"/><span>Loading {label.toLowerCase()}…</span></div>}>{children}</Suspense></LoadBoundary>;
}

const modes = [
  { id: 'overview', text: 'OVERVIEW', icon: Radar },
  { id: 'globe', text: 'GLOBE', icon: Globe2 },
  { id: 'graph', text: 'NETWORK', icon: GitBranch },
  { id: 'people', text: 'PEOPLE', icon: Users },
  { id: 'photos', text: 'PHOTOS', icon: Camera },
  { id: 'videos', text: 'VIDEOS', icon: Film },
  { id: 'activity', text: 'ACTIVITY', icon: Activity },
];
const layerNames = { exif: 'EXIF GPS', plonk: 'PLONK MODEL', geoclip: 'GEOCLIP MODEL', document: 'PLACE CLUES', street_reference: 'STREET IMAGES', manual: 'MANUAL POINTS' };
const layerColors = { exif: '#f1c4c4', geoclip: '#ef5059', plonk: '#db827c', document: '#bd858b', street_reference: '#c26868', manual: '#d7a4a4' };
const personSources = [
  ['wikidata_people', 'Wikidata'],
  ['openalex_people', 'OpenAlex'],
  ['github_people', 'GitHub'],
  ['bluesky_people', 'Bluesky'],
  ['x_web_people', 'X · web index'],
  ['instagram_web_people', 'Instagram · web index'],
  ['facebook_web_people', 'Facebook · web index'],
];
const publicSocialLinks = query => [
  ['X', `https://x.com/search?q=${encodeURIComponent(query)}&f=user`],
  ['Instagram', `https://www.instagram.com/explore/search/keyword/?q=${encodeURIComponent(query)}`],
  ['Facebook', `https://www.facebook.com/search/people/?q=${encodeURIComponent(query)}`],
  ['Bluesky', `https://bsky.app/search?q=${encodeURIComponent(query)}`],
];
function SocialSearchLinks({ query }) { return <span>{publicSocialLinks(query).map(([label, url], index) => <span key={label}>{index > 0 ? ' · ' : ''}<a href={url} target="_blank" rel="noreferrer">Search {label} ↗</a></span>)}</span>; }
const bucket = method => ['ocr_wikipedia', 'visual_wikipedia', 'ocr_osm', 'visual_osm'].includes(method) ? 'document' : method;
const stamp = value => { const date = new Date(value); return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('en-US', { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date); };
const jsonSummary = object => Object.entries(object || {}).map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`).join(' · ');
const metadataField = (metadata, ...names) => {
  for (const name of names) {
    const found = Object.entries(metadata || {}).find(([key, value]) => (key === name || key.endsWith(`:${name}`)) && value != null && String(value).trim());
    if (found) return String(found[1]);
  }
  return null;
};

function PhotoMetadata({ photo, locations }) {
  const metadata = photo.metadata || {};
  const gps = locations.find(item => item.photo_id === photo.id && item.method === 'exif');
  const captured = metadataField(metadata, 'DateTimeOriginal', 'CreateDate');
  const camera = [metadataField(metadata, 'Make'), metadataField(metadata, 'Model')].filter(Boolean).join(' ');
  const format = metadataField(metadata, 'format', 'FileType') || photo.mime;
  const width = metadataField(metadata, 'width', 'ImageWidth');
  const height = metadataField(metadata, 'height', 'ImageHeight');
  return <section className="cc-record-evidence cc-photo-metadata">
    <span>FILE METADATA</span>
    <div><span>Embedded GPS</span><strong>{gps ? `${gps.latitude.toFixed(6)}, ${gps.longitude.toFixed(6)}` : 'Not embedded'}</strong></div>
    <div><span>Capture time</span><strong>{captured || 'Not embedded'}</strong></div>
    <div><span>Camera</span><strong>{camera || 'Not embedded'}</strong></div>
    <div><span>File</span><strong>{format}{width && height ? ` · ${width} × ${height}` : ''}</strong></div>
    {!gps && !captured && !camera && <p>No EXIF GPS, capture time, or camera information was found in this uploaded file.</p>}
    <details><summary>All stored metadata fields</summary><pre>{JSON.stringify(metadata, null, 2)}</pre></details>
  </section>;
}

function useUtcClock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const timer = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(timer); }, []);
  return now.toISOString().slice(11, 19) + ' UTC';
}

function Status({ value }) { return <span className={`cc-status ${value || 'unreviewed'}`}>{statusText[value] || 'Unreviewed'}</span>; }

function PeopleView({ people, personRecords, profileMatches, relationshipClaims, socialSuggestions, accountChecks, profilesById, placesById, personProfiles, observations, onLookup, onScan, onReviewSocial, onSelect, onManage }) {
  const sourceFor = profile => observations.find(item => item.entity_id === profile.id && item.data?.match_basis) || observations.find(item => item.entity_id === profile.id && item.source_url);
  const isAccount = source => Boolean(source?.data?.platform || ['GitHub', 'Bluesky', 'X'].includes(source?.source));
  const candidateRow = profile => {
    const source = sourceFor(profile);
    const basis = source?.data?.match_basis === 'listed_social_identifier' ? 'Directory-listed handle' : source?.data?.match_basis === 'indexed_title_name' ? 'Indexed page title' : source?.data?.match_basis === 'username_candidate_presence' ? 'Username exists · owner unknown' : source?.data?.match_basis === 'manual_profile_import' ? 'Manually imported · owner unknown' : 'Matching display name';
    return <button key={profile.id} onClick={() => onSelect(`entity:${profile.id}`)}>
      <span><strong>{profile.label || profile.value}</strong><small>{source?.source || 'Public source'} · {basis}</small></span>
      <Status value={profile.review_status}/><ArrowRight size={14}/>
    </button>;
  };
  return <div className="cc-content-view cc-people-view">
    <div className="cc-content-head cc-people-head"><h1>People and public profiles</h1><div className="cc-person-head-actions"><button onClick={() => onManage('personRecord')}><Plus size={15}/> Add person record</button><button onClick={() => onManage('entity', { type: 'place' })}><MapPin size={15}/> Add place</button><button onClick={() => onLookup()}><Users size={15}/> Search a name</button><button onClick={() => onManage('accountCheck')}><Search size={15}/> Check handles</button><button onClick={() => onManage('profileImport')}><Link2 size={15}/> Import profile</button><button onClick={onScan}><Search size={15}/> Scan public posts</button></div></div>
    <p>Keep people with the same name in separate records. Link public profiles and source-backed relationship claims to one person at a time.</p>
    <div className="cc-person-section-title"><h2>Distinct person records</h2><span>{personRecords.length}</span></div>
    {personRecords.length ? <div className="cc-person-list">{personRecords.map(person => {
      const matches = profileMatches.filter(item => item.person_id === person.id);
      const claims = relationshipClaims.filter(item => item.source_person_id === person.id);
      return <section className="cc-person-card cc-distinct-person" key={person.id}>
        <div className="cc-person-card-head"><div><h2>{person.display_name}</h2><small>{person.distinguishing_details}</small><small><SocialSearchLinks query={person.display_name}/></small></div><div className="cc-person-head-actions"><button onClick={() => onManage('relationshipClaim', person)}><GitBranch size={14}/> Add claim</button><button onClick={() => onManage('profileMatch', person)}><Link2 size={14}/> Link profile</button></div></div>
        <div className="cc-person-group"><h3>Relationship claims <span>{claims.length}</span></h3><div className="cc-person-candidates">{claims.length ? claims.map(claim => {
          const target = claim.target_person_id ? personRecords.find(item => item.id === claim.target_person_id) : placesById.get(claim.target_entity_id);
          return <button key={claim.id} onClick={() => onSelect(`claim:${claim.id}`)}><span><strong>{claim.relation.replaceAll('_', ' ')} · {target?.display_name || target?.label || target?.value || 'Missing target'}</strong><small>{claim.source_excerpt}</small></span><Status value={claim.review_status}/><ArrowRight size={14}/></button>;
        }) : <p>No sourced relationship claims for this person.</p>}</div></div>
        <div className="cc-person-candidates">{matches.length ? matches.map(match => {
          const profile = profilesById.get(match.profile_id);
          return <button key={match.id} onClick={() => onSelect(`match:${match.id}`)}><span><strong>{profile?.label || profile?.value || 'Deleted profile'}</strong><small>{match.evidence}</small></span><Status value={match.review_status}/><ArrowRight size={14}/></button>;
        }) : <p>No profiles linked to this person. Add a public profile and record why it might belong here.</p>}</div>
        <button className="cc-person-detail" onClick={() => onSelect(`person:${person.id}`)}>View person record <ArrowRight size={14}/></button>
      </section>;
    })}</div> : <div className="cc-content-empty cc-person-record-empty"><Users size={30}/><strong>No distinct people recorded</strong><p>Add one record per person, including a detail that distinguishes people with the same name.</p><button onClick={() => onManage('personRecord')}>Add person record <ArrowRight size={15}/></button></div>}
    <div className="cc-person-section-title"><h2>Public post suggestions</h2><span>{socialSuggestions.length}</span></div>
    <p>Explicit Bluesky handle scans return recent public posts matching your phrase. Wording hints do not identify an account owner or prove a relationship.</p>
    {socialSuggestions.length ? <div className="cc-social-list">{socialSuggestions.map(suggestion => <article key={suggestion.id} className="cc-social-card"><div className="cc-social-head"><strong>@{suggestion.account_handle}</strong><Status value={suggestion.review_status}/></div><small>{suggestion.language_hint} · matched “{suggestion.query_term}” · {suggestion.published_at ? `post-reported ${stamp(suggestion.published_at)}` : 'date unknown'}</small><p>{suggestion.excerpt}</p><div className="cc-social-actions"><a href={suggestion.post_url} target="_blank" rel="noreferrer">Open source ↗</a><button onClick={() => onManage('socialClaim', suggestion)} disabled={!personRecords.length}>Draft claim</button><button onClick={() => onReviewSocial(suggestion.id, suggestion.review_status === 'dismissed' ? 'unreviewed' : 'dismissed')}>{suggestion.review_status === 'dismissed' ? 'Restore' : 'Dismiss'}</button></div></article>)}</div> : <div className="cc-person-candidates"><p>No public post suggestions saved. Scan a chosen handle and phrase to collect source links.</p></div>}
    <div className="cc-person-section-title"><h2>Name searches · shared leads</h2><span>{people.length}</span></div>
    {people.length ? <div className="cc-person-list">{people.map(person => {
      const profiles = personProfiles(person.id);
      const checks = accountChecks.filter(item => item.subject_id === person.id).slice(-12).reverse();
      const accounts = profiles.filter(profile => isAccount(sourceFor(profile)));
      const records = profiles.filter(profile => !isAccount(sourceFor(profile)));
      return <section className="cc-person-card" key={person.id}>
        <div className="cc-person-card-head"><div><h2>{person.label || person.value}</h2><small>{profiles.length} public profile candidates · name search {person.id.slice(0,8)}</small><small><SocialSearchLinks query={person.value}/></small></div><div className="cc-person-head-actions"><button onClick={() => onLookup(person)}><RefreshCcw size={14}/> Search again</button><button onClick={() => onManage('accountCheck', person)}><Search size={14}/> Check handles</button><button onClick={() => onManage('profileImport', person)}><Link2 size={14}/> Import profile</button></div></div>
        {checks.length > 0 && <div className="cc-person-group"><h3>Account checks <span>{checks.length}</span></h3><div className="cc-person-candidates">{checks.map(check => <div className="cc-account-check" key={check.id}><span><strong>{check.site} · @{check.handle}</strong><small>{check.reason} · {stamp(check.checked_at)}</small></span><em className={check.status}>{check.status.replaceAll('_', ' ')}</em>{check.profile_url && <a href={check.profile_url} target="_blank" rel="noreferrer">Open ↗</a>}</div>)}</div></div>}
        {profiles.length ? <>
          {accounts.length > 0 && <div className="cc-person-group"><h3>Accounts <span>{accounts.length}</span></h3><div className="cc-person-candidates">{accounts.map(candidateRow)}</div></div>}
          {records.length > 0 && <div className="cc-person-group"><h3>Reference records <span>{records.length}</span></h3><div className="cc-person-candidates">{records.map(candidateRow)}</div></div>}
        </> : <p className="cc-person-empty">No profiles saved. Check the source status at left, then search again if needed.</p>}
        <button className="cc-person-detail" onClick={() => onSelect(`entity:${person.id}`)}>View name search <ArrowRight size={14}/></button>
      </section>;
    })}</div> : <div className="cc-content-empty"><Users size={30}/><strong>No names searched yet</strong><p>Search a name to collect public account and reference candidates.</p><button onClick={() => onLookup()}>Search a name <ArrowRight size={15}/></button></div>}
  </div>;
}

function PeopleQueue({ claims, matches, profiles, people, placesById, onSelect }) {
  return <div className="cc-right-scroll cc-people-queue">
    <div className="cc-section-head"><span>RELATIONSHIP CLAIMS</span><b>{claims.length}</b></div>
    {claims.length ? claims.slice(0, 8).map(claim => { const person = people.find(item => item.id === claim.source_person_id); const target = claim.target_person_id ? people.find(item => item.id === claim.target_person_id) : placesById.get(claim.target_entity_id); return <button className="cc-candidate" key={claim.id} onClick={() => onSelect(`claim:${claim.id}`)}><GitBranch size={15}/><span><strong>{person?.display_name || 'Person'} · {claim.relation.replaceAll('_', ' ')} · {target?.display_name || target?.label || target?.value || 'Place'}</strong><small>Review the cited source</small></span><ArrowRight size={14}/></button>; }) : <p className="cc-rail-empty">No relationship claims awaiting review.</p>}
    {claims.length > 8 && <p className="cc-rail-empty">{claims.length - 8} more claims are listed in PEOPLE.</p>}
    <div className="cc-section-head with-margin"><span>PERSON–PROFILE LINKS</span><b>{matches.length}</b></div>
    {matches.length ? matches.slice(0, 8).map(match => <button className="cc-candidate" key={match.id} onClick={() => onSelect(`match:${match.id}`)}><Link2 size={15}/><span><strong>{match.person?.display_name || 'Person record'} · {match.person?.distinguishing_details || 'Unknown details'}</strong><small>{match.profile?.label || match.profile?.value || 'Public profile'} · review this link</small></span><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No person–profile links awaiting review.</p>}
    {matches.length > 8 && <p className="cc-rail-empty">{matches.length - 8} more links are listed in the PEOPLE view.</p>}
    <div className="cc-section-head with-margin"><span>NAME SEARCH LEADS</span><b>{profiles.length}</b></div>
    {profiles.length ? profiles.slice(0, 8).map(profile => <button className="cc-candidate" key={profile.id} onClick={() => onSelect(`entity:${profile.id}`)}><Users size={15}/><span><strong>{profile.label || profile.value}</strong><small>Review the public profile record</small></span><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No unreviewed name search leads in this case.</p>}
    {profiles.length > 8 && <p className="cc-rail-empty">{profiles.length - 8} more leads are listed in the PEOPLE view.</p>}
    <div className="cc-right-note"><ShieldCheck size={16}/><p>A shared name or a directory-listed handle is a lead. Check the original source before associating it with anyone.</p></div>
  </div>;
}

function PhotoImage({ photo, token, demo }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!photo || demo || !token) return;
    let active = true;
    let objectUrl = '';
    api(`/api/photos/${photo.id}/file`, token, { raw: true }).then(response => response.blob()).then(blob => {
      if (!active) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(() => setUrl(''));
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [photo?.id, token, demo]);
  return url ? <img src={url} alt={photo.display_name || photo.original_name} /> : <div className="cc-photo-empty"><FileImage size={30} strokeWidth={1.2}/><span>{demo ? 'ILLUSTRATIVE RECORD' : 'IMAGE PREVIEW'}</span></div>;
}

function VideoPlayer({ video, token, demo }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!video || demo || !token) return;
    let active = true;
    let objectUrl = '';
    api(`/api/videos/${video.id}/file`, token, { raw: true }).then(response => response.blob()).then(blob => {
      if (!active) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(() => setUrl(''));
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [video?.id, token, demo]);
  return url ? <video src={url} controls preload="metadata" aria-label={video.original_name}/> : <div className="cc-photo-empty"><Film size={30}/><span>LOADING VIDEO</span></div>;
}

function LocationComparison({ photo, snapshot, onSelect }) {
  if (!photo) return null;
  const comparison = (snapshot.location_comparisons || []).find(item => item.photo_id === photo.id);
  const candidates = comparison?.candidates || [];
  const linkedClueIds = new Set(snapshot.locations.filter(item => item.photo_id === photo.id).map(item => item.evidence?.visual_clue_id).filter(Boolean));
  const unlocatedClues = (snapshot.visual_clues || []).filter(item => item.photo_id === photo.id && !linkedClueIds.has(item.id));
  return <section className="cc-location-comparison" aria-label="Location evidence comparison">
    <div className="cc-section-head"><span>LOCATION EVIDENCE / {photo.display_name || photo.original_name}</span><b>{candidates.length} CANDIDATES</b></div>
    <p>Review order counts distinct signal types; it is not a location probability. Distances only show spatial separation. Wikipedia may point to a landmark rather than the camera.</p>
    {comparison?.latest_model_status && comparison.latest_model_status !== 'ok' && <p>Latest GeoCLIP run: {comparison.latest_model_status}. Older model coordinates remain in the case for audit and are excluded from the current comparison.</p>}
    {comparison?.latest_plonk_status && comparison.latest_plonk_status !== 'ok' && <p>Latest PLONK run: {comparison.latest_plonk_status}. Older PLONK coordinates remain for audit and are excluded from the current comparison.</p>}
    {!candidates.length ? <p>No saved location candidates to compare yet.</p> : <div className="cc-comparison-list">{candidates.map(item => {
      const location = snapshot.locations.find(loc => loc.id === item.location_id);
      if (!location) return null;
      const solar = item.solar_result;
      return <button key={item.location_id} className="cc-comparison-row" onClick={() => onSelect(location)}>
        <div className="cc-comparison-primary"><b>{String(item.review_order).padStart(2, '0')}</b><span><strong>{location.label || `${location.latitude.toFixed(4)}, ${location.longitude.toFixed(4)}`}</strong><small>{location.nearby_place ? `Nearest listed city: ${location.nearby_place.display_name} · ${location.nearby_place.distance_km} km` : methodText[location.method]} · {location.latitude.toFixed(5)}, {location.longitude.toFixed(5)}</small></span><Status value={location.review_status}/><ArrowRight size={15}/></div>
        <div className="cc-comparison-signals"><span>GPS {item.gps_distance_km == null ? location.method === 'exif' ? 'source coordinate' : '—' : `${item.gps_distance_km} km`}</span><span>Model {item.model_distance_km == null ? item.source_types.some(type => ['GeoCLIP', 'PLONK'].includes(type)) ? 'current alternative' : '—' : `${item.model_distance_km} km`}{item.model_score != null ? ` · score ${item.model_score.toFixed(3)}` : ''}</span><span>Shadow {solar ? solar.status.replaceAll('_', ' ') : item.solar_check_id ? 'not compared in latest check' : 'not checked'}</span></div>
        {item.source_types.length > 0 && <small className="cc-comparison-support">Signals: {item.source_types.join(' · ')}</small>}
        {item.source_review_status && <small className="cc-comparison-support">Visual source: {item.source_review_status}</small>}
        {item.source_concerns.length > 0 && <small className="cc-comparison-concerns">Review: {item.source_concerns.join(' · ')}</small>}
      </button>;
    })}</div>}
    {(photo.ocr_text?.trim() || unlocatedClues.length > 0) && <div className="cc-unlocated-clues"><strong>CLUES WITHOUT COORDINATES</strong><p>These clues cannot be compared by distance. Review them in the photo record or search for a source location.</p>{photo.ocr_text?.trim() && <div><b>Photo OCR</b><span>{photo.ocr_text.trim().slice(0, 320)}{photo.ocr_text.trim().length > 320 ? '…' : ''}</span></div>}{unlocatedClues.map(clue => <div key={clue.id}><b>{clueText[clue.kind] || clue.kind} · {statusText[clue.review_status] || 'Unreviewed'}</b><span>{clue.label}</span></div>)}</div>}
    <small>Near: ≤1 km. Spatial difference: &gt;25 km. These are review aids, not automatic accept/reject rules.</small>
  </section>;
}

function ShadowAnnotator({ photoId, token, demo, onChange }) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [points, setPoints] = useState({});
  const [active, setActive] = useState('top');
  const [zoom, setZoom] = useState(100);
  const [imageSize, setImageSize] = useState(null);
  useEffect(() => {
    setPoints({}); onChange(null); setUrl(''); setError(''); setImageSize(null);
    if (!photoId || demo || !token) return;
    let live = true;
    let objectUrl = '';
    api(`/api/photos/${photoId}/oriented-image`, token, { raw: true }).then(response => response.blob()).then(blob => {
      if (!live) return;
      objectUrl = URL.createObjectURL(blob); setUrl(objectUrl);
    }).catch(failure => { if (live) setError(failure.message); });
    return () => { live = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [photoId, token, demo]);
  const labels = { top: 'Object top', base: 'Object base', tip: 'Shadow tip' };
  const pixelLength = (first, second) => points[first] && points[second] && imageSize ? Math.hypot(
    (points[first].x - points[second].x) * imageSize.width,
    (points[first].y - points[second].y) * imageSize.height).toFixed(1) : '—';
  const choose = (event) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const next = { ...points, [active]: { x: Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)), y: Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)) } };
    setPoints(next); onChange(Object.keys(next).length === 3 ? { points: next } : null);
    setActive(active === 'top' ? 'base' : active === 'base' ? 'tip' : active);
  };
  return <div className="cc-shadow-annotator"><div className="cc-shadow-tools"><strong>Mark photo geometry</strong><label>Zoom <input type="range" min="100" max="250" step="25" value={zoom} onChange={event => setZoom(Number(event.target.value))}/>{zoom}%</label></div>
    <div className="cc-shadow-markers">{Object.entries(labels).map(([name, label]) => <button key={name} type="button" className={active === name ? 'active' : ''} onClick={() => setActive(name)}>{points[name] ? '✓ ' : ''}{label}</button>)}<button type="button" onClick={() => { setPoints({}); onChange(null); setActive('top'); }}>Clear</button></div>
    {error ? <p role="alert">{error}</p> : url ? <div className="cc-shadow-viewport"><div className="cc-shadow-image" style={{ width: `${zoom}%` }}><img src={url} alt="Photo oriented for shadow marking" onClick={choose} onLoad={event => setImageSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}/>{Object.entries(points).map(([name, point]) => <span key={name} className={`cc-shadow-point ${name}`} style={{ left: `${point.x * 100}%`, top: `${point.y * 100}%` }}>{name}</span>)}</div></div> : <p>{demo ? 'Connect a local case to mark a photo.' : 'Loading oriented photo…'}</p>}
    <div className="cc-shadow-distances"><span>Object in image <b>{pixelLength('top', 'base')} px</b></span><span>Shadow in image <b>{pixelLength('base', 'tip')} px</b></span></div>
    <p className="cc-form-note">Click the image for the selected mark. Points use the photo after EXIF rotation. Pixel distances document your marks; perspective prevents converting them directly to physical lengths.</p>
  </div>;
}

function FormModal({ kind, target, onClose, onSubmit, onDemo, snapshot, busy, demo, token, capabilities }) {
  const formRef = useRef(null);
  const returnFocus = useRef(document.activeElement);
  const closeRef = useRef(onClose);
  const [error, setError] = useState('');
  const [searchCandidates, setSearchCandidates] = useState(null);
  const [selectedPhrases, setSelectedPhrases] = useState([]);
  const [searchSources, setSearchSources] = useState(['wikipedia', 'osm', 'bluesky']);
  const [handleOptions, setHandleOptions] = useState([]);
  const [selectedHandles, setSelectedHandles] = useState([]);
  const [accountSites, setAccountSites] = useState(capabilities?.maigret_accounts === false ? ['Instagram', 'Facebook'] : ['GitHub', 'GitLab', 'Reddit']);
  closeRef.current = onClose;
  useEffect(() => {
    const form = formRef.current;
    form?.querySelector('input, select, textarea, footer button')?.focus();
    const onKeyDown = event => {
      if (event.key === 'Escape') { event.preventDefault(); closeRef.current(); return; }
      if (event.key !== 'Tab' || !form) return;
      const focusable = [...form.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)')].filter(element => element.getClientRects().length);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (!form.contains(document.activeElement)) { event.preventDefault(); first.focus(); return; }
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => { document.removeEventListener('keydown', onKeyDown); returnFocus.current?.focus?.(); };
  }, []);
  const [values, setValues] = useState({ title: target?.title || '', display_name: target?.display_name || target?.original_name || '', distinguishing_details: target?.distinguishing_details || '', notes: target?.notes || '', type: target?.type || 'domain', lookup_type: 'auto', value: target?.value || target?.display_name || '', account_handle: '', profile_url: '', label: '', relation: '', claim_relation: kind === 'socialClaim' ? 'mentioned_with' : 'friend_of', claim_target_kind: 'person', source_person_id: '', account_identity_evidence: '', social_handle: '', social_query: '', social_limit: '50', target_person_id: '', target_entity_id: '', source_excerpt: target?.source_excerpt || target?.excerpt || '', source_date: target?.source_date || '', source_id: '', target_id: '', profile_id: target?.profile_id || '', photo_id: target?.photo_id || target?.id || '', annotation: null, latitude: '', longitude: '', evidence: target?.evidence || '', source_url: target?.source_url || target?.post_url || '', captured_at: '', capture_time_source: '', time_uncertainty_minutes: '0', object_height: '', shadow_length: '', shadow_azimuth_deg: '', direction_source: '', tolerance_deg: '10', token: '' });
  const set = (key, value) => { setValues(prev => ({ ...prev, [key]: value, ...(key === 'photo_id' ? { annotation: null } : {}) })); setError(''); };
  useEffect(() => {
    if (kind !== 'accountCheck' || !values.value.trim()) { setHandleOptions([]); setSelectedHandles([]); return; }
    let active = true;
    const timer = window.setTimeout(() => api('/api/account/handle-variants', token, { method: 'POST', body: jsonBody({ name: values.value }) })
      .then(result => { if (active) { setHandleOptions(result.handles || []); setSelectedHandles([]); } })
      .catch(() => { if (active) { setHandleOptions([]); setSelectedHandles([]); } }), 300);
    return () => { active = false; window.clearTimeout(timer); };
  }, [kind, values.value, token]);
  useEffect(() => {
    if (kind !== 'searchClues' || !target?.id) return;
    let active = true;
    api(`/api/photos/${target.id}/clues/phrases`, token)
      .then(items => { if (active) setSearchCandidates(items); })
      .catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [kind, target?.id, token]);
  const heading = { connect: 'Connect local workspace', case: 'Create case', editCase: 'Edit case', deleteCase: 'Delete case', editPhoto: 'Edit photo details', deletePhoto: 'Delete photo', deleteVideo: 'Delete video', personRecord: 'Add person record', editPersonRecord: 'Edit person record', deletePersonRecord: 'Delete person record', profileMatch: 'Link public profile', editProfileMatch: 'Edit profile evidence', deleteProfileMatch: 'Remove profile link', relationshipClaim: 'Add sourced relationship', socialScan: 'Scan recent public posts', socialClaim: 'Draft claim from public post', editRelationshipClaim: 'Edit relationship source', deleteRelationshipClaim: 'Remove relationship claim', solarCheck: 'Compare shadow with candidates', deleteSolarCheck: 'Remove shadow check', lookup: 'Public-source lookup', personLookup: 'Search a name', accountCheck: 'Check public usernames', profileImport: 'Import a public profile', entity: 'Add entity', link: 'Add relationship', location: 'Add location candidate', searchClues: 'Review place-name queries' }[kind];
  const accountHandles = [...new Set([...selectedHandles, ...values.account_handle.split(',').map(value => value.trim()).filter(Boolean)])];
  const input = (name, key, props = {}) => <label className="cc-field"><span>{name}</span><input value={values[key]} onChange={event => set(key, event.target.value)} {...props}/></label>;
  const select = (name, key, options) => <label className="cc-field"><span>{name}</span><select required value={values[key]} onChange={event => set(key, event.target.value)}><option value="">Select</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>;
  const entities = (snapshot?.entities || []).map(item => ({ value: item.id, label: item.label || item.value }));
  const linkedIds = new Set(kind === 'profileMatch' ? (snapshot?.profile_matches || []).filter(item => item.person_id === target?.id).map(item => item.profile_id) : []);
  const profiles = (snapshot?.entities || []).filter(item => item.type === 'profile' && !linkedIds.has(item.id)).map(item => ({ value: item.id, label: item.label || item.value }));
  const confirmedAccountMatch = kind === 'socialClaim' && (snapshot?.profile_matches || []).some(match => {
    if (match.person_id !== values.source_person_id || match.review_status !== 'confirmed') return false;
    const profile = (snapshot?.entities || []).find(item => item.id === match.profile_id);
    const value = String(profile?.value || '').toLowerCase();
    return value.includes(`/profile/${target.account_did.toLowerCase()}`) || value.includes(`/profile/${target.account_handle.toLowerCase()}`);
  });
  const claimPeople = (snapshot?.person_records || []).filter(item => item.id !== (kind === 'socialClaim' ? values.source_person_id : target?.id)).map(item => ({ value: item.id, label: `${item.display_name} · ${item.distinguishing_details}` }));
  const claimPlaces = (snapshot?.entities || []).filter(item => item.type === 'place').map(item => ({ value: item.id, label: item.label || item.value }));
  const photos = (snapshot?.photos || []).map(item => ({ value: item.id, label: item.display_name || item.original_name }));
  return <div className="cc-modal-scrim" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}><form ref={formRef} className="cc-modal" role="dialog" aria-modal="true" aria-labelledby="cc-modal-title" onSubmit={async event => { event.preventDefault(); setError(''); try { await onSubmit(kind, { ...values, phrases: selectedPhrases, sources: searchSources, handles: accountHandles, sites: accountSites }); } catch (failure) { setError(failure.message || 'Action failed. Try again.'); } }}>
    <header><span>OSINT PINBOARD / ACTION</span><button type="button" onClick={onClose} aria-label="Close dialog"><X size={18}/></button></header><h2 id="cc-modal-title">{heading}</h2>
    {kind === 'connect' && <><p className="cc-form-note">{demo && 'The preview is read-only. Connect to save or analyze case data. '}Run <code>pinboard serve</code>, then enter the value from <code>pinboard token</code>. The token stays in this browser tab session.</p>{input('Local API token', 'token', { type: 'password', required: true, placeholder: 'Paste token' })}</>}
    {(kind === 'case' || kind === 'editCase') && <>{input('Case name', 'title', { required: true, maxLength: 160, autoFocus: true, placeholder: 'E.g. street photo inquiry' })}<label className="cc-field"><span>Description</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={3} maxLength={20000} placeholder="Scope and notes"/></label></>}
    {kind === 'editPhoto' && <>{input('Display name', 'display_name', { required: true, maxLength: 255, autoFocus: true })}<label className="cc-field"><span>Investigator notes</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={4} maxLength={20000} placeholder="What should reviewers know about this image?"/></label><p className="cc-form-note">The original filename, file contents, and checksum stay intact.</p></>}
    {kind === 'deleteCase' && <p className="cc-form-note">Delete <strong>{target?.title}</strong> and its photos, analysis results, and linked records from this local workspace? This cannot be undone.</p>}
    {kind === 'deletePhoto' && <p className="cc-form-note">Delete <strong>{target?.display_name || target?.original_name}</strong>, its file, visual clues, and location candidates? This cannot be undone.</p>}
    {kind === 'deleteVideo' && <p className="cc-form-note">Delete the original video <strong>{target?.original_name}</strong>? Sampled frames remain as photo evidence. This cannot be undone.</p>}
    {kind === 'searchClues' && <>
      <p className="cc-form-note">Choose up to five phrases from {target?.display_name || target?.original_name}. Selected text is sent only to the sources checked below. OCR and model text can be wrong.</p>
      {searchCandidates === null ? <p className="cc-form-note">Loading extracted phrases…</p> : searchCandidates.length ? <div className="cc-phrase-options">
        {searchCandidates.map(item => <label key={item.phrase}><input type="checkbox" checked={selectedPhrases.includes(item.phrase)} disabled={!selectedPhrases.includes(item.phrase) && selectedPhrases.length >= 5} onChange={event => setSelectedPhrases(current => event.target.checked ? [...current, item.phrase] : current.filter(phrase => phrase !== item.phrase))}/><span><strong>{item.phrase}</strong><small>{item.source === 'photo_ocr' ? 'Photo OCR' : item.source === 'visual_name' ? 'Visual place name' : 'Visual text'}</small></span></label>)}
      </div> : <p className="cc-form-note">No searchable text or place names were extracted. Try visual analysis or add a manual candidate with cited evidence.</p>}
      <div className="cc-phrase-options" aria-label="Place search sources">{[['wikipedia', 'Wikipedia coordinates'], ['osm', 'Photon (OSM index)'], ['bluesky', 'Bluesky public posts']].map(([id, label]) => <label key={id}><input type="checkbox" checked={searchSources.includes(id)} onChange={event => setSearchSources(current => event.target.checked ? [...current, id] : current.filter(value => value !== id))}/><span><strong>{label}</strong></span></label>)}</div>
      {selectedPhrases.length > 0 && <div className="cc-form-note">Open platform searches for a selected phrase. These searches run in your browser and are not saved automatically: {selectedPhrases.map((phrase, index) => <p key={phrase}>{index + 1}. {phrase} · <a href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(phrase)}`} target="_blank" rel="noreferrer">Google Maps ↗</a> · <a href={`https://www.openstreetmap.org/search?query=${encodeURIComponent(phrase)}`} target="_blank" rel="noreferrer">OSM ↗</a> · <SocialSearchLinks query={phrase}/></p>)}</div>}
    </>}
    {(kind === 'personRecord' || kind === 'editPersonRecord') && <>{input('Person name', 'display_name', { required: true, maxLength: 120, autoFocus: true, placeholder: 'Full name' })}{input('Distinguishing details', 'distinguishing_details', { required: true, maxLength: 500, placeholder: 'E.g. researcher at Example University' })}<label className="cc-field"><span>Investigator notes</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={3} maxLength={20000} placeholder="Additional context for this person record"/></label><p className="cc-form-note">A person record is a separate working identity. Its name alone does not verify any account.</p></>}
    {kind === 'deletePersonRecord' && <p className="cc-form-note">Delete <strong>{target?.display_name} · {target?.distinguishing_details}</strong> and its profile decisions? Shared search results and public profiles will remain.</p>}
    {kind === 'profileMatch' && <><p className="cc-form-note">Link a public profile to <strong>{target?.display_name} · {target?.distinguishing_details}</strong>. This begins as unreviewed.</p>{profiles.length ? select('Public profile', 'profile_id', profiles) : <p className="cc-form-note">No unlinked public profiles in this case. Run a name search or add a profile entity in NETWORK, or edit an existing link.</p>}{input('Why might this profile belong to this person?', 'evidence', { required: true, maxLength: 2000, placeholder: 'Describe the source and distinguishing evidence' })}{input('Evidence source URL', 'source_url', { type: 'url', placeholder: 'https://…' })}</>}
    {kind === 'editProfileMatch' && <>{input('Evidence for this person–profile link', 'evidence', { required: true, maxLength: 2000 })}{input('Evidence source URL', 'source_url', { type: 'url', placeholder: 'https://…' })}<p className="cc-form-note">Changing evidence or the source resets this link to unreviewed.</p></>}
    {kind === 'deleteProfileMatch' && <p className="cc-form-note">Remove this person–profile link and its review decision? The person record and public profile will remain.</p>}
    {(kind === 'relationshipClaim' || kind === 'socialClaim') && <><p className="cc-form-note">{kind === 'socialClaim' ? `This post was authored by @${target?.account_handle}. Select the real person and target yourself; a phrase match does not verify either identity or a relationship.` : <>Record what a public source says about <strong>{target?.display_name}</strong>. A mention alone does not prove friendship or employment.</>}</p>{kind === 'socialClaim' && <><p className="cc-form-note">Source account: @{target.account_handle} · {target.account_did}. {confirmedAccountMatch ? 'A confirmed person–profile link matches this account identifier; check it again.' : 'No confirmed person–profile link matches this account identifier.'}</p>{select('Source person record', 'source_person_id', (snapshot?.person_records || []).map(item => ({ value: item.id, label: `${item.display_name} · ${item.distinguishing_details}` })))}<label className="cc-field"><span>Why is this account linked to the selected person?</span><textarea required minLength={10} maxLength={1000} rows={3} value={values.account_identity_evidence} onChange={event => set('account_identity_evidence', event.target.value)} placeholder="Cite distinguishing account or source evidence; a matching name alone is not enough"/></label></>}<label className="cc-field"><span>Claim type</span><select value={values.claim_relation} onChange={event => { set('claim_relation', event.target.value); set('claim_target_kind', event.target.value === 'works_at' ? 'place' : 'person'); }}><option value="friend_of">Friend of a person</option><option value="works_at">Works at a place</option><option value="mentioned_with">Mentioned with</option></select></label>{values.claim_relation === 'mentioned_with' && <label className="cc-field"><span>Target kind</span><select value={values.claim_target_kind} onChange={event => set('claim_target_kind', event.target.value)}><option value="person">Person record</option><option value="place">Place or business</option></select></label>}{values.claim_target_kind === 'person' ? claimPeople.length ? select('Target person', 'target_person_id', claimPeople) : <p className="cc-form-note">Add another distinct person record first.</p> : claimPlaces.length ? select('Target place', 'target_entity_id', claimPlaces) : <p className="cc-form-note">Add a place entity first; include its branch or address in the value.</p>}<label className="cc-field"><span>Exact source excerpt</span><textarea value={values.source_excerpt} onChange={event => set('source_excerpt', event.target.value)} rows={3} maxLength={2000} required placeholder="Quote the public statement supporting this specific relationship"/></label>{input('Public source URL', 'source_url', { required: true, type: 'url', placeholder: 'https://…' })}{input('Source publication date (optional)', 'source_date', { type: 'date' })}</>}
    {kind === 'editRelationshipClaim' && <><label className="cc-field"><span>Source excerpt</span><textarea value={values.source_excerpt} onChange={event => set('source_excerpt', event.target.value)} rows={3} maxLength={2000} required/></label>{input('Public source URL', 'source_url', { required: true, type: 'url' })}{input('Source publication date (optional)', 'source_date', { type: 'date' })}<p className="cc-form-note">Revising evidence resets this claim to unreviewed.</p></>}
    {kind === 'deleteRelationshipClaim' && <p className="cc-form-note">Remove this sourced relationship claim and its review decision?</p>}
    {kind === 'socialScan' && <><p className="cc-form-note">Read up to 50 recent public feed items from one Bluesky handle. The phrase is matched locally and is not sent to Bluesky. Reposts and posts by other authors are skipped.</p>{input('Public Bluesky handle', 'social_handle', { required: true, placeholder: 'handle.bsky.social' })}{input('Phrase to find in posts', 'social_query', { required: true, minLength: 2, maxLength: 120, placeholder: 'Person or place name' })}{input('Recent feed item limit', 'social_limit', { required: true, type: 'number', min: 1, max: 50, step: 1 })}</>}
    {kind === 'solarCheck' && <><p className="cc-form-note">Use the photo's capture time, not the time you observed or downloaded it. Enter an explicit UTC offset; EXIF time alone may not include one. Measure a vertical object and its shadow on approximately level ground in the same unit.</p>{select('Source photo', 'photo_id', photos)}<ShadowAnnotator key={values.photo_id} photoId={values.photo_id} token={token} demo={demo} onChange={annotation => set('annotation', annotation)}/>{input('Photo capture time with UTC offset', 'captured_at', { required: true, placeholder: '2026-07-12T17:25:00+08:00' })}{input('How was capture time verified?', 'capture_time_source', { required: true, maxLength: 500, placeholder: 'E.g. livestream timestamp with confirmed timezone' })}<div className="cc-form-grid">{input('Object height', 'object_height', { required: true, type: 'number', min: 0.001, step: 'any' })}{input('Ground shadow length', 'shadow_length', { required: true, type: 'number', min: 0.001, step: 'any' })}</div><div className="cc-form-grid">{input('Time uncertainty ± minutes', 'time_uncertainty_minutes', { required: true, type: 'number', min: 0, max: 180, step: 1 })}{input('Angular tolerance (degrees)', 'tolerance_deg', { required: true, type: 'number', min: 1, max: 30, step: 'any' })}</div>{input('Shadow azimuth from true north (optional)', 'shadow_azimuth_deg', { type: 'number', min: 0, max: 359.999, step: 'any', placeholder: '0° north, 90° east' })}{values.shadow_azimuth_deg !== '' && input('How was true north established?', 'direction_source', { required: true, maxLength: 500, placeholder: 'E.g. road alignment on a map' })}<p className="cc-form-note">Screen direction or EXIF image orientation is not true-north azimuth. Results screen candidates only and never change location reviews.</p></>}
    {kind === 'deleteSolarCheck' && <p className="cc-form-note">Remove this saved shadow comparison and its candidate results?</p>}
    {kind === 'lookup' && <>{input('Lookup target', 'value', { required: true, autoFocus: true, placeholder: 'Domain, IP, email, or account handle' })}<label className="cc-field"><span>Lookup as</span><select value={values.lookup_type} onChange={event => set('lookup_type', event.target.value)}><option value="auto">Detect automatically</option><option value="domain">Domain</option><option value="ip">IP address</option><option value="email">Email address</option><option value="username">Username · all account sources</option><option value="bluesky">Bluesky handle only</option></select></label><p className="cc-form-note">Choose Bluesky handle for names such as bsky.app; automatic detection treats dotted handles as domains. This sends the target to the selected public sources.</p></>}
    {kind === 'personLookup' && <>{input('Name to search', 'value', { required: true, autoFocus: true, maxLength: 120, placeholder: 'Full name' })}<p className="cc-form-note">This is a name search, not a unique person record. The name is sent to Wikidata, OpenAlex, GitHub, Bluesky, and public web search for X, Instagram, and Facebook profiles. Indexed results are unverified; a matching page title does not establish account ownership.{capabilities?.indexed_social_search === false ? ' Web search is unavailable in this installation.' : ''}</p></>}
    {kind === 'accountCheck' && <>
      <p className="cc-form-note">Choose exact usernames to check on public sites. Suggested handles are generated on this device; selecting one sends only that handle to the checked sites. A found page does not establish who owns it.</p>
      {input('Name to investigate', 'value', { required: true, autoFocus: true, maxLength: 120, placeholder: 'Full name' })}
      {handleOptions.length > 0 && <><p className="cc-form-note">Select suggested usernames (up to six total):</p><div className="cc-phrase-options" aria-label="Suggested usernames">{handleOptions.map(handle => <label key={handle}><input type="checkbox" checked={selectedHandles.includes(handle)} disabled={!selectedHandles.includes(handle) && accountHandles.length >= 6} onChange={event => setSelectedHandles(current => event.target.checked ? [...current, handle] : current.filter(value => value !== handle))}/><span><strong>@{handle}</strong></span></label>)}</div></>}
      {input('Known usernames, comma-separated', 'account_handle', { placeholder: 'Optional; max six including suggestions' })}
      <p className="cc-form-note">Public sites to check:</p><div className="cc-phrase-options" aria-label="Account sites">{['GitHub', 'GitLab', 'Reddit', 'Instagram', 'Facebook'].map(site => { const requiresExtra = !['Instagram', 'Facebook'].includes(site); return <label key={site}><input type="checkbox" checked={accountSites.includes(site)} disabled={requiresExtra && capabilities?.maigret_accounts === false} onChange={event => setAccountSites(current => event.target.checked ? [...current, site] : current.filter(value => value !== site))}/><span><strong>{site}</strong><small>{requiresExtra ? (capabilities?.maigret_accounts === false ? 'Install the accounts extra' : 'Public profile check') : 'Exact public page check; may be blocked'}</small></span></label>; })}</div>
      <p className="cc-form-note">X is searched in your browser. Open <SocialSearchLinks query={values.value}/> and import a visible account with its source URL. Blocked and unknown checks remain distinct from absent accounts.</p>
    </>}
    {kind === 'profileImport' && <>
      <p className="cc-form-note">Save a profile you observed in public X, Instagram, or Facebook search. Record where you found it. This creates an unreviewed name search lead, not a verified person–account link.</p>
      {input('Name to investigate', 'value', { required: true, autoFocus: true, maxLength: 120, placeholder: 'Full name' })}
      <p className="cc-form-note"><SocialSearchLinks query={values.value}/></p>
      {input('Public account URL', 'profile_url', { required: true, type: 'url', placeholder: 'https://x.com/handle' })}
      {input('Source search or page URL', 'source_url', { required: true, type: 'url', placeholder: 'https://x.com/search?...' })}
      <label className="cc-field"><span>What was visible at the source?</span><textarea required minLength={10} maxLength={1000} rows={3} value={values.evidence} onChange={event => set('evidence', event.target.value)} placeholder="Describe the account card or page you reviewed"/></label>
    </>}
    {kind === 'entity' && <><label className="cc-field"><span>Type</span><select value={values.type} onChange={event => set('type', event.target.value)}>{['person','place','domain','ip','email','username','profile','text','other'].map(type => <option key={type} value={type}>{entityText[type] || type}</option>)}</select></label>{input(values.type === 'place' ? 'Place name, branch and city' : 'Value', 'value', { required: true, autoFocus: true, placeholder: values.type === 'place' ? 'E.g. Harbor Cafe, East Branch, FL' : 'Name or identifier' })}{input('Display name', 'label', { placeholder: 'Optional' })}</>}
    {kind === 'link' && <>{select('Source entity', 'source_id', entities)}{select('Target entity', 'target_id', entities)}{input('Relation and evidence', 'relation', { required: true, placeholder: 'E.g. mentioned on the same public page' })}</>}
    {kind === 'location' && <>{select('Source photo', 'photo_id', photos)}<div className="cc-form-grid">{input('Latitude', 'latitude', { required: true, type: 'number', step: 'any', min: -90, max: 90 })}{input('Longitude', 'longitude', { required: true, type: 'number', step: 'any', min: -180, max: 180 })}</div>{input('Candidate name', 'label')}{input('Evidence', 'evidence', { placeholder: 'Which photo detail supports this location?' })}</>}
    {error && <p className="cc-form-error" role="alert">{error}</p>}
    <footer>{kind === 'connect' && <button type="button" className="cc-button quiet" onClick={onDemo}>Use preview</button>}<button type="button" className="cc-button quiet" onClick={onClose}>Cancel</button><button type="submit" className={`cc-button bright ${kind.startsWith('delete') ? 'danger' : ''}`} disabled={busy || (kind === 'searchClues' && (!selectedPhrases.length || !searchSources.length)) || (kind === 'accountCheck' && (!accountHandles.length || accountHandles.length > 6 || !accountSites.length || capabilities?.account_checks === false)) || (kind === 'profileMatch' && !profiles.length) || (['relationshipClaim', 'socialClaim'].includes(kind) && !(values.claim_target_kind === 'person' ? claimPeople.length : claimPlaces.length))}>{busy ? <LoaderCircle size={15} className="cc-spin"/> : kind.startsWith('delete') ? <Trash2 size={15}/> : <ArrowRight size={15}/>} {kind === 'connect' ? 'Connect' : kind === 'accountCheck' ? 'Check selected' : kind === 'profileImport' ? 'Import lead' : kind === 'searchClues' ? 'Search selected' : kind === 'socialScan' ? 'Run scan' : kind === 'lookup' || kind === 'personLookup' ? 'Run lookup' : kind.startsWith('delete') ? 'Delete permanently' : 'Save'}</button></footer>
  </form></div>;
}

function RecordPanel({ selectedKey, snapshot, token, demo, capabilities, initialMapOpen, onReview, onRunPhoto, onRunStreet, onClose, onMap, onManage, onSelect }) {
  const [mapOpen, setMapOpen] = useState(initialMapOpen);
  useEffect(() => { if (initialMapOpen) setMapOpen(true); }, [initialMapOpen]);
  if (!selectedKey || !snapshot) return null;
  const [kind, id] = selectedKey.split(':');
  const record = kind === 'case' ? snapshot.case?.id === id && snapshot.case : kind === 'entity' ? snapshot.entities.find(x => x.id === id) : kind === 'person' ? (snapshot.person_records || []).find(x => x.id === id) : kind === 'match' ? (snapshot.profile_matches || []).find(x => x.id === id) : kind === 'claim' ? (snapshot.relationship_claims || []).find(x => x.id === id) : kind === 'photo' ? snapshot.photos.find(x => x.id === id) : kind === 'video' ? (snapshot.videos || []).find(x => x.id === id) : kind === 'clue' ? snapshot.visual_clues.find(x => x.id === id) : kind === 'location' ? snapshot.locations.find(x => x.id === id) : null;
  if (!record) return null;
  const matchedPerson = kind === 'match' ? (snapshot.person_records || []).find(item => item.id === record.person_id) : null;
  const matchedProfile = kind === 'match' ? snapshot.entities.find(item => item.id === record.profile_id) : null;
  const claimSource = kind === 'claim' ? (snapshot.person_records || []).find(item => item.id === record.source_person_id) : null;
  const claimTarget = kind === 'claim' ? record.target_person_id ? (snapshot.person_records || []).find(item => item.id === record.target_person_id) : snapshot.entities.find(item => item.id === record.target_entity_id) : null;
  const title = kind === 'case' ? record.title : kind === 'photo' ? record.display_name || record.original_name : kind === 'video' ? record.original_name : kind === 'person' ? record.display_name : kind === 'match' ? matchedProfile?.label || matchedProfile?.value || 'Public profile' : kind === 'claim' ? `${claimSource?.display_name || 'Person'} · ${record.relation.replaceAll('_', ' ')} · ${claimTarget?.display_name || claimTarget?.label || claimTarget?.value || 'Place'}` : kind === 'entity' ? record.label || record.value : kind === 'clue' ? record.label : record.label || `${record.latitude.toFixed(4)}, ${record.longitude.toFixed(4)}`;
  const category = kind === 'case' ? 'CASE FILE' : kind === 'photo' ? 'PHOTO EVIDENCE' : kind === 'video' ? 'VIDEO EVIDENCE' : kind === 'person' ? 'PERSON RECORD' : kind === 'match' ? 'PERSON–PROFILE DECISION' : kind === 'claim' ? 'SOURCED RELATIONSHIP CLAIM' : kind === 'entity' ? entityText[record.type] || record.type : kind === 'clue' ? clueText[record.kind] || 'Visual clue' : methodText[record.method] || 'Location candidate';
  const photo = kind === 'photo' ? record : snapshot.photos.find(item => item.id === record.photo_id);
  const sourceFrame = kind === 'photo' ? (snapshot.video_frames || []).find(item => item.photo_id === record.id) : null;
  const sourceVideo = sourceFrame ? (snapshot.videos || []).find(item => item.id === sourceFrame.video_id) : null;
  const frames = kind === 'video' ? (snapshot.video_frames || []).filter(item => item.video_id === id) : [];
  const latestPlonkRun = kind === 'photo' ? [...snapshot.runs].reverse().find(run => run.subject_id === record.entity_id && run.provider === 'plonk') : null;
  const profileBasis = kind === 'entity' && record.type === 'profile' ? snapshot.observations.find(item => item.entity_id === id && item.data?.match_basis)?.data?.match_basis : null;
  return <div className="cc-record"><div className="cc-record-head"><span>{category}</span><button onClick={onClose} aria-label="Clear selection"><X size={16}/></button></div>
    {kind === 'photo' && <div className="cc-record-image"><PhotoImage photo={record} token={token} demo={demo}/></div>}
    {kind === 'video' && <div className="cc-record-image cc-record-video"><VideoPlayer video={record} token={token} demo={demo}/></div>}
    <h2>{title}</h2>{record.review_status && <Status value={record.review_status}/>}
    {kind === 'location' && mapOpen && <div className="cc-inline-map cc-map-immediate" aria-label="Selected candidate map"><DeferredView label="Detailed map"><DetailMap location={record}/></DeferredView></div>}
    {kind === 'photo' && <div className="cc-manage-actions"><button onClick={() => onManage('editPhoto', record)}><Pencil size={14}/> Edit details</button><button className="danger" onClick={() => onManage('deletePhoto', record)}><Trash2 size={14}/> Delete photo</button></div>}
    {kind === 'video' && <div className="cc-manage-actions"><button className="danger" onClick={() => onManage('deleteVideo', record)}><Trash2 size={14}/> Delete video</button></div>}
    {kind === 'person' && <div className="cc-manage-actions"><button onClick={() => onManage('relationshipClaim', record)}><GitBranch size={14}/> Add claim</button><button onClick={() => onManage('profileMatch', record)}><Link2 size={14}/> Link profile</button><button onClick={() => onManage('editPersonRecord', record)}><Pencil size={14}/> Edit</button><button className="danger" onClick={() => onManage('deletePersonRecord', record)}><Trash2 size={14}/> Delete</button></div>}
    {kind === 'match' && <div className="cc-manage-actions"><button onClick={() => onManage('editProfileMatch', record)}><Pencil size={14}/> Edit evidence</button><button className="danger" onClick={() => onManage('deleteProfileMatch', record)}><Trash2 size={14}/> Remove link</button></div>}
    {kind === 'claim' && <div className="cc-manage-actions"><button onClick={() => onManage('editRelationshipClaim', record)}><Pencil size={14}/> Edit source</button><button className="danger" onClick={() => onManage('deleteRelationshipClaim', record)}><Trash2 size={14}/> Remove claim</button></div>}
    <div className="cc-record-facts">
      {kind === 'case' && <><div><span>Photos</span><strong>{snapshot.photos.length}</strong></div><div><span>Entities</span><strong>{snapshot.entities.length}</strong></div><div><span>Location candidates</span><strong>{snapshot.locations.length}</strong></div></>}
      {kind === 'video' && <><div><span>Duration</span><strong>{record.metadata.duration_seconds}s</strong></div><div><span>Resolution</span><strong>{record.metadata.width} × {record.metadata.height}</strong></div><div><span>Video codec</span><strong>{record.metadata.video_codec}</strong></div><div><span>Audio codec</span><strong>{record.metadata.audio_codec || 'No audio track'}</strong></div><div><span>Sampled frames</span><strong>{frames.length}</strong></div></>}
      {kind === 'entity' && <><div><span>Value</span><strong>{record.value}</strong></div><div><span>Observations</span><strong>{snapshot.observations.filter(x => x.entity_id === id).length}</strong></div></>}
      {kind === 'person' && <><div><span>Name</span><strong>{record.display_name}</strong></div><div><span>Profile decisions</span><strong>{(snapshot.profile_matches || []).filter(item => item.person_id === id).length}</strong></div></>}
      {kind === 'match' && <><div><span>Person record</span><strong>{matchedPerson ? `${matchedPerson.display_name} · ${matchedPerson.distinguishing_details}` : 'Missing person'}</strong></div><div><span>Public profile</span><strong>{matchedProfile?.value || 'Missing profile'}</strong></div></>}
      {kind === 'claim' && <><div><span>Source person</span><strong>{claimSource?.display_name || 'Missing person'}</strong></div><div><span>Target</span><strong>{claimTarget?.display_name || claimTarget?.value || 'Missing target'}</strong></div><div><span>Published</span><strong>{record.source_date || 'Unknown'}</strong></div><div><span>Captured</span><strong>{stamp(record.captured_at)}</strong></div>{record.source_account_did && <><div><span>Post author</span><strong>@{record.source_account_handle} · {record.source_account_did}</strong></div><div><span>Person–account basis</span><strong>{record.account_identity_evidence}</strong></div></>}</>}
      {kind === 'photo' && <><div><span>Original file</span><strong>{record.original_name}</strong></div><div><span>OCR status</span><strong>{record.ocr_status || 'Not analyzed'}</strong></div><div><span>PLONK analysis</span><strong>{latestPlonkRun?.status || 'Not started'}</strong></div><div><span>Location candidates</span><strong>{snapshot.locations.filter(x => x.photo_id === id).length}</strong></div><div><span>Visual clues</span><strong>{snapshot.visual_clues.filter(x => x.photo_id === id).length}</strong></div></>}
      {kind === 'clue' && <><div><span>Source</span><strong>{photo?.original_name || '—'}</strong></div><div><span>Region</span><strong>{Array.isArray(record.bbox) ? record.bbox.join(', ') : 'Entire image'}</strong></div></>}
      {kind === 'location' && <><div><span>Coordinates</span><strong>{record.latitude.toFixed(5)}, {record.longitude.toFixed(5)}</strong></div>{record.nearby_place && <div><span>Nearest city</span><strong>{record.nearby_place.display_name}</strong></div>}<div><span>Source</span><strong>{methodText[record.method] || record.method}</strong></div>{record.evidence?.visual_clue_id && <div><span>Visual source review</span><strong>{statusText[record.source_visual_clue_review_status] || 'Missing'}</strong></div>}{record.evidence?.search_location_id && <div><span>Search location review</span><strong>{statusText[record.source_location_review_status] || 'Missing'}</strong></div>}{record.score != null && <div><span>Ranking score</span><strong>{record.score.toFixed(3)}</strong></div>}</>}
    </div>
    {kind === 'entity' && record.type === 'person' && <div className="cc-record-evidence"><span>NAME SEARCH</span><p>This record groups searches for the same name. It does not identify one person; different people with this name can share these candidate profiles.</p></div>}
    {kind === 'person' && <><div className="cc-record-evidence"><span>DISTINGUISHING DETAILS</span><p>{record.distinguishing_details}</p></div><div className="cc-record-evidence"><span>INVESTIGATOR NOTES</span><p>{record.notes || 'No additional notes.'}</p></div><div className="cc-record-evidence"><span>REVIEW BOUNDARY</span><p>This record separates a person from others with the same name. Profile ownership is decided for each link below, not by this name alone.</p></div></>}
    {kind === 'match' && <div className="cc-record-evidence"><span>LINK EVIDENCE</span><p>{record.evidence}</p>{record.source_url && <a href={record.source_url} target="_blank" rel="noreferrer">Open evidence source ↗</a>}</div>}
    {kind === 'claim' && <div className="cc-record-evidence"><span>SOURCE EXCERPT</span><p>{record.source_excerpt}</p><a href={record.source_url} target="_blank" rel="noreferrer">Open cited source ↗</a></div>}
    {kind === 'entity' && record.type === 'profile' && snapshot.links.some(link => link.target_id === id && link.relation === 'possible_profile_name_match') && <div className="cc-record-evidence"><span>{profileBasis === 'listed_social_identifier' ? 'SOURCE-LISTED HANDLE' : profileBasis === 'indexed_title_name' ? 'INDEXED PAGE TITLE' : profileBasis === 'username_candidate_presence' ? 'PUBLIC USERNAME FOUND' : profileBasis === 'manual_profile_import' ? 'MANUALLY IMPORTED PROFILE' : 'NAME MATCH ONLY'}</span><p>{profileBasis === 'listed_social_identifier' ? 'A public Wikidata entry with this name lists the handle. Check the entry and account before associating it with anyone.' : profileBasis === 'indexed_title_name' ? 'A web search indexed a profile URL whose page title contains this name. The platform and account owner have not been verified.' : profileBasis === 'username_candidate_presence' ? 'The selected username was found on this site. Its owner has not been identified.' : profileBasis === 'manual_profile_import' ? 'An investigator saved this public account from a platform search. Its owner has not been identified.' : 'This profile shares a displayed name with the search. Its owner has not been identified.'}</p></div>}
    {kind === 'location' && ['rejected', 'missing'].includes(record.source_visual_clue_review_status) && <div className="cc-record-evidence cc-source-warning"><span>VISUAL SOURCE {record.source_visual_clue_review_status.toUpperCase()}</span><p>{record.source_visual_clue_review_status === 'rejected' ? 'The visual clue behind this location was rejected. Reassess the candidate before confirming it.' : 'The visual clue behind this location is missing. Check the original evidence before confirming it.'}</p></div>}
    {kind === 'location' && ['rejected', 'missing'].includes(record.source_location_review_status) && <div className="cc-record-evidence cc-source-warning"><span>SEARCH LOCATION {record.source_location_review_status.toUpperCase()}</span><p>The selected area used for this street image search is {record.source_location_review_status}. Reassess this reference before confirming it.</p></div>}
    {kind === 'entity' && record.type === 'profile' && <a className="cc-text-action" href={record.value} target="_blank" rel="noreferrer"><ArrowRight size={15}/> Open public profile</a>}
    {kind === 'match' && matchedProfile && <a className="cc-text-action" href={matchedProfile.value} target="_blank" rel="noreferrer"><ArrowRight size={15}/> Open public profile</a>}
    {kind === 'case' && <div className="cc-record-evidence"><span>CASE NOTES</span><p>{record.notes || 'No case notes yet.'}</p></div>}
    {kind === 'photo' && <div className="cc-record-evidence"><span>INVESTIGATOR NOTES</span><p>{record.notes || 'No notes yet.'}</p></div>}
    {kind === 'photo' && <PhotoMetadata photo={record} locations={snapshot.locations}/>}
    {kind === 'video' && <div className="cc-record-evidence cc-photo-metadata"><span>CONTAINER METADATA</span><div><span>Creation tag</span><strong>{metadataField(record.metadata.format_tags, 'creation_time', 'com.apple.quicktime.creationdate') || metadataField(record.metadata.video_tags, 'creation_time') || 'Not embedded'}</strong></div><div><span>Location tag</span><strong>{metadataField(record.metadata.format_tags, 'location', 'location-eng', 'com.apple.quicktime.location.ISO6709') || metadataField(record.metadata.video_tags, 'location') || 'Not embedded'}</strong></div><p>Container tags can be edited; they do not by themselves prove where or when the video was recorded.</p><details><summary>All stored video metadata</summary><pre>{JSON.stringify(record.metadata, null, 2)}</pre></details></div>}
    {kind === 'photo' && sourceVideo && <button className="cc-text-action" onClick={() => onSelect(`video:${sourceVideo.id}`)}><Film size={15}/> From {sourceVideo.original_name} at {sourceFrame.offset_seconds.toFixed(2)}s</button>}
    {kind === 'video' && <div className="cc-video-frames"><div className="cc-section-head"><span>SAMPLED FRAMES</span><b>{frames.length}</b></div><p>Each frame is saved as photo evidence. Open it to run visual clues and location models.</p>{frames.map(frame => { const item = snapshot.photos.find(entry => entry.id === frame.photo_id); return item && <button key={frame.ordinal} onClick={() => onSelect(`photo:${item.id}`)}><span className="cc-video-frame-thumb"><PhotoImage photo={item} token={token} demo={demo}/></span><span><strong>{frame.offset_seconds.toFixed(2)}s</strong><small>Frame {frame.ordinal} · open photo analysis</small></span><ArrowRight size={14}/></button>; })}</div>}
    {kind === 'photo' && <div className="cc-record-evidence"><span>OCR TEXT</span><p>{record.ocr_text || 'No text extracted'}</p></div>}
    {kind === 'clue' && <div className="cc-record-evidence"><span>EVIDENCE</span><p>{jsonSummary(record.evidence) || 'No additional evidence'}</p></div>}
    {kind === 'location' && <div className="cc-record-evidence cc-location-evidence"><span>LOCATION EVIDENCE</span>
      {record.evidence?.query_phrase && <p><strong>Matched phrase:</strong> {record.evidence.query_phrase}</p>}
      {record.evidence?.model && <p><strong>Model:</strong> {record.evidence.model}{record.evidence.rank ? ` · candidate ${record.evidence.rank}` : ''}{record.evidence.sample_support ? ` · ${record.evidence.sample_support} nearby samples` : ''}</p>}
      {record.evidence?.note && <p>{record.evidence.note}</p>}
      {record.evidence?.source_url && <a href={record.evidence.source_url} target="_blank" rel="noreferrer">Open cited source ↗</a>}
      {record.method === 'street_reference' && record.evidence?.thumbnail_url && <a href={record.evidence.thumbnail_url} target="_blank" rel="noreferrer">Open reference image ↗</a>}
      {record.evidence && Object.keys(record.evidence).length > 0 && <details><summary>Technical provenance</summary><pre>{JSON.stringify(record.evidence, null, 2)}</pre></details>}
      {(!record.evidence || Object.keys(record.evidence).length === 0) && <p>No additional evidence</p>}
    </div>}
    {kind === 'photo' && <div className="cc-solar-results"><div className="cc-section-head"><span>SHADOW COMPARISONS</span><b>{(snapshot.solar_checks || []).filter(check => check.photo_id === id).length}</b></div>{(snapshot.solar_checks || []).filter(check => check.photo_id === id).map(check => <section key={check.id}><div className="cc-solar-head"><strong>{check.captured_at} · ±{check.time_uncertainty_minutes} min</strong><button onClick={() => onManage('deleteSolarCheck', check)} aria-label="Remove shadow check"><Trash2 size={14}/></button></div><small>Time source: {check.capture_time_source} · tolerance {check.tolerance_deg}°<br/>Object height {check.object_height} / shadow length {check.shadow_length} (same units){check.shadow_azimuth_deg != null ? ` · shadow bearing ${check.shadow_azimuth_deg}° true north (${check.direction_source})` : " · bearing not measured"}</small>{check.annotation?.points && <small>Photo marks: object {check.annotation.object_height_px} px · shadow {check.annotation.shadow_length_px} px on {check.annotation.image_width}×{check.annotation.image_height} oriented image. Physical measurements entered separately.</small>}{check.results.map(result => { const candidate = snapshot.locations.find(loc => loc.id === result.location_id); return <div className="cc-solar-row" key={result.location_id}><span>{candidate?.label || 'Deleted candidate'}{result.sampled_at && <small>Best fitting time: {result.sampled_at}</small>}</span><em className={result.status}>{result.status.replaceAll('_', ' ')}{result.error_deg != null ? ` · ${result.error_deg}°` : ''}</em></div>; })}</section>)}<button className="cc-text-action" onClick={() => onManage('solarCheck', record)}><Compass size={14}/> Compare a shadow</button><p>This tests saved candidates under your time and measurement assumptions. It does not confirm a location.</p></div>}
    {kind === 'location' && (snapshot.solar_checks || []).flatMap(check => check.results.filter(result => result.location_id === id).map(result => <div className="cc-record-evidence" key={check.id}><span>SHADOW CHECK · {result.status.replaceAll('_', ' ').toUpperCase()}</span><p>{result.error_deg != null ? `Angular difference ${result.error_deg}°; predicted sun ${result.solar_azimuth_deg}° azimuth, ${result.solar_elevation_deg}° elevation.` : 'Sun below horizon across sampled capture times.'} Time source: {check.capture_time_source}.</p></div>))}
    {kind === 'location' && <>{record.nearby_place && <section className="cc-place-hint" aria-label="Approximate nearby place"><span>NEAREST LISTED CITY</span><strong>{record.nearby_place.display_name}</strong><small>City center ≈{record.nearby_place.distance_km} km from this candidate. Geographic context only; it does not verify the photo's location.</small><a href={record.nearby_place.source_url} target="_blank" rel="noreferrer">GeoNames source ↗</a></section>}{!mapOpen && <div className="cc-inline-map"><div className="cc-map-gate"><p>Opening this map requests OpenStreetMap tiles for this candidate area.</p><button onClick={() => setMapOpen(true)}><MapPin size={14}/> Load detailed map</button></div></div>}<button className="cc-text-action" onClick={() => onMap(record)}><Globe2 size={15}/> View on globe <ArrowRight size={14}/></button><button className="cc-text-action" disabled={!demo && capabilities?.street_reference === false} onClick={() => onRunStreet(record)}><ImagePlus size={15}/> Compare nearby street photos</button><p className="cc-capability-note">This sends a 2 km area around this candidate to Panoramax. The uploaded photo stays local. Reference coordinates are unverified leads.</p></>}
    {kind === 'photo' && <div className="cc-photo-actions"><button disabled={!demo && capabilities?.vision === false} onClick={() => onRunPhoto('inspect', id)}><Sparkles size={15}/> Visual clues</button><button disabled={!demo && capabilities?.plonk === false} onClick={() => onRunPhoto('predict', id)}><Compass size={15}/> Retry PLONK</button><button disabled={!demo && capabilities?.geoclip === false} onClick={() => onRunPhoto('predict-geoclip', id)}><Compass size={15}/> Compare GeoCLIP</button><button onClick={() => onManage('searchClues', record)}><Search size={15}/> Search place names</button><button disabled={!demo && capabilities?.tesseract === false} onClick={() => onRunPhoto('analyze', id)}><RefreshCcw size={15}/> Rerun OCR</button><p>PLONK runs automatically after import when its pinned local weights are ready. If a queued run was interrupted, use Retry PLONK. StreetCLIP weights are CC BY-NC 4.0. Results remain unverified leads. Place-name search sends only selected text to checked services.</p>{latestPlonkRun?.status === 'error' && <p className="cc-capability-note">{latestPlonkRun.message}</p>}{!demo && capabilities && (!capabilities.plonk || !capabilities.vision || !capabilities.geoclip || !capabilities.tesseract) && <p className="cc-capability-note">Unavailable here: {[!capabilities.plonk && 'PLONK model', !capabilities.vision && 'visual model', !capabilities.geoclip && 'GeoCLIP', !capabilities.tesseract && 'OCR'].filter(Boolean).join(', ')}. See README for setup.</p>}</div>}
    {kind === 'entity' && <div className="cc-observations">{snapshot.observations.filter(x => x.entity_id === id).map(ob => <div key={ob.id}><span>{ob.source} · {stamp(ob.captured_at)}</span><p>{ob.claim}</p>{ob.source_url && <a href={ob.source_url} target="_blank" rel="noreferrer">Original source ↗</a>}</div>)}</div>}
    {record.review_status && <div className="cc-review"><span>HUMAN REVIEW</span>{kind === 'entity' && record.type === 'profile' && <p className="cc-review-note">This reviews the profile record, not a link to any particular person.</p>}{kind === 'match' && <p className="cc-review-note">This decision applies only to the selected person–profile link. Check its original source before confirming.</p>}{kind === 'claim' && <p className="cc-review-note">Confirm only that the cited public source supports this claim. A shared mention alone does not prove friendship or employment.</p>}<div><button onClick={() => onReview(kind, id, 'confirmed')} className={record.review_status === 'confirmed' ? 'active' : ''}><Check size={14}/> Confirm</button><button onClick={() => onReview(kind, id, 'rejected')} className={record.review_status === 'rejected' ? 'active rejected' : ''}><X size={14}/> Reject</button><button onClick={() => onReview(kind, id, 'unreviewed')} className={record.review_status === 'unreviewed' ? 'active' : ''}>Unreviewed</button></div></div>}
  </div>;
}

export default function CommandCenter() {
  const initialToken = sessionStorage.getItem('pinboardToken') || '';
  const [token, setToken] = useState(initialToken);
  const [demo, setDemo] = useState(!initialToken);
  const [cases, setCases] = useState(demoCases);
  const [caseId, setCaseId] = useState('demo-case');
  const [snapshot, setSnapshot] = useState(demoSnapshot);
  const [capabilities, setCapabilities] = useState(null);
  const [mode, setMode] = useState('globe');
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [layers, setLayers] = useState({ exif: true, geoclip: true, plonk: true, document: true, street_reference: true, manual: true });
  const [selectedKey, setSelectedKey] = useState(null);
  const [locationId, setLocationId] = useState(null);
  const [mapAutoOpenId, setMapAutoOpenId] = useState(null);
  const [search, setSearch] = useState('');
  const [modal, setModal] = useState(null);
  const [modalTarget, setModalTarget] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState('');
  const uploadRef = useRef(null);
  const videoUploadRef = useRef(null);
  const rightRef = useRef(null);
  const clock = useUtcClock();
  const notify = useCallback(text => { setToast(text); window.setTimeout(() => setToast(''), 5000); }, []);
  const openAction = (kind, target = null) => { setModalTarget(target); setModal(demo ? 'connect' : kind); };
  const openUpload = () => { if (demo) setModal('connect'); else uploadRef.current?.click(); };
  const openVideoUpload = () => { if (demo) setModal('connect'); else videoUploadRef.current?.click(); };
  useEffect(() => { if (selectedKey) setRightOpen(true); }, [selectedKey]);
  useEffect(() => {
    if (mode === 'people' && selectedKey && window.matchMedia('(max-width: 850px)').matches) {
      window.requestAnimationFrame(() => rightRef.current?.scrollIntoView({ block: 'start' }));
    }
  }, [mode, selectedKey]);

  const load = useCallback(async (currentToken, preferredId) => {
    const [list, caps] = await Promise.all([api('/api/cases', currentToken), api('/api/capabilities', currentToken)]);
    const id = list.find(item => item.id === preferredId)?.id || list[0]?.id || '';
    const nextSnapshot = id ? await api(`/api/cases/${id}`, currentToken) : null;
    setCases(list);
    setCapabilities(caps);
    setCaseId(id);
    setSnapshot(nextSnapshot);
    return id;
  }, []);
  useEffect(() => { if (initialToken) load(initialToken).catch(error => { notify(error.message); setModal('connect'); }); }, []);
  useEffect(() => {
    if (demo || !caseId || !snapshot?.location_comparisons?.some(item => item.latest_plonk_status === 'queued')) return;
    const timer = window.setInterval(() => api(`/api/cases/${caseId}`, token).then(setSnapshot).catch(() => {}), 4000);
    return () => window.clearInterval(timer);
  }, [caseId, demo, snapshot?.runs, token]);

  const caseData = snapshot?.case;
  const locations = snapshot?.locations || [];
  const visibleLocations = useMemo(() => locations.filter(loc => layers[bucket(loc.method)] !== false), [locations, layers]);
  const selectedLocation = locations.find(loc => loc.id === locationId) || null;
  const selectedPhotoForComparison = selectedKey?.startsWith('photo:') ? snapshot?.photos.find(photo => photo.id === selectedKey.slice(6)) : selectedKey?.startsWith('location:') ? snapshot?.photos.find(photo => photo.id === locations.find(loc => loc.id === selectedKey.slice(9))?.photo_id) : selectedKey?.startsWith('clue:') ? snapshot?.photos.find(photo => photo.id === snapshot.visual_clues.find(clue => clue.id === selectedKey.slice(5))?.photo_id) : snapshot?.photos[0];
  const counts = { entities: snapshot?.entities.length || 0, photos: snapshot?.photos.length || 0, videos: snapshot?.videos?.length || 0, clues: snapshot?.visual_clues.length || 0, locations: locations.length };
  const people = (snapshot?.entities || []).filter(item => item.type === 'person');
  const personRecords = snapshot?.person_records || [];
  const profileMatches = snapshot?.profile_matches || [];
  const relationshipClaims = snapshot?.relationship_claims || [];
  const socialSuggestions = snapshot?.social_suggestions || [];
  const accountChecks = snapshot?.account_checks || [];
  const profileById = new Map((snapshot?.entities || []).filter(item => item.type === 'profile').map(item => [item.id, item]));
  const placesById = new Map((snapshot?.entities || []).filter(item => item.type === 'place').map(item => [item.id, item]));
  const personProfiles = personId => (snapshot?.links || []).filter(link => link.source_id === personId && link.relation === 'possible_profile_name_match').map(link => profileById.get(link.target_id)).filter(Boolean);
  const peopleRuns = new Map((snapshot?.runs || []).filter(run => personSources.some(([name]) => name === run.provider)).map(run => [run.provider, run]));
  const pendingProfiles = [...new Set((snapshot?.links || []).filter(link => link.relation === 'possible_profile_name_match').map(link => link.target_id))].map(id => profileById.get(id)).filter(profile => profile?.review_status === 'unreviewed');
  const pendingMatches = profileMatches.filter(match => match.review_status === 'unreviewed').map(match => ({ ...match, person: personRecords.find(person => person.id === match.person_id), profile: profileById.get(match.profile_id) }));
  const pendingClaims = relationshipClaims.filter(claim => claim.review_status === 'unreviewed');
  const graphRecords = (snapshot?.entities || []).filter(item => `${item.label} ${item.value} ${item.type}`.toLowerCase().includes(search.toLowerCase()));
  const selectLocation = loc => { setMapAutoOpenId(null); setLocationId(loc?.id || null); setSelectedKey(loc ? `location:${loc.id}` : null); };
  const selectGlobeLocation = loc => { setMapAutoOpenId(loc?.id || null); setLocationId(loc?.id || null); setSelectedKey(loc ? `location:${loc.id}` : null); };
  const selectCase = async id => {
    setCaseId(id); setLocationId(null); setSelectedKey(null);
    if (demo) return;
    try { setSnapshot(await api(`/api/cases/${id}`, token)); } catch (error) { notify(error.message); }
  };
  const backToDemo = () => {
    sessionStorage.removeItem('pinboardToken'); setToken(''); setDemo(true); setCases(demoCases); setCaseId('demo-case'); setSnapshot(demoSnapshot); setCapabilities(null); setLocationId(null); setSelectedKey(null); setModal(null); notify('Switched to read-only preview.');
  };
  const run = async (task, success, preferredId = caseId) => {
    if (demo) { setModal('connect'); return; }
    setBusy(true);
    try { const result = await task(); await load(token, preferredId); notify(typeof success === 'function' ? success(result) : success); } catch (error) { notify(error.message); } finally { setBusy(false); }
  };
  const submit = async (kind, values) => {
    if (kind === 'connect') {
      setBusy(true);
      try { const nextToken = values.token.trim(); await load(nextToken); sessionStorage.setItem('pinboardToken', nextToken); setToken(nextToken); setDemo(false); setModal(null); setSelectedKey(null); setLocationId(null); notify('Connected to local workspace.'); }
      catch (error) { throw error; }
      finally { setBusy(false); }
      return;
    }
    if (demo) { setModal('connect'); return; }
    if (kind === 'searchClues') {
      setBusy(true);
      try {
        const saved = await api(`/api/photos/${modalTarget.id}/clues/search`, token, { method: 'POST', body: jsonBody({ phrases: values.phrases, sources: values.sources }) });
        await load(token, caseId);
        setModal(null);
        notify(`${saved.locations.length} unverified place candidates and ${saved.social_hits?.length || 0} public post mentions found. Review source links in Activity.`);
      } finally { setBusy(false); }
      return;
    }
    if (kind === 'case') {
      setBusy(true);
      try { const created = await api('/api/cases', token, { method: 'POST', body: jsonBody({ title: values.title, notes: values.notes }) }); await load(token, created.id); setSelectedKey(null); setLocationId(null); setMode('globe'); setModal(null); notify('Case created.'); }
      catch (error) { throw error; }
      finally { setBusy(false); }
      return;
    }
    if (['editCase', 'editPhoto', 'deleteCase', 'deletePhoto', 'deleteVideo', 'editPersonRecord', 'deletePersonRecord', 'editProfileMatch', 'deleteProfileMatch', 'editRelationshipClaim', 'deleteRelationshipClaim', 'deleteSolarCheck'].includes(kind)) {
      if (!modalTarget?.id) throw new Error('Select a record first.');
      setBusy(true);
      try {
        if (kind === 'editCase') {
          await api(`/api/cases/${modalTarget.id}`, token, { method: 'PATCH', body: jsonBody({ title: values.title, notes: values.notes }) });
          await load(token, modalTarget.id);
          notify('Case details updated.');
        } else if (kind === 'editPhoto') {
          await api(`/api/photos/${modalTarget.id}`, token, { method: 'PATCH', body: jsonBody({ display_name: values.display_name, notes: values.notes }) });
          await load(token, caseId);
          notify('Photo details updated.');
        } else if (kind === 'deletePhoto') {
          await api(`/api/photos/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          setLocationId(null);
          await load(token, caseId);
          notify('Photo deleted.');
        } else if (kind === 'deleteVideo') {
          await api(`/api/videos/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          await load(token, caseId);
          notify('Video deleted. Sampled photos remain in this case.');
        } else if (kind === 'editPersonRecord') {
          await api(`/api/people/${modalTarget.id}`, token, { method: 'PATCH', body: jsonBody({ display_name: values.display_name, distinguishing_details: values.distinguishing_details, notes: values.notes }) });
          await load(token, caseId);
          notify('Person record updated.');
        } else if (kind === 'deletePersonRecord') {
          await api(`/api/people/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          await load(token, caseId);
          notify('Person record and its profile decisions deleted.');
        } else if (kind === 'editProfileMatch') {
          await api(`/api/profile-matches/${modalTarget.id}`, token, { method: 'PATCH', body: jsonBody({ evidence: values.evidence, source_url: values.source_url }) });
          await load(token, caseId);
          notify('Profile evidence updated.');
        } else if (kind === 'deleteProfileMatch') {
          await api(`/api/profile-matches/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          await load(token, caseId);
          notify('Person–profile link removed.');
        } else if (kind === 'editRelationshipClaim') {
          await api(`/api/relationship-claims/${modalTarget.id}`, token, { method: 'PATCH', body: jsonBody({ source_excerpt: values.source_excerpt, source_url: values.source_url, source_date: values.source_date }) });
          await load(token, caseId);
          notify('Relationship source updated; review reset if evidence changed.');
        } else if (kind === 'deleteRelationshipClaim') {
          await api(`/api/relationship-claims/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          await load(token, caseId);
          notify('Relationship claim removed.');
        } else if (kind === 'deleteSolarCheck') {
          await api(`/api/solar-checks/${modalTarget.id}`, token, { method: 'DELETE' });
          await load(token, caseId);
          notify('Shadow comparison removed.');
        } else {
          await api(`/api/cases/${modalTarget.id}`, token, { method: 'DELETE' });
          setSelectedKey(null);
          setLocationId(null);
          await load(token);
          notify('Case deleted.');
        }
        setModal(null);
        setModalTarget(null);
      } finally { setBusy(false); }
      return;
    }
    const tasks = {
      lookup: () => api(`/api/cases/${caseId}/lookup`, token, { method: 'POST', body: jsonBody({ value: values.value, ...(values.lookup_type === 'bluesky' ? { type: 'username', sources: ['bluesky_username'] } : values.lookup_type !== 'auto' ? { type: values.lookup_type } : {}) }) }),
      personLookup: () => api(`/api/cases/${caseId}/lookup`, token, { method: 'POST', body: jsonBody({ value: values.value, type: 'person' }) }),
      accountCheck: () => api(`/api/cases/${caseId}/account-checks`, token, { method: 'POST', body: jsonBody({ name: values.value, handles: values.handles, sites: values.sites }) }),
      profileImport: () => api(`/api/cases/${caseId}/public-profiles/import`, token, { method: 'POST', body: jsonBody({ name: values.value, profile_url: values.profile_url, source_url: values.source_url, note: values.evidence }) }),
      personRecord: () => api(`/api/cases/${caseId}/people`, token, { method: 'POST', body: jsonBody({ display_name: values.display_name, distinguishing_details: values.distinguishing_details, notes: values.notes }) }),
      profileMatch: () => api(`/api/people/${modalTarget?.id}/profile-matches`, token, { method: 'POST', body: jsonBody({ profile_id: values.profile_id, evidence: values.evidence, source_url: values.source_url }) }),
      relationshipClaim: () => api(`/api/people/${modalTarget?.id}/relationship-claims`, token, { method: 'POST', body: jsonBody({ relation: values.claim_relation, ...(values.claim_target_kind === 'person' ? { target_person_id: values.target_person_id } : { target_entity_id: values.target_entity_id }), source_excerpt: values.source_excerpt, source_url: values.source_url, source_date: values.source_date }) }),
      socialScan: () => api(`/api/cases/${caseId}/social/scan`, token, { method: 'POST', body: jsonBody({ handle: values.social_handle, query_term: values.social_query, limit: Number(values.social_limit) }) }),
      socialClaim: () => api(`/api/people/${values.source_person_id}/relationship-claims`, token, { method: 'POST', body: jsonBody({ relation: values.claim_relation, ...(values.claim_target_kind === 'person' ? { target_person_id: values.target_person_id } : { target_entity_id: values.target_entity_id }), source_excerpt: values.source_excerpt, source_url: values.source_url, source_date: values.source_date, source_suggestion_id: modalTarget.id, account_identity_evidence: values.account_identity_evidence }) }),
      solarCheck: () => api(`/api/photos/${values.photo_id}/solar-checks`, token, { method: 'POST', body: jsonBody({ captured_at: values.captured_at, capture_time_source: values.capture_time_source, object_height: Number(values.object_height), shadow_length: Number(values.shadow_length), time_uncertainty_minutes: Number(values.time_uncertainty_minutes), shadow_azimuth_deg: values.shadow_azimuth_deg === '' ? null : Number(values.shadow_azimuth_deg), direction_source: values.direction_source || null, tolerance_deg: Number(values.tolerance_deg), annotation: values.annotation }) }),
      entity: () => api(`/api/cases/${caseId}/entities`, token, { method: 'POST', body: jsonBody({ type: values.type, value: values.value, label: values.label || null }) }),
      link: () => api(`/api/cases/${caseId}/links`, token, { method: 'POST', body: jsonBody({ source_id: values.source_id, target_id: values.target_id, relation: values.relation }) }),
      location: () => api(`/api/photos/${values.photo_id}/locations`, token, { method: 'POST', body: jsonBody({ latitude: Number(values.latitude), longitude: Number(values.longitude), label: values.label, evidence: { note: values.evidence } }) }),
    };
    setBusy(true);
    try {
      const saved = await tasks[kind]();
      await load(token, caseId);
      setModal(null);
      if (kind === 'location' && saved?.id) { setMode('globe'); setLocationId(saved.id); setSelectedKey(`location:${saved.id}`); }
      else if (kind === 'entity' && saved?.id) { setMode('graph'); setSelectedKey(`entity:${saved.id}`); }
      else if (kind === 'personLookup' && saved?.subject?.id) { setMode('people'); setSelectedKey(`entity:${saved.subject.id}`); }
      else if (['accountCheck', 'profileImport'].includes(kind) && saved?.subject?.id) { setMode('people'); setSelectedKey(`entity:${saved.subject.id}`); }
      else if (kind === 'personRecord' && saved?.id) { setMode('people'); setSelectedKey(`person:${saved.id}`); }
      else if (kind === 'profileMatch' && saved?.id) { setMode('people'); setSelectedKey(`match:${saved.id}`); }
      else if (['relationshipClaim', 'socialClaim'].includes(kind) && saved?.id) { setMode('people'); setSelectedKey(`claim:${saved.id}`); }
      else if (kind === 'socialScan') { setMode('people'); setSelectedKey(null); }
      else if (kind === 'solarCheck' && saved?.photo_id) { setMode('photos'); setSelectedKey(`photo:${saved.photo_id}`); }
      else if (kind === 'lookup' && saved?.subject?.id) { setMode('graph'); setSelectedKey(`entity:${saved.subject.id}`); }
      else if (kind === 'link') setMode('graph');
      if (kind === 'personLookup') {
        const sources = Object.values(saved?.sources || {});
        const found = sources.reduce((total, source) => total + (source.saved || 0), 0);
        const failed = sources.filter(source => source.status === 'error').length;
        notify(`${found} public candidates saved${failed ? `; ${failed} sources failed. Check source status.` : '. Review each source before linking it to anyone.'}`);
      } else notify(kind === 'accountCheck' ? `${saved?.counts?.found || 0} usernames found; ${saved?.counts?.blocked || 0} blocked, ${saved?.counts?.unknown || 0} unknown. Owners remain unverified.` : kind === 'profileImport' ? 'Public profile saved as an unreviewed name lead.' : kind === 'socialScan' ? `${saved?.fetched || 0} feed items read; ${saved?.matched || 0} matches, ${saved?.saved || 0} new suggestions. Review each post.` : kind === 'lookup' ? 'Public-source lookup finished. Review the source and profile in Network.' : kind === 'profileMatch' ? 'Profile linked as unreviewed. Check evidence before deciding.' : ['relationshipClaim', 'socialClaim'].includes(kind) ? 'Sourced claim saved as unreviewed.' : kind === 'solarCheck' ? 'Shadow compared with saved candidates; location reviews are unchanged.' : 'Case record saved.');
    }
    catch (error) { throw error; }
    finally { setBusy(false); }
  };
  const upload = async event => {
    const file = event.target.files?.[0]; event.target.value = '';
    if (!file) return;
    if (demo) { setModal('connect'); return; }
    if (file.size > 20 * 1024 * 1024) { notify('Photos must be 20 MB or smaller.'); return; }
    const body = new FormData(); body.append('file', file);
    setBusy(true);
    try {
      const photo = await api(`/api/cases/${caseId}/photos`, token, { method: 'POST', body });
      await load(token, caseId);
      setMode('photos');
      setSelectedKey(`photo:${photo.id}`);
      notify(`${file.name} photo added.`);
    } catch (error) { notify(error.message); }
    finally { setBusy(false); }
  };
  const uploadVideo = async event => {
    const file = event.target.files?.[0]; event.target.value = '';
    if (!file) return;
    if (demo) { setModal('connect'); return; }
    if (file.size > 100 * 1024 * 1024) { notify('Videos must be 100 MB or smaller.'); return; }
    const body = new FormData(); body.append('file', file);
    setBusy(true);
    try {
      const video = await api(`/api/cases/${caseId}/videos`, token, { method: 'POST', body });
      await load(token, caseId);
      setMode('videos');
      setSelectedKey(`video:${video.id}`);
      notify(`${file.name} added with sampled frames. Open a frame for visual and location analysis.`);
    } catch (error) { notify(error.message); }
    finally { setBusy(false); }
  };
  const runPhoto = (action, photoId) => run(() => api(`/api/photos/${photoId}/${action}`, token, { method: 'POST' }), result => action === 'predict' || action === 'predict-geoclip' ? result.status === 'queued' ? 'PLONK analysis is already running.' : result.status === 'empty' ? `${action === 'predict' ? 'PLONK' : 'GeoCLIP'} returned no candidates. Review other evidence.` : `${result.locations.length} unverified ${action === 'predict' ? 'PLONK' : 'GeoCLIP'} candidates saved.` : action === 'inspect' ? 'Visual clues updated.' : action === 'clues/search' ? 'Place names checked.' : 'OCR analysis rerun.');
  const runStreet = location => run(() => api(`/api/photos/${location.photo_id}/street-references`, token, { method: 'POST', body: jsonBody({ location_id: location.id, radius_km: 2 }) }), result => result.status === 'no_imagery' ? 'No Panoramax street images found within 2 km.' : result.status === 'images_unavailable' ? 'Nearby street images were listed, but none could be read.' : `${result.locations.length} unreviewed street-image leads saved from ${result.downloaded_count} comparisons.`);
  const review = (kind, id, status) => {
    if (kind === 'match') {
      run(() => api(`/api/profile-matches/${id}`, token, { method: 'PATCH', body: jsonBody({ review_status: status }) }), 'Person–profile decision saved.');
      return;
    }
    if (kind === 'claim') {
      run(() => api(`/api/relationship-claims/${id}`, token, { method: 'PATCH', body: jsonBody({ review_status: status }) }), 'Relationship evidence decision saved.');
      return;
    }
    const prefix = kind === 'clue' ? 'visual-clues' : kind === 'location' ? 'locations' : 'entities';
    run(() => api(`/api/${prefix}/${id}/review`, token, { method: 'PATCH', body: jsonBody({ status }) }), 'Review decision saved.');
  };
  const reviewSocial = (id, status) => run(() => api(`/api/social-suggestions/${id}/review`, token, { method: 'PATCH', body: jsonBody({ status }) }), 'Public post suggestion decision saved.');
  const exportCase = async () => {
    if (demo) { setModal('connect'); return; }
    setBusy(true);
    try { const response = await api(`/api/cases/${caseId}/bundle`, token, { raw: true }); const blob = await response.blob(); const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = `osint-pinboard-${caseId.slice(0, 8)}.zip`; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000); notify('Case bundle downloaded.'); }
    catch (error) { notify(error.message); }
    finally { setBusy(false); }
  };

  return <div className={`cc-shell page-${mode} ${selectedKey ? 'has-selection' : ''} ${leftOpen ? '' : 'left-closed'} ${rightOpen ? '' : 'right-closed'}`}>
    <header className="cc-topbar">
      <div className="cc-brand" aria-label="OSINT Pinboard"><div className="cc-brand-orbit"><Crosshair size={20} strokeWidth={1.3}/></div><div><strong>OSINT<span> / PINBOARD</span></strong><small>GEO EVIDENCE SYSTEM</small></div></div>
      <nav className="cc-topnav" aria-label="Views">{modes.map(({ id, text, icon: Icon }) => <button key={id} className={mode === id ? 'active' : ''} aria-label={text} aria-current={mode === id ? 'page' : undefined} title={text} onClick={() => setMode(id)}><Icon size={15}/><span>{text}</span></button>)}</nav>
      <div className="cc-topmeta"><span className="cc-live"><i/>{demo ? 'PREVIEW' : 'LOCAL'}</span><span className="cc-topcount">GEO <b>{counts.locations}</b></span><span className="cc-topcount">NODES <b>{counts.entities + counts.clues + counts.locations + personRecords.length}</b></span><time>{clock}</time><button onClick={() => setModal('connect')} aria-label="Local connection"><Database size={17}/></button></div>
    </header>

    <aside className={`cc-left ${mode === 'graph' ? 'graph-context' : ''} ${leftOpen ? '' : 'collapsed'}`}>
      <div className="cc-left-top"><span className="cc-rail-kicker">INVESTIGATION / CASE</span><div className="cc-case-select"><select aria-label="Select case" value={caseId} onChange={event => selectCase(event.target.value)}>{cases.length ? cases.map(item => <option key={item.id} value={item.id}>{item.title}</option>) : <option value="">No cases</option>}</select><ChevronDown size={15}/><button onClick={() => openAction('case')} title="New case" aria-label="New case"><Plus size={16}/></button></div>{caseData && <><p>{caseData.notes || 'A local case linking photos and public sources.'}</p><div className="cc-case-actions"><button onClick={() => openAction('editCase', caseData)}><Pencil size={13}/> Edit case</button><button onClick={() => openAction('deleteCase', caseData)}><Trash2 size={13}/> Delete</button></div></>}</div>
      {mode === 'graph' ? <><div className="cc-rail-section"><div className="cc-section-head"><span>ENTITY EXPLORER</span><b>{graphRecords.length}</b></div><div className="cc-search"><Search size={15}/><input aria-label="Search entities" placeholder="Search name or value" value={search} onChange={event => setSearch(event.target.value)}/></div></div><div className="cc-entity-scroll">{graphRecords.map(item => <button key={item.id} className={selectedKey === `entity:${item.id}` ? 'active' : ''} onClick={() => setSelectedKey(`entity:${item.id}`)}><span className={`cc-entity-dot ${item.type}`}/><span>{item.label || item.value}</span><em>{entityText[item.type] || item.type}</em></button>)}{!graphRecords.length && <p>No matching entities.</p>}</div><div className="cc-left-actions"><button onClick={() => openAction('entity')}><Plus size={15}/> Add entity</button><button onClick={() => openAction('link')}><Link2 size={15}/> Add relationship</button><button className="cc-person-button" onClick={() => openAction('personLookup')}><Users size={15}/> Search a name</button></div></> : <>
        {mode === 'people' ? <div className="cc-rail-section cc-people-sources"><div className="cc-section-head"><span>RECENT PERSON SOURCES</span><Activity size={15}/></div>{personSources.map(([name, label]) => { const run = peopleRuns.get(name); return <div className="cc-people-source" key={name}><span>{label}</span><b className={run?.status || 'not-run'}>{run?.status === 'ok' ? 'Results' : run?.status === 'error' ? 'Error' : run?.status === 'empty' ? 'No match' : 'Not run'}</b></div>; })}<p>Latest status for each source in this case.</p></div> : <div className="cc-rail-section"><div className="cc-section-head"><span>DATA LAYERS</span><Layers3 size={15}/></div><div className="cc-layer-list">{Object.entries(layerNames).map(([key, label]) => <button key={key} className={layers[key] ? 'on' : ''} aria-pressed={layers[key]} onClick={() => setLayers(current => ({ ...current, [key]: !current[key] }))}><span className="cc-layer-icon" style={{ '--layer': layerColors[key] }}><CircleDot size={14}/></span><span>{label}</span><b>{locations.filter(loc => bucket(loc.method) === key).length}</b><i className="cc-switch"/></button>)}</div></div>}
        <div className="cc-rail-section cc-case-evidence"><div className="cc-section-head"><span>CASE INDEX</span></div><button onClick={() => setMode('photos')}><FileImage size={16}/><span>Photo evidence</span><strong>{counts.photos.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('videos')}><Film size={16}/><span>Video evidence</span><strong>{counts.videos.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('photos')}><FileSearch size={16}/><span>Visual clues</span><strong>{counts.clues.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('people')}><Users size={16}/><span>People</span><strong>{personRecords.length.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('graph')}><Network size={16}/><span>Entities</span><strong>{counts.entities.toString().padStart(2,'0')}</strong></button></div>
        <div className="cc-rail-section cc-source-list"><div className="cc-section-head"><span>RECENT SOURCE ACTIVITY</span><Activity size={15}/></div>{snapshot?.runs.length ? [...snapshot.runs].reverse().slice(0,3).map(run => <div key={run.id}><i className={run.status}/><span><strong>{run.provider}</strong><small>{stamp(run.started_at)} · {run.status}</small></span></div>) : <p>No analysis runs yet.</p>}</div>
        <div className="cc-left-actions"><button onClick={openUpload}><Upload size={15}/> Add photo</button><button onClick={() => openAction('lookup')}><Search size={15}/> Source lookup</button><button className="cc-person-button" onClick={() => openAction('personLookup')}><Users size={15}/> Search a name</button></div>
      </>}
      <div className="cc-left-footer"><button onClick={() => setModal('connect')}><LockKeyhole size={14}/>{demo ? 'READ-ONLY DEMO' : 'LOCAL WORKSPACE'}<ArrowRight size={14}/></button></div>
    </aside>
    <button className="cc-rail-handle left" onClick={() => setLeftOpen(value => !value)} aria-label={leftOpen ? 'Collapse left panel' : 'Expand left panel'} title={leftOpen ? 'Collapse layers panel' : 'Expand layers panel'}>{leftOpen ? <ArrowLeft size={14}/> : <ArrowRight size={14}/>}<span>LAYERS</span></button>

    <main className={`cc-main mode-${mode}`}>
      {!caseData ? <div className="cc-no-case"><Crosshair size={40}/><h1>No case selected</h1><p>Create a case to collect photos and public sources.</p><button onClick={() => openAction('case')}>Create case <ArrowRight size={16}/></button></div> : <>
        {(mode === 'globe' || mode === 'overview') && <div className="cc-map-stage"><DeferredView label="3D globe"><StageGlobe locations={visibleLocations} selected={selectedLocation} onSelect={selectGlobeLocation}/></DeferredView><div className="cc-map-heading"><span>CASE / {caseData.id.slice(0, 8).toUpperCase()}</span><h1>{caseData.title}</h1><p>Select a candidate to inspect its photo and evidence.</p></div><div className="cc-map-index"><span>GEO POINTS</span><strong>{visibleLocations.length.toString().padStart(2,'0')}</strong></div></div>}
        {mode === 'overview' && <div className="cc-overview-graph"><div className="cc-stage-section-head"><span>RELATIONSHIP GRAPH</span><button onClick={() => setMode('graph')}>Full view <ArrowRight size={13}/></button></div><DeferredView label="Relationship graph"><InvestigationGraph snapshot={snapshot} onSelect={setSelectedKey}/></DeferredView></div>}
        {mode === 'graph' && <div className="cc-network-view"><div className="cc-stage-section-head"><span>RELATIONSHIP GRAPH <em>/{counts.entities + counts.clues + counts.locations + personRecords.length} NODES</em></span><button onClick={() => openAction('link')}><Plus size={14}/> Add relationship</button></div><DeferredView label="Relationship graph"><InvestigationGraph snapshot={snapshot} onSelect={setSelectedKey}/></DeferredView><div className="cc-graph-legend"><span><i className="dashed"/> Belongs to case</span><span><i/> Recorded relationship · derived clue</span><span>DRAG / ZOOM TO EXPLORE</span></div></div>}
        {mode === 'people' && <PeopleView people={people} personRecords={personRecords} profileMatches={profileMatches} relationshipClaims={relationshipClaims} socialSuggestions={socialSuggestions} accountChecks={accountChecks} profilesById={profileById} placesById={placesById} personProfiles={personProfiles} observations={snapshot.observations} onLookup={target => openAction('personLookup', target)} onScan={() => openAction('socialScan')} onReviewSocial={reviewSocial} onSelect={setSelectedKey} onManage={openAction}/>}
        {mode === 'photos' && <div className="cc-content-view"><div className="cc-content-head"><span>PHOTO INTELLIGENCE / {counts.photos} FILES</span><button onClick={openUpload}><ImagePlus size={15}/> Upload photo</button></div><h1>Photos and extracted clues</h1><p>Review GPS, OCR, visual clues, and location candidates for each photo.</p>{snapshot.photos.length ? <div className="cc-photo-grid">{snapshot.photos.map(photo => <button key={photo.id} className={selectedKey === `photo:${photo.id}` ? 'active' : ''} onClick={() => setSelectedKey(`photo:${photo.id}`)}><div className="cc-photo-thumb"><PhotoImage photo={photo} token={token} demo={demo}/></div><span>PHOTO / {photo.id.slice(0,8)}</span><strong>{photo.display_name || photo.original_name}</strong><small>{snapshot.visual_clues.filter(x => x.photo_id === photo.id).length} VISUAL CLUES · {snapshot.locations.filter(x => x.photo_id === photo.id).length} GEO POINTS</small></button>)}</div> : <div className="cc-content-empty"><FileImage size={28}/><strong>No photos yet</strong><button onClick={openUpload}>Add photo <ArrowRight size={15}/></button></div>}<LocationComparison photo={selectedPhotoForComparison} snapshot={snapshot} onSelect={selectLocation}/></div>}
        {mode === 'videos' && <div className="cc-content-view"><div className="cc-content-head"><span>VIDEO INTELLIGENCE / {counts.videos} FILES</span><button onClick={openVideoUpload}><Film size={15}/> Upload video</button></div><h1>Video evidence</h1><p>Review source metadata and sampled frames. Open a frame to run OCR, visual clues, and location analysis.</p>{counts.videos ? <div className="cc-video-grid">{snapshot.videos.map(video => { const frames = (snapshot.video_frames || []).filter(frame => frame.video_id === video.id); const cover = snapshot.photos.find(photo => photo.id === frames[0]?.photo_id); return <button key={video.id} className={selectedKey === `video:${video.id}` ? 'active' : ''} onClick={() => setSelectedKey(`video:${video.id}`)}><div className="cc-video-cover">{cover ? <PhotoImage photo={cover} token={token} demo={demo}/> : <Film size={32}/>}<span>{video.metadata.duration_seconds}s</span></div><span>VIDEO / {video.id.slice(0,8)}</span><strong>{video.original_name}</strong><small>{frames.length} FRAMES · {video.metadata.width} × {video.metadata.height}</small></button>; })}</div> : <div className="cc-content-empty"><Film size={28}/><strong>No videos yet</strong><p>Upload a local MP4, MOV, or WebM file (up to 100 MB and 5 minutes).</p><button onClick={openVideoUpload}>Add video <ArrowRight size={15}/></button></div>}</div>}
        {mode === 'activity' && <div className="cc-content-view"><div className="cc-content-head"><span>CASE HISTORY / SOURCE LOG</span><button onClick={exportCase}><ArrowDownToLine size={15}/> Case bundle</button></div><h1>Activity and sources</h1><p>Observations and analysis runs appear in recorded order.</p><div className="cc-log-list">{[...snapshot.observations.map(item => ({ ...item, event: 'observation', time: item.captured_at })), ...snapshot.runs.map(item => ({ ...item, event: 'run', time: item.started_at }))].sort((a,b) => String(b.time).localeCompare(String(a.time))).map(item => <div key={item.id} className="cc-log-row"><span className={`cc-log-dot ${item.event}`}/><time>{stamp(item.time)}</time><div><strong>{item.event === 'run' ? item.provider : item.claim}</strong><small>{item.event === 'run' ? item.message : item.source}</small>{item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">Original source ↗</a>}</div><em>{item.event === 'run' ? item.status : 'OBSERVATION'}</em></div>)}{!snapshot.observations.length && !snapshot.runs.length && <div className="cc-content-empty"><Activity size={28}/><strong>No activity yet</strong></div>}</div></div>}
        {(mode === 'globe' || mode === 'overview') && <div className="cc-map-dock"><button className={mode === 'globe' ? 'active' : ''} onClick={() => setMode('globe')}><Globe2 size={16}/> 3D GLOBE</button><button className={mode === 'overview' ? 'active' : ''} onClick={() => setMode('overview')}><Layers3 size={16}/> OVERVIEW</button><button onClick={() => setMode('graph')}><GitBranch size={16}/> NETWORK</button><div><span>VISIBLE</span><b>{visibleLocations.length}</b><span> / TOTAL</span><b>{locations.length}</b></div></div>}
      </>}
    </main>

    <aside ref={rightRef} className={`cc-right ${rightOpen ? '' : 'collapsed'}`}><div className="cc-right-heading"><div><span className="cc-rail-kicker">INTELLIGENCE / CASE</span><h2>{selectedKey ? 'Selected record' : mode === 'people' ? 'Profile review queue' : 'Evidence queue'}</h2></div>{selectedKey && <button onClick={() => { setSelectedKey(null); setLocationId(null); }} aria-label="Clear selection"><X size={17}/></button>}</div>
      {selectedKey ? <RecordPanel key={selectedKey} selectedKey={selectedKey} initialMapOpen={mapAutoOpenId === selectedKey?.slice(9)} snapshot={snapshot} token={token} demo={demo} capabilities={capabilities} onReview={review} onRunPhoto={runPhoto} onRunStreet={runStreet} onManage={openAction} onSelect={setSelectedKey} onClose={() => { setSelectedKey(null); setLocationId(null); }} onMap={loc => { setMode('globe'); setLocationId(loc.id); }}/> : mode === 'people' ? <PeopleQueue claims={pendingClaims} matches={pendingMatches} profiles={pendingProfiles} people={personRecords} placesById={placesById} onSelect={setSelectedKey}/> : <div className="cc-right-scroll"><div className="cc-section-head"><span>LOCATION CANDIDATES</span><b>{visibleLocations.length}</b></div>{visibleLocations.length ? visibleLocations.map((loc, index) => <button className="cc-candidate" key={loc.id} onClick={() => selectLocation(loc)}><span className="cc-candidate-no">{String(index + 1).padStart(2,'0')}</span><span><strong>{loc.label || `${loc.latitude.toFixed(4)}, ${loc.longitude.toFixed(4)}`}</strong><small>{loc.nearby_place ? `${loc.nearby_place.name} · ${loc.nearby_place.distance_km} km · ` : ''}{methodText[loc.method] || loc.method}{loc.source_visual_clue_review_status === 'rejected' ? ' · Source clue rejected' : loc.source_visual_clue_review_status === 'missing' ? ' · Source clue missing' : ''}</small></span><Status value={loc.review_status}/><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No visible location candidates.</p>}<div className="cc-section-head with-margin"><span>VISUAL CLUES</span><b>{counts.clues}</b></div>{snapshot?.visual_clues.length ? snapshot.visual_clues.slice(0,5).map(clue => <button className="cc-clue" key={clue.id} onClick={() => setSelectedKey(`clue:${clue.id}`)}><span><FileSearch size={16}/></span><div><strong>{clue.label}</strong><small>{clueText[clue.kind] || clue.kind} · {stamp(clue.created_at)}</small></div><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No visual clues extracted.</p>}<div className="cc-right-note"><ShieldCheck size={16}/><p>A candidate coordinate or model score does not confirm the capture site. Compare it with the photo and original sources.</p></div></div>}
      <div className="cc-right-actions">{mode === 'people' ? <button onClick={() => openAction('personLookup')}><Users size={15}/> Search a name</button> : <button onClick={() => openAction('location')}><MapPin size={15}/> Add candidate</button>}<button onClick={exportCase}><ArrowDownToLine size={15}/> Export case</button></div>
    </aside>
    <button className="cc-rail-handle right" onClick={() => setRightOpen(value => !value)} aria-label={rightOpen ? 'Collapse right panel' : 'Expand right panel'} title={rightOpen ? 'Collapse evidence panel' : 'Expand evidence panel'}><span>INTEL</span>{rightOpen ? <ArrowRight size={14}/> : <ArrowLeft size={14}/>}</button>

    <div className="cc-statusbar"><span><i/> {demo ? 'ILLUSTRATIVE DATA — READ ONLY' : 'LOCAL CASE DATA'}</span><span>EXIF · OCR · VISUAL · PLONK</span><span>MEDIA FILES STAY LOCAL · LOCATION SEARCH SENDS PHRASES ON REQUEST</span></div>
    <input ref={uploadRef} type="file" accept="image/jpeg,image/png,image/webp,image/tiff" hidden onChange={upload}/>
    <input ref={videoUploadRef} type="file" accept="video/mp4,video/quicktime,video/webm,.mov" hidden onChange={uploadVideo}/>
    {modal && <FormModal key={`${modal}:${modalTarget?.id || ''}`} kind={modal} target={modalTarget} onClose={() => { setModal(null); setModalTarget(null); }} onSubmit={submit} onDemo={backToDemo} snapshot={snapshot} busy={busy} demo={demo} token={token} capabilities={capabilities}/>}
    {busy && <div className="cc-busy"><LoaderCircle size={15} className="cc-spin"/> Processing</div>}
    {toast && <div className="cc-toast" role="status"><Info size={16}/><span>{toast}</span><button onClick={() => setToast('')} aria-label="Dismiss notification"><X size={15}/></button></div>}
  </div>;
}
