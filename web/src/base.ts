/**
 * Where the app lives: "/" when it runs on its own host, "/groups/" beside StudioHub.
 * The server writes it into the page (window.GR_BASE). Screens work with app paths like
 * "/products/prd_1"; these helpers turn them into real addresses and back.
 */

declare global {
  interface Window {
    GR_BASE?: string;
  }
}

const raw = typeof window !== 'undefined' && window.GR_BASE && !window.GR_BASE.includes('%') ? window.GR_BASE : '/';
export const BASE = raw.endsWith('/') ? raw : `${raw}/`;

/** "/products" → "/groups/products". */
export function toUrl(appPath: string): string {
  return BASE + appPath.replace(/^\//, '');
}

/** "/groups/products" → "/products". */
export function fromUrl(pathname: string): string {
  if (pathname.startsWith(BASE)) return '/' + pathname.slice(BASE.length);
  if (pathname === BASE.replace(/\/$/, '')) return '/';
  return pathname;
}

/** The API's address, e.g. "/groups/api/v1". */
export const API_ROOT = `${BASE}api/v1`;
