/**
 * Minimal React bindings for Leaflet (BSD-2-Clause), written for Paventra.
 *
 * They replace the `react-leaflet` package, whose Hippocratic-2.1 licence cannot be combined with the AGPL-3.0
 * release of this project. Only the pieces Paventra actually uses are provided, with the same names and props:
 * MapContainer, TileLayer, ZoomControl, Marker, Popup, Circle, useMap and useMapEvents.
 */
import { createContext, useContext, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import L from 'leaflet';

/** Leaflet copies every key it is given, so an explicit `undefined` would overwrite a default (e.g. maxZoom 18). */
function defined<T extends object>(options: T): T {
  return Object.fromEntries(Object.entries(options).filter(([, value]) => value !== undefined)) as T;
}

const MapContext = createContext<L.Map | null>(null);
const MarkerContext = createContext<L.Marker | null>(null);

export function useMap(): L.Map {
  const map = useContext(MapContext);
  if (!map) throw new Error('useMap must be used inside <MapContainer>');
  return map;
}

/** Registers Leaflet event handlers on the surrounding map for as long as the component is mounted. */
export function useMapEvents(handlers: L.LeafletEventHandlerFnMap): L.Map {
  const map = useMap();
  useEffect(() => {
    map.on(handlers);
    return () => {
      map.off(handlers);
    };
  }, [map, handlers]);
  return map;
}

interface MapContainerProps {
  center: [number, number];
  zoom: number;
  style?: CSSProperties;
  zoomControl?: boolean;
  attributionControl?: boolean;
  children?: ReactNode;
}

/** Creates the Leaflet map once; like react-leaflet, later changes to center/zoom props are not applied. */
export function MapContainer({ center, zoom, style, zoomControl = true, attributionControl = true, children }: MapContainerProps) {
  const element = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<L.Map | null>(null);

  useEffect(() => {
    const created = L.map(element.current as HTMLDivElement, defined({ center, zoom, zoomControl, attributionControl }));
    setMap(created);
    return () => {
      created.remove();
      setMap(null);
    };
    // The map is created once for the lifetime of the component (same contract as react-leaflet).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div ref={element} style={style}>
      {map && <MapContext.Provider value={map}>{children}</MapContext.Provider>}
    </div>
  );
}

export function TileLayer({ url, attribution, maxZoom }: { url: string; attribution?: string; maxZoom?: number }) {
  const map = useMap();
  useEffect(() => {
    const layer = L.tileLayer(url, defined({ attribution, maxZoom })).addTo(map);
    return () => {
      layer.remove();
    };
  }, [map, url, attribution, maxZoom]);
  return null;
}

export function ZoomControl({ position }: { position?: L.ControlPosition }) {
  const map = useMap();
  useEffect(() => {
    const control = L.control.zoom(defined({ position })).addTo(map);
    return () => {
      control.remove();
    };
  }, [map, position]);
  return null;
}

interface CircleProps {
  center: [number, number];
  radius: number;
  pathOptions?: L.PathOptions;
}

export function Circle({ center, radius, pathOptions }: CircleProps) {
  const map = useMap();
  const style = JSON.stringify(pathOptions ?? {});
  useEffect(() => {
    const circle = L.circle(center, { ...(JSON.parse(style) as L.PathOptions), radius }).addTo(map);
    return () => {
      circle.remove();
    };
    // `center` is a fresh array on every render, so depend on its values instead.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, center[0], center[1], radius, style]);
  return null;
}

interface MarkerProps {
  position: [number, number];
  icon?: L.Icon | L.DivIcon;
  title?: string;
  alt?: string;
  children?: ReactNode;
}

export function Marker({ position, icon, title, alt, children }: MarkerProps) {
  const map = useMap();
  const [marker, setMarker] = useState<L.Marker | null>(null);

  useEffect(() => {
    const created = L.marker(position, defined({ icon, title, alt })).addTo(map);
    setMarker(created);
    return () => {
      created.remove();
      setMarker(null);
    };
    // Created once per map; position and icon are kept in sync by the effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map]);

  useEffect(() => {
    if (!marker) return;
    marker.setLatLng(position);
    if (icon && marker.options.icon !== icon) marker.setIcon(icon);
  }, [marker, position, icon]);

  return marker ? <MarkerContext.Provider value={marker}>{children}</MarkerContext.Provider> : null;
}

/** A popup bound to the surrounding <Marker>. Its React children are rendered into the popup through a portal. */
export function Popup({ children }: { children?: ReactNode }) {
  const marker = useContext(MarkerContext);
  const [content] = useState(() => document.createElement('div'));

  useEffect(() => {
    if (!marker) return;
    marker.bindPopup(content);
    return () => {
      marker.unbindPopup();
    };
  }, [marker, content]);

  return createPortal(children, content);
}
