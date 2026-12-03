import { useEffect } from 'react';
import { Crosshair } from 'lucide-react';
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';

function Recenter({ location }) {
  const map = useMap();
  useEffect(() => { if (location) map.setView([location.latitude, location.longitude], 15, { animate: true }); }, [map, location]);
  return null;
}

export default function DetailMap({ location }) {
  if (!location) return <div className="detail-map-empty"><Crosshair size={23}/><span>Select a candidate to see the local map.</span></div>;
  const coordinates = [location.latitude, location.longitude];
  return <MapContainer center={coordinates} zoom={15} scrollWheelZoom className="detail-map" key={location.id}>
    <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" maxZoom={19}/>
    <CircleMarker center={coordinates} radius={9} pathOptions={{ color: '#160c0d', weight: 2, fillColor: '#e04650', fillOpacity: 1 }}><Popup><strong>{location.label || 'Location candidate'}</strong>{location.nearby_place && <><br/>Nearest listed city: {location.nearby_place.display_name}<br/>≈{location.nearby_place.distance_km} km to city center</>}</Popup></CircleMarker>
    <Recenter location={location}/>
  </MapContainer>;
}
