import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, ArrowDownToLine, ArrowLeft, ArrowRight, Camera, Check, ChevronDown, CircleDot, Compass, Crosshair, Database, FileImage, FileSearch, GitBranch, Globe2, ImagePlus, Info, Layers3, Link2, LoaderCircle, LockKeyhole, MapPin, Network, Pencil, Plus, Radar, RefreshCcw, Search, ShieldCheck, Sparkles, Trash2, Upload, Users, X } from 'lucide-react';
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
  { id: 'activity', text: 'ACTIVITY', icon: Activity },
];
const layerNames = { exif: 'EXIF GPS', geoclip: 'GEOCLIP MODEL', document: 'DOCUMENT MATCH', manual: 'MANUAL POINTS' };
const layerColors = { exif: '#f1c4c4', geoclip: '#ef5059', document: '#bd858b', manual: '#d7a4a4' };
const personSources = [
  ['wikidata_people', 'Wikidata'],
  ['openalex_people', 'OpenAlex'],
  ['github_people', 'GitHub'],
  ['bluesky_people', 'Bluesky'],
];
const bucket = method => method === 'ocr_wikipedia' || method === 'visual_wikipedia' ? 'document' : method;
const stamp = value => { const date = new Date(value); return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('en-US', { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date); };
const jsonSummary = object => Object.entries(object || {}).map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : String(value)}`).join(' · ');

function useUtcClock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => { const timer = window.setInterval(() => setNow(new Date()), 1000); return () => window.clearInterval(timer); }, []);
  return now.toISOString().slice(11, 19) + ' UTC';
}

function Status({ value }) { return <span className={`cc-status ${value || 'unreviewed'}`}>{statusText[value] || 'Unreviewed'}</span>; }

function PeopleView({ people, personRecords, profileMatches, profilesById, personProfiles, observations, onLookup, onSelect, onManage }) {
  const sourceFor = profile => observations.find(item => item.entity_id === profile.id && item.data?.match_basis) || observations.find(item => item.entity_id === profile.id && item.source_url);
  const isAccount = source => Boolean(source?.data?.platform || ['GitHub', 'Bluesky'].includes(source?.source));
  const candidateRow = profile => {
    const source = sourceFor(profile);
    const basis = source?.data?.match_basis === 'listed_social_identifier' ? 'Directory-listed handle' : 'Matching display name';
    return <button key={profile.id} onClick={() => onSelect(`entity:${profile.id}`)}>
      <span><strong>{profile.label || profile.value}</strong><small>{source?.source || 'Public source'} · {basis}</small></span>
      <Status value={profile.review_status}/><ArrowRight size={14}/>
    </button>;
  };
  return <div className="cc-content-view cc-people-view">
    <div className="cc-content-head cc-people-head"><h1>People and public profiles</h1><div className="cc-person-head-actions"><button onClick={() => onManage('personRecord')}><Plus size={15}/> Add person record</button><button onClick={() => onLookup()}><Users size={15}/> Search a name</button></div></div>
    <p>Keep people with the same name in separate records. Public search results remain shared leads until you link and review a profile for one person.</p>
    <div className="cc-person-section-title"><h2>Distinct person records</h2><span>{personRecords.length}</span></div>
    {personRecords.length ? <div className="cc-person-list">{personRecords.map(person => {
      const matches = profileMatches.filter(item => item.person_id === person.id);
      return <section className="cc-person-card cc-distinct-person" key={person.id}>
        <div className="cc-person-card-head"><div><h2>{person.display_name}</h2><small>{person.distinguishing_details}</small></div><button onClick={() => onManage('profileMatch', person)}><Link2 size={14}/> Link profile</button></div>
        <div className="cc-person-candidates">{matches.length ? matches.map(match => {
          const profile = profilesById.get(match.profile_id);
          return <button key={match.id} onClick={() => onSelect(`match:${match.id}`)}><span><strong>{profile?.label || profile?.value || 'Deleted profile'}</strong><small>{match.evidence}</small></span><Status value={match.review_status}/><ArrowRight size={14}/></button>;
        }) : <p>No profiles linked to this person. Add a public profile and record why it might belong here.</p>}</div>
        <button className="cc-person-detail" onClick={() => onSelect(`person:${person.id}`)}>View person record <ArrowRight size={14}/></button>
      </section>;
    })}</div> : <div className="cc-content-empty cc-person-record-empty"><Users size={30}/><strong>No distinct people recorded</strong><p>Add one record per person, including a detail that distinguishes people with the same name.</p><button onClick={() => onManage('personRecord')}>Add person record <ArrowRight size={15}/></button></div>}
    <div className="cc-person-section-title"><h2>Name searches · shared leads</h2><span>{people.length}</span></div>
    {people.length ? <div className="cc-person-list">{people.map(person => {
      const profiles = personProfiles(person.id);
      const accounts = profiles.filter(profile => isAccount(sourceFor(profile)));
      const records = profiles.filter(profile => !isAccount(sourceFor(profile)));
      return <section className="cc-person-card" key={person.id}>
        <div className="cc-person-card-head"><div><h2>{person.label || person.value}</h2><small>{profiles.length} public profile candidates · name search {person.id.slice(0,8)}</small></div><button onClick={() => onLookup(person)}><RefreshCcw size={14}/> Search again</button></div>
        {profiles.length ? <>
          {accounts.length > 0 && <div className="cc-person-group"><h3>Accounts <span>{accounts.length}</span></h3><div className="cc-person-candidates">{accounts.map(candidateRow)}</div></div>}
          {records.length > 0 && <div className="cc-person-group"><h3>Reference records <span>{records.length}</span></h3><div className="cc-person-candidates">{records.map(candidateRow)}</div></div>}
        </> : <p className="cc-person-empty">No profiles saved. Check the source status at left, then search again if needed.</p>}
        <button className="cc-person-detail" onClick={() => onSelect(`entity:${person.id}`)}>View name search <ArrowRight size={14}/></button>
      </section>;
    })}</div> : <div className="cc-content-empty"><Users size={30}/><strong>No names searched yet</strong><p>Search a name to collect public account and reference candidates.</p><button onClick={() => onLookup()}>Search a name <ArrowRight size={15}/></button></div>}
  </div>;
}

function PeopleQueue({ matches, profiles, onSelect }) {
  return <div className="cc-right-scroll cc-people-queue">
    <div className="cc-section-head"><span>PERSON–PROFILE LINKS</span><b>{matches.length}</b></div>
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

function FormModal({ kind, target, onClose, onSubmit, onDemo, snapshot, busy, demo }) {
  const formRef = useRef(null);
  const returnFocus = useRef(document.activeElement);
  const closeRef = useRef(onClose);
  const [error, setError] = useState('');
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
  const [values, setValues] = useState({ title: target?.title || '', display_name: target?.display_name || target?.original_name || '', distinguishing_details: target?.distinguishing_details || '', notes: target?.notes || '', type: 'domain', lookup_type: 'auto', value: target?.value || '', label: '', relation: '', source_id: '', target_id: '', profile_id: target?.profile_id || '', photo_id: '', latitude: '', longitude: '', evidence: target?.evidence || '', source_url: target?.source_url || '', token: '' });
  const set = (key, value) => { setValues(prev => ({ ...prev, [key]: value })); setError(''); };
  const heading = { connect: 'Connect local workspace', case: 'Create case', editCase: 'Edit case', deleteCase: 'Delete case', editPhoto: 'Edit photo details', deletePhoto: 'Delete photo', personRecord: 'Add person record', editPersonRecord: 'Edit person record', deletePersonRecord: 'Delete person record', profileMatch: 'Link public profile', editProfileMatch: 'Edit profile evidence', deleteProfileMatch: 'Remove profile link', lookup: 'Public-source lookup', personLookup: 'Search a name', entity: 'Add entity', link: 'Add relationship', location: 'Add location candidate' }[kind];
  const input = (name, key, props = {}) => <label className="cc-field"><span>{name}</span><input value={values[key]} onChange={event => set(key, event.target.value)} {...props}/></label>;
  const select = (name, key, options) => <label className="cc-field"><span>{name}</span><select required value={values[key]} onChange={event => set(key, event.target.value)}><option value="">Select</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>;
  const entities = (snapshot?.entities || []).map(item => ({ value: item.id, label: item.label || item.value }));
  const linkedIds = new Set(kind === 'profileMatch' ? (snapshot?.profile_matches || []).filter(item => item.person_id === target?.id).map(item => item.profile_id) : []);
  const profiles = (snapshot?.entities || []).filter(item => item.type === 'profile' && !linkedIds.has(item.id)).map(item => ({ value: item.id, label: item.label || item.value }));
  const photos = (snapshot?.photos || []).map(item => ({ value: item.id, label: item.display_name || item.original_name }));
  return <div className="cc-modal-scrim" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}><form ref={formRef} className="cc-modal" role="dialog" aria-modal="true" aria-labelledby="cc-modal-title" onSubmit={async event => { event.preventDefault(); setError(''); try { await onSubmit(kind, values); } catch (failure) { setError(failure.message || 'Action failed. Try again.'); } }}>
    <header><span>OSINT PINBOARD / ACTION</span><button type="button" onClick={onClose} aria-label="Close dialog"><X size={18}/></button></header><h2 id="cc-modal-title">{heading}</h2>
    {kind === 'connect' && <><p className="cc-form-note">{demo && 'The preview is read-only. Connect to save or analyze case data. '}Run <code>pinboard serve</code>, then enter the value from <code>pinboard token</code>. The token stays in this browser tab session.</p>{input('Local API token', 'token', { type: 'password', required: true, placeholder: 'Paste token' })}</>}
    {(kind === 'case' || kind === 'editCase') && <>{input('Case name', 'title', { required: true, maxLength: 160, autoFocus: true, placeholder: 'E.g. street photo inquiry' })}<label className="cc-field"><span>Description</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={3} maxLength={20000} placeholder="Scope and notes"/></label></>}
    {kind === 'editPhoto' && <>{input('Display name', 'display_name', { required: true, maxLength: 255, autoFocus: true })}<label className="cc-field"><span>Investigator notes</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={4} maxLength={20000} placeholder="What should reviewers know about this image?"/></label><p className="cc-form-note">The original filename, file contents, and checksum stay intact.</p></>}
    {kind === 'deleteCase' && <p className="cc-form-note">Delete <strong>{target?.title}</strong> and its photos, analysis results, and linked records from this local workspace? This cannot be undone.</p>}
    {kind === 'deletePhoto' && <p className="cc-form-note">Delete <strong>{target?.display_name || target?.original_name}</strong>, its file, visual clues, and location candidates? This cannot be undone.</p>}
    {(kind === 'personRecord' || kind === 'editPersonRecord') && <>{input('Person name', 'display_name', { required: true, maxLength: 120, autoFocus: true, placeholder: 'Full name' })}{input('Distinguishing details', 'distinguishing_details', { required: true, maxLength: 500, placeholder: 'E.g. researcher at Example University' })}<label className="cc-field"><span>Investigator notes</span><textarea value={values.notes} onChange={event => set('notes', event.target.value)} rows={3} maxLength={20000} placeholder="Additional context for this person record"/></label><p className="cc-form-note">A person record is a separate working identity. Its name alone does not verify any account.</p></>}
    {kind === 'deletePersonRecord' && <p className="cc-form-note">Delete <strong>{target?.display_name} · {target?.distinguishing_details}</strong> and its profile decisions? Shared search results and public profiles will remain.</p>}
    {kind === 'profileMatch' && <><p className="cc-form-note">Link a public profile to <strong>{target?.display_name} · {target?.distinguishing_details}</strong>. This begins as unreviewed.</p>{profiles.length ? select('Public profile', 'profile_id', profiles) : <p className="cc-form-note">No unlinked public profiles in this case. Run a name search or add a profile entity in NETWORK, or edit an existing link.</p>}{input('Why might this profile belong to this person?', 'evidence', { required: true, maxLength: 2000, placeholder: 'Describe the source and distinguishing evidence' })}{input('Evidence source URL', 'source_url', { type: 'url', placeholder: 'https://…' })}</>}
    {kind === 'editProfileMatch' && <>{input('Evidence for this person–profile link', 'evidence', { required: true, maxLength: 2000 })}{input('Evidence source URL', 'source_url', { type: 'url', placeholder: 'https://…' })}<p className="cc-form-note">Editing evidence does not change the current review decision.</p></>}
    {kind === 'deleteProfileMatch' && <p className="cc-form-note">Remove this person–profile link and its review decision? The person record and public profile will remain.</p>}
    {kind === 'lookup' && <>{input('Lookup target', 'value', { required: true, autoFocus: true, placeholder: 'Domain, IP, email, or account handle' })}<label className="cc-field"><span>Lookup as</span><select value={values.lookup_type} onChange={event => set('lookup_type', event.target.value)}><option value="auto">Detect automatically</option><option value="domain">Domain</option><option value="ip">IP address</option><option value="email">Email address</option><option value="username">Username · all account sources</option><option value="bluesky">Bluesky handle only</option></select></label><p className="cc-form-note">Choose Bluesky handle for names such as bsky.app; automatic detection treats dotted handles as domains. This sends the target to the selected public sources.</p></>}
    {kind === 'personLookup' && <>{input('Name to search', 'value', { required: true, autoFocus: true, maxLength: 120, placeholder: 'Full name' })}<p className="cc-form-note">This is a name search, not a unique person record. People who share a name may appear together. The name is sent to Wikidata, OpenAlex, GitHub, and Bluesky; all results require review.</p></>}
    {kind === 'entity' && <><label className="cc-field"><span>Type</span><select value={values.type} onChange={event => set('type', event.target.value)}>{['person','domain','ip','email','username','profile','text','other'].map(type => <option key={type} value={type}>{entityText[type] || type}</option>)}</select></label>{input('Value', 'value', { required: true, autoFocus: true, placeholder: 'Name or identifier' })}{input('Display name', 'label', { placeholder: 'Optional' })}</>}
    {kind === 'link' && <>{select('Source entity', 'source_id', entities)}{select('Target entity', 'target_id', entities)}{input('Relation and evidence', 'relation', { required: true, placeholder: 'E.g. mentioned on the same public page' })}</>}
    {kind === 'location' && <>{select('Source photo', 'photo_id', photos)}<div className="cc-form-grid">{input('Latitude', 'latitude', { required: true, type: 'number', step: 'any', min: -90, max: 90 })}{input('Longitude', 'longitude', { required: true, type: 'number', step: 'any', min: -180, max: 180 })}</div>{input('Candidate name', 'label')}{input('Evidence', 'evidence', { placeholder: 'Which photo detail supports this location?' })}</>}
    {error && <p className="cc-form-error" role="alert">{error}</p>}
    <footer>{kind === 'connect' && <button type="button" className="cc-button quiet" onClick={onDemo}>Use preview</button>}<button type="button" className="cc-button quiet" onClick={onClose}>Cancel</button><button type="submit" className={`cc-button bright ${kind.startsWith('delete') ? 'danger' : ''}`} disabled={busy || (kind === 'profileMatch' && !profiles.length)}>{busy ? <LoaderCircle size={15} className="cc-spin"/> : kind.startsWith('delete') ? <Trash2 size={15}/> : <ArrowRight size={15}/>} {kind === 'connect' ? 'Connect' : kind === 'lookup' || kind === 'personLookup' ? 'Run lookup' : kind.startsWith('delete') ? 'Delete permanently' : 'Save'}</button></footer>
  </form></div>;
}

function RecordPanel({ selectedKey, snapshot, token, demo, capabilities, onReview, onRunPhoto, onClose, onMap, onManage }) {
  const [mapOpen, setMapOpen] = useState(false);
  if (!selectedKey || !snapshot) return null;
  const [kind, id] = selectedKey.split(':');
  const record = kind === 'case' ? snapshot.case?.id === id && snapshot.case : kind === 'entity' ? snapshot.entities.find(x => x.id === id) : kind === 'person' ? (snapshot.person_records || []).find(x => x.id === id) : kind === 'match' ? (snapshot.profile_matches || []).find(x => x.id === id) : kind === 'photo' ? snapshot.photos.find(x => x.id === id) : kind === 'clue' ? snapshot.visual_clues.find(x => x.id === id) : kind === 'location' ? snapshot.locations.find(x => x.id === id) : null;
  if (!record) return null;
  const matchedPerson = kind === 'match' ? (snapshot.person_records || []).find(item => item.id === record.person_id) : null;
  const matchedProfile = kind === 'match' ? snapshot.entities.find(item => item.id === record.profile_id) : null;
  const title = kind === 'case' ? record.title : kind === 'photo' ? record.display_name || record.original_name : kind === 'person' ? record.display_name : kind === 'match' ? matchedProfile?.label || matchedProfile?.value || 'Public profile' : kind === 'entity' ? record.label || record.value : kind === 'clue' ? record.label : record.label || `${record.latitude.toFixed(4)}, ${record.longitude.toFixed(4)}`;
  const category = kind === 'case' ? 'CASE FILE' : kind === 'photo' ? 'PHOTO EVIDENCE' : kind === 'person' ? 'PERSON RECORD' : kind === 'match' ? 'PERSON–PROFILE DECISION' : kind === 'entity' ? entityText[record.type] || record.type : kind === 'clue' ? clueText[record.kind] || 'Visual clue' : methodText[record.method] || 'Location candidate';
  const photo = kind === 'photo' ? record : snapshot.photos.find(item => item.id === record.photo_id);
  return <div className="cc-record"><div className="cc-record-head"><span>{category}</span><button onClick={onClose} aria-label="Clear selection"><X size={16}/></button></div>
    {kind === 'photo' && <div className="cc-record-image"><PhotoImage photo={record} token={token} demo={demo}/></div>}
    <h2>{title}</h2>{record.review_status && <Status value={record.review_status}/>}
    {kind === 'photo' && <div className="cc-manage-actions"><button onClick={() => onManage('editPhoto', record)}><Pencil size={14}/> Edit details</button><button className="danger" onClick={() => onManage('deletePhoto', record)}><Trash2 size={14}/> Delete photo</button></div>}
    {kind === 'person' && <div className="cc-manage-actions"><button onClick={() => onManage('profileMatch', record)}><Link2 size={14}/> Link profile</button><button onClick={() => onManage('editPersonRecord', record)}><Pencil size={14}/> Edit</button><button className="danger" onClick={() => onManage('deletePersonRecord', record)}><Trash2 size={14}/> Delete</button></div>}
    {kind === 'match' && <div className="cc-manage-actions"><button onClick={() => onManage('editProfileMatch', record)}><Pencil size={14}/> Edit evidence</button><button className="danger" onClick={() => onManage('deleteProfileMatch', record)}><Trash2 size={14}/> Remove link</button></div>}
    <div className="cc-record-facts">
      {kind === 'case' && <><div><span>Photos</span><strong>{snapshot.photos.length}</strong></div><div><span>Entities</span><strong>{snapshot.entities.length}</strong></div><div><span>Location candidates</span><strong>{snapshot.locations.length}</strong></div></>}
      {kind === 'entity' && <><div><span>Value</span><strong>{record.value}</strong></div><div><span>Observations</span><strong>{snapshot.observations.filter(x => x.entity_id === id).length}</strong></div></>}
      {kind === 'person' && <><div><span>Name</span><strong>{record.display_name}</strong></div><div><span>Profile decisions</span><strong>{(snapshot.profile_matches || []).filter(item => item.person_id === id).length}</strong></div></>}
      {kind === 'match' && <><div><span>Person record</span><strong>{matchedPerson ? `${matchedPerson.display_name} · ${matchedPerson.distinguishing_details}` : 'Missing person'}</strong></div><div><span>Public profile</span><strong>{matchedProfile?.value || 'Missing profile'}</strong></div></>}
      {kind === 'photo' && <><div><span>Original file</span><strong>{record.original_name}</strong></div><div><span>OCR status</span><strong>{record.ocr_status || 'Not analyzed'}</strong></div><div><span>Location candidates</span><strong>{snapshot.locations.filter(x => x.photo_id === id).length}</strong></div><div><span>Visual clues</span><strong>{snapshot.visual_clues.filter(x => x.photo_id === id).length}</strong></div></>}
      {kind === 'clue' && <><div><span>Source</span><strong>{photo?.original_name || '—'}</strong></div><div><span>Region</span><strong>{Array.isArray(record.bbox) ? record.bbox.join(', ') : 'Entire image'}</strong></div></>}
      {kind === 'location' && <><div><span>Coordinates</span><strong>{record.latitude.toFixed(5)}, {record.longitude.toFixed(5)}</strong></div><div><span>Source</span><strong>{methodText[record.method] || record.method}</strong></div>{record.evidence?.visual_clue_id && <div><span>Visual source review</span><strong>{statusText[record.source_visual_clue_review_status] || 'Missing'}</strong></div>}{record.score != null && <div><span>Ranking score</span><strong>{record.score.toFixed(3)}</strong></div>}</>}
    </div>
    {kind === 'entity' && record.type === 'person' && <div className="cc-record-evidence"><span>NAME SEARCH</span><p>This record groups searches for the same name. It does not identify one person; different people with this name can share these candidate profiles.</p></div>}
    {kind === 'person' && <><div className="cc-record-evidence"><span>DISTINGUISHING DETAILS</span><p>{record.distinguishing_details}</p></div><div className="cc-record-evidence"><span>INVESTIGATOR NOTES</span><p>{record.notes || 'No additional notes.'}</p></div><div className="cc-record-evidence"><span>REVIEW BOUNDARY</span><p>This record separates a person from others with the same name. Profile ownership is decided for each link below, not by this name alone.</p></div></>}
    {kind === 'match' && <div className="cc-record-evidence"><span>LINK EVIDENCE</span><p>{record.evidence}</p>{record.source_url && <a href={record.source_url} target="_blank" rel="noreferrer">Open evidence source ↗</a>}</div>}
    {kind === 'entity' && record.type === 'profile' && snapshot.links.some(link => link.target_id === id && link.relation === 'possible_profile_name_match') && <div className="cc-record-evidence"><span>{snapshot.observations.some(item => item.entity_id === id && item.data?.match_basis === 'listed_social_identifier') ? 'SOURCE-LISTED HANDLE' : 'NAME MATCH ONLY'}</span><p>{snapshot.observations.some(item => item.entity_id === id && item.data?.match_basis === 'listed_social_identifier') ? 'A public Wikidata entry with this name lists the handle. Check the entry and account before associating it with anyone.' : 'This profile shares a displayed name with the search. Its owner has not been identified.'}</p></div>}
    {kind === 'location' && ['rejected', 'missing'].includes(record.source_visual_clue_review_status) && <div className="cc-record-evidence cc-source-warning"><span>VISUAL SOURCE {record.source_visual_clue_review_status.toUpperCase()}</span><p>{record.source_visual_clue_review_status === 'rejected' ? 'The visual clue behind this location was rejected. Reassess the candidate before confirming it.' : 'The visual clue behind this location is missing. Check the original evidence before confirming it.'}</p></div>}
    {kind === 'entity' && record.type === 'profile' && <a className="cc-text-action" href={record.value} target="_blank" rel="noreferrer"><ArrowRight size={15}/> Open public profile</a>}
    {kind === 'match' && matchedProfile && <a className="cc-text-action" href={matchedProfile.value} target="_blank" rel="noreferrer"><ArrowRight size={15}/> Open public profile</a>}
    {kind === 'case' && <div className="cc-record-evidence"><span>CASE NOTES</span><p>{record.notes || 'No case notes yet.'}</p></div>}
    {kind === 'photo' && <div className="cc-record-evidence"><span>INVESTIGATOR NOTES</span><p>{record.notes || 'No notes yet.'}</p></div>}
    {(kind === 'location' || kind === 'clue' || kind === 'photo') && <div className="cc-record-evidence"><span>{kind === 'photo' ? 'OCR TEXT' : 'EVIDENCE'}</span><p>{kind === 'photo' ? record.ocr_text || 'No text extracted' : jsonSummary(record.evidence) || 'No additional evidence'}</p></div>}
    {kind === 'location' && <><div className="cc-inline-map">{mapOpen ? <DeferredView label="Detailed map"><DetailMap location={record}/></DeferredView> : <div className="cc-map-gate"><p>Opening this map requests OpenStreetMap tiles for this candidate area.</p><button onClick={() => setMapOpen(true)}><MapPin size={14}/> Load detailed map</button></div>}</div><button className="cc-text-action" onClick={() => onMap(record)}><Globe2 size={15}/> View on globe <ArrowRight size={14}/></button></>}
    {kind === 'photo' && <div className="cc-photo-actions"><button disabled={!demo && capabilities?.vision === false} onClick={() => onRunPhoto('inspect', id)}><Sparkles size={15}/> Visual clues</button><button disabled={!demo && capabilities?.geoclip === false} onClick={() => onRunPhoto('predict', id)}><Compass size={15}/> GeoCLIP</button><button onClick={() => onRunPhoto('clues/search', id)}><Search size={15}/> Search place names</button><button disabled={!demo && capabilities?.tesseract === false} onClick={() => onRunPhoto('analyze', id)}><RefreshCcw size={15}/> Rerun OCR</button><p>Place-name search sends extracted phrases to Wikipedia.</p>{!demo && capabilities && (!capabilities.vision || !capabilities.geoclip || !capabilities.tesseract) && <p className="cc-capability-note">Unavailable here: {[!capabilities.vision && 'visual model', !capabilities.geoclip && 'GeoCLIP', !capabilities.tesseract && 'OCR'].filter(Boolean).join(', ')}. See README for setup.</p>}</div>}
    {kind === 'entity' && <div className="cc-observations">{snapshot.observations.filter(x => x.entity_id === id).map(ob => <div key={ob.id}><span>{ob.source} · {stamp(ob.captured_at)}</span><p>{ob.claim}</p>{ob.source_url && <a href={ob.source_url} target="_blank" rel="noreferrer">Original source ↗</a>}</div>)}</div>}
    {record.review_status && <div className="cc-review"><span>HUMAN REVIEW</span>{kind === 'entity' && record.type === 'profile' && <p className="cc-review-note">This reviews the profile record, not a link to any particular person.</p>}{kind === 'match' && <p className="cc-review-note">This decision applies only to the selected person–profile link. Check its original source before confirming.</p>}<div><button onClick={() => onReview(kind, id, 'confirmed')} className={record.review_status === 'confirmed' ? 'active' : ''}><Check size={14}/> Confirm</button><button onClick={() => onReview(kind, id, 'rejected')} className={record.review_status === 'rejected' ? 'active rejected' : ''}><X size={14}/> Reject</button><button onClick={() => onReview(kind, id, 'unreviewed')} className={record.review_status === 'unreviewed' ? 'active' : ''}>Unreviewed</button></div></div>}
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
  const [layers, setLayers] = useState({ exif: true, geoclip: true, document: true, manual: true });
  const [selectedKey, setSelectedKey] = useState(null);
  const [locationId, setLocationId] = useState(null);
  const [search, setSearch] = useState('');
  const [modal, setModal] = useState(null);
  const [modalTarget, setModalTarget] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState('');
  const uploadRef = useRef(null);
  const rightRef = useRef(null);
  const clock = useUtcClock();
  const notify = useCallback(text => { setToast(text); window.setTimeout(() => setToast(''), 5000); }, []);
  const openAction = (kind, target = null) => { setModalTarget(target); setModal(demo ? 'connect' : kind); };
  const openUpload = () => { if (demo) setModal('connect'); else uploadRef.current?.click(); };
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

  const caseData = snapshot?.case;
  const locations = snapshot?.locations || [];
  const visibleLocations = useMemo(() => locations.filter(loc => layers[bucket(loc.method)] !== false), [locations, layers]);
  const selectedLocation = locations.find(loc => loc.id === locationId) || null;
  const counts = { entities: snapshot?.entities.length || 0, photos: snapshot?.photos.length || 0, clues: snapshot?.visual_clues.length || 0, locations: locations.length };
  const people = (snapshot?.entities || []).filter(item => item.type === 'person');
  const personRecords = snapshot?.person_records || [];
  const profileMatches = snapshot?.profile_matches || [];
  const profileById = new Map((snapshot?.entities || []).filter(item => item.type === 'profile').map(item => [item.id, item]));
  const personProfiles = personId => (snapshot?.links || []).filter(link => link.source_id === personId && link.relation === 'possible_profile_name_match').map(link => profileById.get(link.target_id)).filter(Boolean);
  const peopleRuns = new Map((snapshot?.runs || []).filter(run => personSources.some(([name]) => name === run.provider)).map(run => [run.provider, run]));
  const pendingProfiles = [...new Set((snapshot?.links || []).filter(link => link.relation === 'possible_profile_name_match').map(link => link.target_id))].map(id => profileById.get(id)).filter(profile => profile?.review_status === 'unreviewed');
  const pendingMatches = profileMatches.filter(match => match.review_status === 'unreviewed').map(match => ({ ...match, person: personRecords.find(person => person.id === match.person_id), profile: profileById.get(match.profile_id) }));
  const graphRecords = (snapshot?.entities || []).filter(item => `${item.label} ${item.value} ${item.type}`.toLowerCase().includes(search.toLowerCase()));
  const selectLocation = loc => { setLocationId(loc?.id || null); setSelectedKey(loc ? `location:${loc.id}` : null); };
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
    try { await task(); await load(token, preferredId); notify(success); } catch (error) { notify(error.message); } finally { setBusy(false); }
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
    if (kind === 'case') {
      setBusy(true);
      try { const created = await api('/api/cases', token, { method: 'POST', body: jsonBody({ title: values.title, notes: values.notes }) }); await load(token, created.id); setSelectedKey(null); setLocationId(null); setMode('globe'); setModal(null); notify('Case created.'); }
      catch (error) { throw error; }
      finally { setBusy(false); }
      return;
    }
    if (['editCase', 'editPhoto', 'deleteCase', 'deletePhoto', 'editPersonRecord', 'deletePersonRecord', 'editProfileMatch', 'deleteProfileMatch'].includes(kind)) {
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
      personRecord: () => api(`/api/cases/${caseId}/people`, token, { method: 'POST', body: jsonBody({ display_name: values.display_name, distinguishing_details: values.distinguishing_details, notes: values.notes }) }),
      profileMatch: () => api(`/api/people/${modalTarget?.id}/profile-matches`, token, { method: 'POST', body: jsonBody({ profile_id: values.profile_id, evidence: values.evidence, source_url: values.source_url }) }),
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
      else if (kind === 'personRecord' && saved?.id) { setMode('people'); setSelectedKey(`person:${saved.id}`); }
      else if (kind === 'profileMatch' && saved?.id) { setMode('people'); setSelectedKey(`match:${saved.id}`); }
      else if (kind === 'lookup' && saved?.subject?.id) { setMode('graph'); setSelectedKey(`entity:${saved.subject.id}`); }
      else if (kind === 'link') setMode('graph');
      if (kind === 'personLookup') {
        const sources = Object.values(saved?.sources || {});
        const found = sources.reduce((total, source) => total + (source.saved || 0), 0);
        const failed = sources.filter(source => source.status === 'error').length;
        notify(`${found} public candidates saved${failed ? `; ${failed} sources failed. Check source status.` : '. Review each source before linking it to anyone.'}`);
      } else notify(kind === 'lookup' ? 'Public-source lookup finished. Review the source and profile in Network.' : kind === 'profileMatch' ? 'Profile linked as unreviewed. Check evidence before deciding.' : 'Case record saved.');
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
  const runPhoto = (action, photoId) => run(() => api(`/api/photos/${photoId}/${action}`, token, { method: 'POST' }), action === 'predict' ? 'Location candidates updated.' : action === 'inspect' ? 'Visual clues updated.' : action === 'clues/search' ? 'Place names checked.' : 'OCR analysis rerun.');
  const review = (kind, id, status) => {
    if (kind === 'match') {
      run(() => api(`/api/profile-matches/${id}`, token, { method: 'PATCH', body: jsonBody({ review_status: status }) }), 'Person–profile decision saved.');
      return;
    }
    const prefix = kind === 'clue' ? 'visual-clues' : kind === 'location' ? 'locations' : 'entities';
    run(() => api(`/api/${prefix}/${id}/review`, token, { method: 'PATCH', body: jsonBody({ status }) }), 'Review decision saved.');
  };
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
        <div className="cc-rail-section cc-case-evidence"><div className="cc-section-head"><span>CASE INDEX</span></div><button onClick={() => setMode('photos')}><FileImage size={16}/><span>Photo evidence</span><strong>{counts.photos.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('photos')}><FileSearch size={16}/><span>Visual clues</span><strong>{counts.clues.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('people')}><Users size={16}/><span>People</span><strong>{personRecords.length.toString().padStart(2,'0')}</strong></button><button onClick={() => setMode('graph')}><Network size={16}/><span>Entities</span><strong>{counts.entities.toString().padStart(2,'0')}</strong></button></div>
        <div className="cc-rail-section cc-source-list"><div className="cc-section-head"><span>RECENT SOURCE ACTIVITY</span><Activity size={15}/></div>{snapshot?.runs.length ? [...snapshot.runs].reverse().slice(0,3).map(run => <div key={run.id}><i className={run.status}/><span><strong>{run.provider}</strong><small>{stamp(run.started_at)} · {run.status}</small></span></div>) : <p>No analysis runs yet.</p>}</div>
        <div className="cc-left-actions"><button onClick={openUpload}><Upload size={15}/> Add photo</button><button onClick={() => openAction('lookup')}><Search size={15}/> Source lookup</button><button className="cc-person-button" onClick={() => openAction('personLookup')}><Users size={15}/> Search a name</button></div>
      </>}
      <div className="cc-left-footer"><button onClick={() => setModal('connect')}><LockKeyhole size={14}/>{demo ? 'READ-ONLY DEMO' : 'LOCAL WORKSPACE'}<ArrowRight size={14}/></button></div>
    </aside>
    <button className="cc-rail-handle left" onClick={() => setLeftOpen(value => !value)} aria-label={leftOpen ? 'Collapse left panel' : 'Expand left panel'} title={leftOpen ? 'Collapse layers panel' : 'Expand layers panel'}>{leftOpen ? <ArrowLeft size={14}/> : <ArrowRight size={14}/>}<span>LAYERS</span></button>

    <main className={`cc-main mode-${mode}`}>
      {!caseData ? <div className="cc-no-case"><Crosshair size={40}/><h1>No case selected</h1><p>Create a case to collect photos and public sources.</p><button onClick={() => openAction('case')}>Create case <ArrowRight size={16}/></button></div> : <>
        {(mode === 'globe' || mode === 'overview') && <div className="cc-map-stage"><DeferredView label="3D globe"><StageGlobe locations={visibleLocations} selected={selectedLocation} onSelect={selectLocation}/></DeferredView><div className="cc-map-heading"><span>CASE / {caseData.id.slice(0, 8).toUpperCase()}</span><h1>{caseData.title}</h1><p>Select a candidate to inspect its photo and evidence.</p></div><div className="cc-map-index"><span>GEO POINTS</span><strong>{visibleLocations.length.toString().padStart(2,'0')}</strong></div></div>}
        {mode === 'overview' && <div className="cc-overview-graph"><div className="cc-stage-section-head"><span>RELATIONSHIP GRAPH</span><button onClick={() => setMode('graph')}>Full view <ArrowRight size={13}/></button></div><DeferredView label="Relationship graph"><InvestigationGraph snapshot={snapshot} onSelect={setSelectedKey}/></DeferredView></div>}
        {mode === 'graph' && <div className="cc-network-view"><div className="cc-stage-section-head"><span>RELATIONSHIP GRAPH <em>/{counts.entities + counts.clues + counts.locations + personRecords.length} NODES</em></span><button onClick={() => openAction('link')}><Plus size={14}/> Add relationship</button></div><DeferredView label="Relationship graph"><InvestigationGraph snapshot={snapshot} onSelect={setSelectedKey}/></DeferredView><div className="cc-graph-legend"><span><i className="dashed"/> Belongs to case</span><span><i/> Recorded relationship · derived clue</span><span>DRAG / ZOOM TO EXPLORE</span></div></div>}
        {mode === 'people' && <PeopleView people={people} personRecords={personRecords} profileMatches={profileMatches} profilesById={profileById} personProfiles={personProfiles} observations={snapshot.observations} onLookup={target => openAction('personLookup', target)} onSelect={setSelectedKey} onManage={openAction}/>}
        {mode === 'photos' && <div className="cc-content-view"><div className="cc-content-head"><span>PHOTO INTELLIGENCE / {counts.photos} FILES</span><button onClick={openUpload}><ImagePlus size={15}/> Upload photo</button></div><h1>Photos and extracted clues</h1><p>Review GPS, OCR, visual clues, and location candidates for each photo.</p>{snapshot.photos.length ? <div className="cc-photo-grid">{snapshot.photos.map(photo => <button key={photo.id} className={selectedKey === `photo:${photo.id}` ? 'active' : ''} onClick={() => setSelectedKey(`photo:${photo.id}`)}><div className="cc-photo-thumb"><PhotoImage photo={photo} token={token} demo={demo}/></div><span>PHOTO / {photo.id.slice(0,8)}</span><strong>{photo.display_name || photo.original_name}</strong><small>{snapshot.visual_clues.filter(x => x.photo_id === photo.id).length} VISUAL CLUES · {snapshot.locations.filter(x => x.photo_id === photo.id).length} GEO POINTS</small></button>)}</div> : <div className="cc-content-empty"><FileImage size={28}/><strong>No photos yet</strong><button onClick={openUpload}>Add photo <ArrowRight size={15}/></button></div>}</div>}
        {mode === 'activity' && <div className="cc-content-view"><div className="cc-content-head"><span>CASE HISTORY / SOURCE LOG</span><button onClick={exportCase}><ArrowDownToLine size={15}/> Case bundle</button></div><h1>Activity and sources</h1><p>Observations and analysis runs appear in recorded order.</p><div className="cc-log-list">{[...snapshot.observations.map(item => ({ ...item, event: 'observation', time: item.captured_at })), ...snapshot.runs.map(item => ({ ...item, event: 'run', time: item.started_at }))].sort((a,b) => String(b.time).localeCompare(String(a.time))).map(item => <div key={item.id} className="cc-log-row"><span className={`cc-log-dot ${item.event}`}/><time>{stamp(item.time)}</time><div><strong>{item.event === 'run' ? item.provider : item.claim}</strong><small>{item.event === 'run' ? item.message : item.source}</small>{item.source_url && <a href={item.source_url} target="_blank" rel="noreferrer">Original source ↗</a>}</div><em>{item.event === 'run' ? item.status : 'OBSERVATION'}</em></div>)}{!snapshot.observations.length && !snapshot.runs.length && <div className="cc-content-empty"><Activity size={28}/><strong>No activity yet</strong></div>}</div></div>}
        {(mode === 'globe' || mode === 'overview') && <div className="cc-map-dock"><button className={mode === 'globe' ? 'active' : ''} onClick={() => setMode('globe')}><Globe2 size={16}/> 3D GLOBE</button><button className={mode === 'overview' ? 'active' : ''} onClick={() => setMode('overview')}><Layers3 size={16}/> OVERVIEW</button><button onClick={() => setMode('graph')}><GitBranch size={16}/> NETWORK</button><div><span>VISIBLE</span><b>{visibleLocations.length}</b><span> / TOTAL</span><b>{locations.length}</b></div></div>}
      </>}
    </main>

    <aside ref={rightRef} className={`cc-right ${rightOpen ? '' : 'collapsed'}`}><div className="cc-right-heading"><div><span className="cc-rail-kicker">INTELLIGENCE / CASE</span><h2>{selectedKey ? 'Selected record' : mode === 'people' ? 'Profile review queue' : 'Evidence queue'}</h2></div>{selectedKey && <button onClick={() => { setSelectedKey(null); setLocationId(null); }} aria-label="Clear selection"><X size={17}/></button>}</div>
      {selectedKey ? <RecordPanel key={selectedKey} selectedKey={selectedKey} snapshot={snapshot} token={token} demo={demo} capabilities={capabilities} onReview={review} onRunPhoto={runPhoto} onManage={openAction} onClose={() => { setSelectedKey(null); setLocationId(null); }} onMap={loc => { setMode('globe'); setLocationId(loc.id); }}/> : mode === 'people' ? <PeopleQueue matches={pendingMatches} profiles={pendingProfiles} onSelect={setSelectedKey}/> : <div className="cc-right-scroll"><div className="cc-section-head"><span>LOCATION CANDIDATES</span><b>{visibleLocations.length}</b></div>{visibleLocations.length ? visibleLocations.map((loc, index) => <button className="cc-candidate" key={loc.id} onClick={() => selectLocation(loc)}><span className="cc-candidate-no">{String(index + 1).padStart(2,'0')}</span><span><strong>{loc.label || `${loc.latitude.toFixed(4)}, ${loc.longitude.toFixed(4)}`}</strong><small>{methodText[loc.method] || loc.method}{loc.source_visual_clue_review_status === 'rejected' ? ' · Source clue rejected' : loc.source_visual_clue_review_status === 'missing' ? ' · Source clue missing' : ''}</small></span><Status value={loc.review_status}/><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No visible location candidates.</p>}<div className="cc-section-head with-margin"><span>VISUAL CLUES</span><b>{counts.clues}</b></div>{snapshot?.visual_clues.length ? snapshot.visual_clues.slice(0,5).map(clue => <button className="cc-clue" key={clue.id} onClick={() => setSelectedKey(`clue:${clue.id}`)}><span><FileSearch size={16}/></span><div><strong>{clue.label}</strong><small>{clueText[clue.kind] || clue.kind} · {stamp(clue.created_at)}</small></div><ArrowRight size={14}/></button>) : <p className="cc-rail-empty">No visual clues extracted.</p>}<div className="cc-right-note"><ShieldCheck size={16}/><p>A candidate coordinate or model score does not confirm the capture site. Compare it with the photo and original sources.</p></div></div>}
      <div className="cc-right-actions">{mode === 'people' ? <button onClick={() => openAction('personLookup')}><Users size={15}/> Search a name</button> : <button onClick={() => openAction('location')}><MapPin size={15}/> Add candidate</button>}<button onClick={exportCase}><ArrowDownToLine size={15}/> Export case</button></div>
    </aside>
    <button className="cc-rail-handle right" onClick={() => setRightOpen(value => !value)} aria-label={rightOpen ? 'Collapse right panel' : 'Expand right panel'} title={rightOpen ? 'Collapse evidence panel' : 'Expand evidence panel'}><span>INTEL</span>{rightOpen ? <ArrowRight size={14}/> : <ArrowLeft size={14}/>}</button>

    <div className="cc-statusbar"><span><i/> {demo ? 'ILLUSTRATIVE DATA — READ ONLY' : 'LOCAL CASE DATA'}</span><span>EXIF · OCR · VISUAL · GEOCLIP</span><span>PHOTO PIXELS STAY LOCAL · LOCATION SEARCH SENDS PHRASES ON REQUEST</span></div>
    <input ref={uploadRef} type="file" accept="image/jpeg,image/png,image/webp,image/tiff" hidden onChange={upload}/>
    {modal && <FormModal key={`${modal}:${modalTarget?.id || ''}`} kind={modal} target={modalTarget} onClose={() => { setModal(null); setModalTarget(null); }} onSubmit={submit} onDemo={backToDemo} snapshot={snapshot} busy={busy} demo={demo}/>}
    {busy && <div className="cc-busy"><LoaderCircle size={15} className="cc-spin"/> Processing</div>}
    {toast && <div className="cc-toast" role="status"><Info size={16}/><span>{toast}</span><button onClick={() => setToast('')} aria-label="Dismiss notification"><X size={15}/></button></div>}
  </div>;
}
