import { useEffect, useRef, useState } from 'react';
import Globe from 'react-globe.gl';
import { Crosshair, Globe2, RotateCcw } from 'lucide-react';

function marker(loc, onSelect, selected) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = `stage-marker ${loc.review_status || 'unreviewed'}${selected ? ' selected' : ''}`;
  button.setAttribute('aria-label', `Select ${loc.label || 'location candidate'}${loc.nearby_place ? ` near ${loc.nearby_place.name}` : ''}`);
  button.setAttribute('aria-pressed', String(selected));
  button.title = `${loc.nearby_place?.display_name || loc.label || 'Location candidate'} · ${loc.latitude.toFixed(4)}, ${loc.longitude.toFixed(4)}`;
  button.innerHTML = '<span class="marker-pulse"></span><span class="marker-core"></span><span class="marker-caption"></span>';
  button.querySelector('.marker-caption').textContent = loc.nearby_place?.name || loc.label || `${loc.latitude.toFixed(3)}, ${loc.longitude.toFixed(3)}`;
  button.addEventListener('click', event => { event.stopPropagation(); onSelect(loc); });
  return button;
}

export default function StageGlobe({ locations = [], selected, onSelect }) {
  const wrap = useRef(null);
  const globe = useRef(null);
  const [size, setSize] = useState({ width: 900, height: 760 });
  const [ready, setReady] = useState(false);
  const [rotating, setRotating] = useState(false);
  useEffect(() => {
    if (!wrap.current) return;
    const observer = new ResizeObserver(([entry]) => setSize({ width: Math.max(320, entry.contentRect.width), height: Math.max(420, entry.contentRect.height) }));
    observer.observe(wrap.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!ready || !globe.current) return;
    globe.current.pointOfView(selected ? { lat: selected.latitude, lng: selected.longitude, altitude: 0.64 } : { lat: 21, lng: 116, altitude: 1.38 }, 900);
    const controls = globe.current.controls();
    controls.autoRotate = rotating && !selected;
    controls.autoRotateSpeed = 0.28;
    controls.enableDamping = true;
    controls.minDistance = globe.current.getGlobeRadius() * 1.3;
  }, [ready, rotating, selected, size.width, size.height]);
  return <div className="stage-globe" ref={wrap}>
    <div className="stage-graticule" aria-hidden="true" />
    <Globe ref={globe} width={size.width} height={size.height} globeImageUrl="/earth-surface.webp" backgroundColor="rgba(0,0,0,0)" showGraticules={false} atmosphereColor="#a6434a" atmosphereAltitude={0.12} animateIn={false}
      htmlElementsData={locations} htmlLat="latitude" htmlLng="longitude" htmlAltitude={0.012} htmlElement={loc => marker(loc, onSelect, selected?.id === loc.id)}
      ringsData={selected ? [selected] : []} ringLat="latitude" ringLng="longitude" ringColor={() => ['#ef535c', '#ef535c00']} ringMaxRadius={4} ringPropagationSpeed={1.25} ringRepeatPeriod={1600} onGlobeReady={() => { setReady(true); window.requestAnimationFrame(() => globe.current?.pointOfView({ lat: 21, lng: 116, altitude: 1.38 }, 0)); }} />
    <div className="stage-corners" aria-hidden="true"><i/><i/><i/><i/></div>
    <div className="stage-label"><span className="signal-dot"/> GEO INTELLIGENCE / {locations.length} CANDIDATES</div>
    <div className="stage-target"><Crosshair size={25} strokeWidth={1}/></div>
    <div className="stage-controls"><button onClick={() => onSelect(null)} title="Full globe"><Globe2 size={15}/> GLOBAL</button><button aria-pressed={rotating} onClick={() => setRotating(value => !value)} title="Toggle rotation"><RotateCcw size={15}/> AUTO {rotating ? 'ON' : 'OFF'}</button></div>
    <div className="stage-coordinate">{selected ? `${selected.latitude.toFixed(4)}° / ${selected.longitude.toFixed(4)}°` : 'DRAG TO ROTATE · SCROLL TO ZOOM'}</div>
    {!locations.length && <div className="stage-empty"><Crosshair size={24}/><strong>Awaiting location candidates</strong><span>Photo GPS and analysis results will appear here.</span></div>}
  </div>;
}
