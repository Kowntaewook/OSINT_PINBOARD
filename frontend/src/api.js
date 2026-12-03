export async function api(path, token, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set('Authorization', `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error('Could not reach the local server. Start it with pinboard serve.');
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(typeof payload.detail === 'string' ? payload.detail : `Request failed (${response.status})`);
  }
  if (options.raw) return response;
  return response.json();
}

export function jsonBody(value) { return JSON.stringify(value); }

export const statusText = { unreviewed: 'Unreviewed', confirmed: 'Confirmed', rejected: 'Rejected' };
export const methodText = { exif: 'EXIF GPS', geoclip: 'GeoCLIP', plonk: 'PLONK', ocr_wikipedia: 'OCR · Wikipedia', visual_wikipedia: 'Visual clue · Wikipedia', ocr_osm: 'OCR · OpenStreetMap', visual_osm: 'Visual clue · OpenStreetMap', street_reference: 'Panoramax · MegaLoc', manual: 'Manual candidate' };
export const entityText = { photo: 'Photo', video: 'Video', person: 'Name search', domain: 'Domain', ip: 'IP address', email: 'Email', username: 'Username', profile: 'Profile URL', place: 'Place or business', text: 'Text', other: 'Other' };
export const clueText = { scene: 'Scene', text: 'Text', sign_text: 'Sign text', road_sign: 'Road sign', storefront_sign: 'Storefront sign', building: 'Building', landmark: 'Landmark', sign: 'Sign' };
