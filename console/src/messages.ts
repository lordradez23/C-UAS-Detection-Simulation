// Messages from the server. They mirror src/cuas/console/picture.py.

export type Vector = [number, number, number];

export interface Area {
  shape: "circle" | "polygon";
  centre?: [number, number];
  radius_m?: number;
  vertices?: [number, number][];
}

export interface Zone {
  id: string;
  kind: "surveillance" | "warning" | "critical";
  area: Area;
  floor_m: number;
  ceiling_m: number | null;
}

export interface ApprovedFlight {
  id: string;
  area: Area;
  floor_m: number;
  ceiling_m: number | null;
}

export interface SensorSite {
  id: string;
  kind: "radar" | "rf" | "acoustic" | "eo_ir" | "remote_id";
  position: Vector;
  coverage_m: number;
}

export interface Weather {
  rain_mm_h: number;
  visibility_m: number;
  wind_mps: [number, number];
  ambient_noise_db: number;
  daylight: number;
}

export interface Setting {
  type: "setting";
  name: string;
  description: string;
  duration_s: number;
  live: boolean;
  session: string;
  site: { name: string; zones: Zone[] };
  terrain: {
    hills: { centre: [number, number]; height_m: number; radius_m: number }[];
    buildings: { centre: [number, number]; size: [number, number]; height_m: number }[];
  };
  approved_flights: ApprovedFlight[];
  sensors: SensorSite[];
  weather: Weather;
}

export interface Assessment {
  drone_probability: number;
  authorisation: "authorised" | "unauthorised" | "undetermined" | null;
  reason: string;
  claimed_id: string | null;
  zone_id: string | null;
  time_to_boundary_s: number | null;
  score: number;
  contributions: Record<string, number>;
}

export interface Track {
  track_id: number;
  time: number;
  state: [number, number, number, number, number, number];
  emission: number | null;
  class_probabilities: Record<"drone" | "bird" | "aircraft" | "unknown", number>;
  sensor_ids: string[];
  uncertainty: { radii: Vector; axes: [Vector, Vector, Vector] };
  assessment: Assessment | null;
}

export interface Alert {
  alert_id: number;
  track_id: number;
  level: "low" | "medium" | "high";
  score: number;
  reasons: string[];
  state: "open" | "acknowledged" | "closed";
  raised_at: number;
  updated_at: number;
}

export interface SensorState {
  sensor_id: string;
  health: "ok" | "degraded" | "failed";
  pointing: [number, number] | null;
}

export interface Detection {
  sensor_id: string;
  sensor_kind: SensorSite["kind"];
  measurement: number[];
  arrived_at: number;
}

export interface Truth {
  target_id: string;
  object_class: string;
  state: [number, number, number, number, number, number];
  emitting: boolean;
  authorised: boolean;
}

export interface Action {
  time: number;
  action: "fault" | "repair" | "weather" | "rf_silence";
  detail: Record<string, unknown>;
}

export interface Frame {
  type: "frame";
  time: number;
  tracks: Track[];
  alerts: Alert[];
  sensors: SensorState[];
  detections: Detection[];
  detection_range_m: number | null;
  weather: Weather;
  rf_silence: "emission" | "absence" | "ignored" | null;
  actions: Action[];
  truth: Truth[] | null;
  playing: boolean;
  finished: boolean;
  speed: number;
  late_s: number;
  error: string | null;
}

export type Message = Setting | Frame | { type: "problem"; message: string };
