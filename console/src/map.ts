// The 3D map. Positions arrive as metres east, north and up; three.js has y up, so
// north becomes -z. Heights are stretched, because 100 m is invisible across 10 km.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { Area, Detection, Frame, SensorSite, Setting, Track } from "./messages";

export const HEIGHT_SCALE = 3;
const TRAIL_POINTS = 60;
const LEAST_ACROSS = 0.46; // half the width of the view, as a share of its distance
const COLOURS = {
  land: 0xdfe8de,
  hill: 0xc3b48f,
  building: 0x8d9994,
  grid: 0xb7c6ba,
  ink: 0x1b2a33,
  blue: 0x1d5fa8,
  magenta: 0xb0005e,
  green: 0x1f7a3d,
  amber: 0xa86200,
  grey: 0x6b7a80,
};

type Status = "unauthorised" | "authorised" | "undetermined" | "none";

export function statusOf(track: Track): Status {
  return track.assessment?.authorisation ?? "none";
}

const STATUS_COLOUR: Record<Status, number> = {
  unauthorised: COLOURS.magenta,
  authorised: COLOURS.green,
  undetermined: COLOURS.amber,
  none: COLOURS.grey,
};

function place(east: number, north: number, up: number): THREE.Vector3 {
  return new THREE.Vector3(east, up * HEIGHT_SCALE, -north);
}

/** Position now, carried forward from when the track was last sampled. */
export function positionAt(track: Track, time: number): [number, number, number] {
  const [x, y, z, vx, vy, vz] = track.state;
  const ahead = Math.min(Math.max(time - track.time, 0), 1.5);
  return [x + vx * ahead, y + vy * ahead, z + vz * ahead];
}

function outline(area: Area): [number, number][] {
  if (area.shape === "polygon") return area.vertices ?? [];
  const [cx, cy] = area.centre ?? [0, 0];
  const r = area.radius_m ?? 0;
  return Array.from({ length: 96 }, (_, i) => {
    const angle = (i / 96) * 2 * Math.PI;
    return [cx + r * Math.sin(angle), cy + r * Math.cos(angle)];
  });
}

/** Each status has its own shape, so that colour is never the only difference. */
function symbol(status: Status): THREE.Texture {
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  const pen = canvas.getContext("2d")!;
  pen.fillStyle = `#${STATUS_COLOUR[status].toString(16).padStart(6, "0")}`;
  pen.strokeStyle = "#ffffff";
  pen.lineWidth = 5;
  pen.beginPath();
  if (status === "unauthorised") {
    pen.moveTo(32, 4);
    pen.lineTo(60, 56);
    pen.lineTo(4, 56);
    pen.closePath();
  } else if (status === "undetermined") {
    pen.moveTo(32, 5);
    pen.lineTo(59, 32);
    pen.lineTo(32, 59);
    pen.lineTo(5, 32);
    pen.closePath();
  } else {
    pen.arc(32, 32, status === "authorised" ? 24 : 15, 0, 2 * Math.PI);
  }
  pen.fill();
  pen.stroke();
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

interface Mark {
  group: THREE.Group;
  sprite: THREE.Sprite;
  stalk: THREE.Line;
  blob: THREE.Mesh;
  trail: THREE.Line;
  path: THREE.Vector3[];
  label: HTMLButtonElement;
}

export class ChartMap {
  onSelect: (track: number) => void = () => {};
  selected: number | null = null;

  private readonly canvas = document.createElement("canvas");
  private readonly renderer = this.startDrawing(); // none if the browser has no 3D graphics
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(40, 1, 10, 60000);
  private readonly controls: OrbitControls;
  private readonly symbols: Record<Status, THREE.SpriteMaterial>;
  private readonly sphere = new THREE.SphereGeometry(1, 24, 16);
  private fixed = new THREE.Group(); // drawn once per scenario
  private readonly moving = new THREE.Group(); // redrawn every frame
  private readonly marks = new Map<number, Mark>();
  private readonly placeLabels: { element: HTMLElement; at: THREE.Vector3 }[] = [];
  private sites = new Map<string, SensorSite>();
  private highlighted: string | null = null;
  private aside = 0;
  private symbolSize = 1;
  private labelRoom = 0; // a track's label goes to the left of its symbol if there is less than this
  private shown = 0; // time of the last frame

  constructor(
    private readonly holder: HTMLElement,
    private readonly labels: HTMLElement,
  ) {
    this.renderer?.setPixelRatio(Math.min(devicePixelRatio, 2));
    holder.prepend(this.canvas);
    if (!this.renderer) {
      const note = document.createElement("p");
      note.id = "no-map";
      note.textContent =
        "This browser cannot draw the 3D map, so only the names are shown. Everything else works.";
      holder.append(note);
    }
    this.scene.background = new THREE.Color(COLOURS.land);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0xb8c4b8, 2.6));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(-3000, 5000, -2000);
    this.scene.add(sun, this.fixed, this.moving);
    this.controls = new OrbitControls(this.camera, this.canvas);
    this.controls.maxPolarAngle = Math.PI / 2 - 0.03;
    this.controls.minDistance = 200;
    this.controls.maxDistance = 16000;
    const make = (status: Status) =>
      new THREE.SpriteMaterial({
        map: symbol(status),
        sizeAttenuation: false,
        depthTest: false,
      });
    this.symbols = {
      unauthorised: make("unauthorised"),
      authorised: make("authorised"),
      undetermined: make("undetermined"),
      none: make("none"),
    };
    this.look("tilted");
    new ResizeObserver(() => this.resize()).observe(holder);
    this.resize();
  }

  private startDrawing(): THREE.WebGLRenderer | null {
    // Asked for here, because the library reports an error to the browser if there is none.
    const context = this.canvas.getContext("webgl2", { antialias: true, stencil: false });
    return context && new THREE.WebGLRenderer({ canvas: this.canvas, context });
  }

  look(view: string): void {
    const from: Record<string, [number, number, number]> = {
      tilted: [0, 4600, 6600],
      above: [0, 9800, 1],
      low: [1500, 700, 3600],
    };
    this.camera.position.set(...(from[view] ?? from["tilted"]!));
    this.controls.target.set(0, 0, view === "low" ? 0 : -500);
    this.controls.update();
  }

  /** Show how far one sensor reaches, or none. */
  highlight(sensor: string | null): void {
    this.highlighted = sensor;
  }

  setUp(setting: Setting): void {
    for (const id of [...this.marks.keys()]) this.forget(id);
    this.scene.remove(this.fixed);
    this.fixed.traverse((thing) => {
      if (thing instanceof THREE.Mesh || thing instanceof THREE.Line) thing.geometry.dispose();
    });
    this.fixed = new THREE.Group();
    this.scene.add(this.fixed);
    for (const { element } of this.placeLabels) element.remove();
    this.placeLabels.length = 0;
    this.sites = new Map(setting.sensors.map((site) => [site.id, site]));

    this.drawGrid();
    for (const hill of setting.terrain.hills) this.drawHill(hill);
    for (const { centre, size, height_m } of setting.terrain.buildings) {
      const box = new THREE.Mesh(
        new THREE.BoxGeometry(size[0], height_m * HEIGHT_SCALE, size[1]),
        new THREE.MeshLambertMaterial({ color: COLOURS.building }),
      );
      box.position.copy(place(centre[0], centre[1], height_m / 2));
      this.fixed.add(box);
    }
    for (const zone of setting.site.zones) {
      const critical = zone.kind === "critical";
      this.drawArea(zone.area, critical ? COLOURS.magenta : COLOURS.blue, critical ? 5 : 2);
      if (critical) this.drawTicks(zone.area);
      const north = Math.max(...outline(zone.area).map(([, y]) => y));
      this.name(`${zone.id} zone`, place(0, north, 0), critical ? "critical" : "zone");
    }
    for (const flight of setting.approved_flights) {
      this.drawVolume(flight.area, flight.floor_m, flight.ceiling_m ?? 300);
      const points = outline(flight.area);
      const north = Math.max(...points.map(([, y]) => y));
      const east = points.reduce((sum, [x]) => sum + x, 0) / points.length;
      this.name(`approved: ${flight.id}`, place(east, north, flight.ceiling_m ?? 300), "approved");
    }
    for (const site of setting.sensors) {
      const mast = new THREE.Mesh(
        new THREE.CylinderGeometry(9, 9, Math.max(site.position[2], 4) * HEIGHT_SCALE, 12),
        new THREE.MeshLambertMaterial({ color: COLOURS.ink }),
      );
      mast.position.copy(place(site.position[0], site.position[1], site.position[2] / 2));
      this.fixed.add(mast);
    }
  }

  /** For a picture that is not to be moved: dragging and scrolling go to the page instead. */
  freeze(): void {
    this.controls.enabled = false;
    this.canvas.style.touchAction = "auto";
  }

  /** Moves the middle of the picture right by a share of its width, to make room on the left. */
  shift(share: number): void {
    this.aside = share;
    this.resize();
  }

  update(frame: Frame): void {
    this.clearMoving();
    // After a jump in a recording, a trail would join places that were never joined.
    if (frame.time < this.shown || frame.time > this.shown + 10) {
      for (const mark of this.marks.values()) mark.path.length = 0;
    }
    this.shown = frame.time;
    const seen = new Set(frame.tracks.map((track) => track.track_id));
    for (const id of [...this.marks.keys()]) if (!seen.has(id)) this.forget(id);
    for (const track of frame.tracks) this.drawTrack(track, frame.time);
    for (const detection of frame.detections) this.drawDetection(detection, frame.time);
    for (const sensor of frame.sensors) {
      const site = this.sites.get(sensor.sensor_id);
      if (site && sensor.pointing && sensor.health === "ok") {
        this.ray(site, sensor.pointing[0], sensor.pointing[1], 3000, COLOURS.ink, 0.45);
      }
    }
    if (this.highlighted) {
      const site = this.sites.get(this.highlighted);
      if (site) {
        const [x, y] = site.position;
        const area: Area = { shape: "circle", centre: [x, y], radius_m: site.coverage_m };
        this.moving.add(ribbon(outline(area), 14, COLOURS.ink, 0.55));
      }
    }
    for (const truth of frame.truth ?? []) {
      const [x, y, z] = truth.state;
      const drone = truth.object_class === "drone";
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(drone ? 60 : 25, drone ? 7 : 4, 8, 28),
        new THREE.MeshBasicMaterial({ color: 0x000000 }),
      );
      ring.position.copy(place(x, y, z));
      ring.quaternion.copy(this.camera.quaternion);
      this.moving.add(ring);
    }
  }

  render(): void {
    this.controls.update();
    this.renderer?.render(this.scene, this.camera);
    for (const { element, at } of this.placeLabels) this.pin(element, at, 0, -4);
    for (const mark of this.marks.values()) this.pin(mark.label, mark.sprite.position, 14, -10);
  }

  private drawTrack(track: Track, time: number): void {
    const status = statusOf(track);
    const colour = STATUS_COLOUR[status];
    const mark = this.marks.get(track.track_id) ?? this.begin(track.track_id);
    const [x, y, z] = positionAt(track, time);
    const at = place(x, y, z);
    mark.sprite.material = this.symbols[status];
    mark.sprite.scale.setScalar((status === "none" ? 0.022 : 0.03) * this.symbolSize);
    mark.sprite.position.copy(at);

    const { radii, axes } = track.uncertainty;
    const turn = new THREE.Matrix4().makeBasis(
      place(...axes[0]).setY(axes[0][2]),
      place(...axes[1]).setY(axes[1][2]),
      place(...axes[2]).setY(axes[2][2]),
    );
    const stretch = new THREE.Matrix4().makeScale(1, HEIGHT_SCALE, 1);
    const size = new THREE.Matrix4().makeScale(...(radii.map((r) => Math.max(r, 1)) as [number, number, number]));
    mark.blob.matrixAutoUpdate = false;
    mark.blob.matrix.makeTranslation(at.x, at.y, at.z).multiply(stretch).multiply(turn).multiply(size);
    (mark.blob.material as THREE.MeshBasicMaterial).color.setHex(colour);

    mark.stalk.geometry.setFromPoints([at, new THREE.Vector3(at.x, 0, at.z)]);
    (mark.stalk.material as THREE.LineBasicMaterial).color.setHex(colour);
    const last = mark.path.at(-1);
    if (!last || last.distanceTo(at) > 25) {
      mark.path.push(at);
      if (mark.path.length > TRAIL_POINTS) mark.path.shift();
      mark.trail.geometry.dispose();
      mark.trail.geometry = new THREE.BufferGeometry().setFromPoints(mark.path);
    }
    (mark.trail.material as THREE.LineBasicMaterial).color.setHex(colour);

    const chosen = this.selected === track.track_id;
    const chance = Math.round(100 * track.class_probabilities.drone);
    mark.label.className = `track ${status}${chosen ? " chosen" : ""}`;
    const speed = Math.hypot(track.state[3], track.state[4], track.state[5]);
    // Birds are many, so they get only a number until selected.
    mark.label.textContent =
      status === "none" && !chosen
        ? `${track.track_id}`
        : `${track.track_id}  drone ${chance}%\n${z.toFixed(0)} m  ${speed.toFixed(0)} m/s`;
  }

  private begin(id: number): Mark {
    const label = document.createElement("button");
    label.addEventListener("click", () => this.onSelect(id));
    this.labels.append(label);
    const line = (opacity: number) =>
      new THREE.Line(
        new THREE.BufferGeometry(),
        new THREE.LineBasicMaterial({ transparent: true, opacity }),
      );
    const mark: Mark = {
      group: new THREE.Group(),
      sprite: new THREE.Sprite(this.symbols.none),
      stalk: line(0.55),
      trail: line(0.8),
      blob: new THREE.Mesh(
        this.sphere,
        new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.16, depthWrite: false }),
      ),
      path: [],
      label,
    };
    mark.trail.frustumCulled = mark.stalk.frustumCulled = mark.blob.frustumCulled = false;
    mark.group.add(mark.blob, mark.stalk, mark.trail, mark.sprite);
    this.scene.add(mark.group);
    this.marks.set(id, mark);
    return mark;
  }

  private forget(id: number): void {
    const mark = this.marks.get(id);
    if (!mark) return;
    mark.label.remove();
    this.scene.remove(mark.group);
    for (const thing of [mark.stalk, mark.trail]) {
      thing.geometry.dispose();
      (thing.material as THREE.Material).dispose();
    }
    (mark.blob.material as THREE.Material).dispose();
    this.marks.delete(id);
  }

  private clearMoving(): void {
    for (const thing of [...this.moving.children]) {
      this.moving.remove(thing);
      if (thing instanceof THREE.Mesh || thing instanceof THREE.Line) {
        thing.geometry.dispose();
        (thing.material as THREE.Material).dispose();
      }
    }
  }

  private drawDetection(detection: Detection, time: number): void {
    const site = this.sites.get(detection.sensor_id);
    if (!site) return;
    const opacity = Math.max(0, 1 - (time - detection.arrived_at));
    const values = detection.measurement;
    if (detection.sensor_kind === "radar") {
      const [range, azimuth, elevation] = values as [number, number, number];
      const flat = range * Math.cos(elevation);
      const dot = new THREE.Mesh(
        new THREE.CircleGeometry(22, 12),
        new THREE.MeshBasicMaterial({ color: COLOURS.blue, transparent: true, opacity }),
      );
      dot.position.copy(
        place(
          site.position[0] + flat * Math.sin(azimuth),
          site.position[1] + flat * Math.cos(azimuth),
          site.position[2] + range * Math.sin(elevation),
        ),
      );
      dot.quaternion.copy(this.camera.quaternion);
      this.moving.add(dot);
    } else if (detection.sensor_kind === "rf" || detection.sensor_kind === "acoustic") {
      const length = detection.sensor_kind === "rf" ? site.coverage_m : 800;
      this.ray(site, values[0] ?? 0, values[1] ?? 0, length, COLOURS.blue, 0.35 * opacity);
    }
  }

  private ray(
    site: SensorSite,
    azimuth: number,
    elevation: number,
    length: number,
    colour: number,
    opacity: number,
  ): void {
    const [x, y, z] = site.position;
    const flat = length * Math.cos(elevation);
    const end = place(
      x + flat * Math.sin(azimuth),
      y + flat * Math.cos(azimuth),
      z + length * Math.sin(elevation),
    );
    this.moving.add(
      new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([place(x, y, z), end]),
        new THREE.LineBasicMaterial({ color: colour, transparent: true, opacity }),
      ),
    );
  }

  private drawGrid(): void {
    const reach = 6000;
    const points: THREE.Vector3[] = [];
    for (let at = -reach; at <= reach; at += 1000) {
      points.push(place(at, -reach, -1), place(at, reach, -1));
      points.push(place(-reach, at, -1), place(reach, at, -1));
    }
    const grid = new THREE.LineSegments(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineBasicMaterial({ color: COLOURS.grid }),
    );
    this.fixed.add(grid);
    for (const km of [2, 4]) this.name(`${km} km`, place(km * 1000, 0, 0), "scale");
    this.name("N", place(0, 5200, 0), "scale");
  }

  private drawHill(hill: Setting["terrain"]["hills"][number]): void {
    const size = hill.radius_m * 6;
    const shape = new THREE.PlaneGeometry(size, size, 48, 48);
    const points = shape.getAttribute("position");
    for (let i = 0; i < points.count; i++) {
      const squared = points.getX(i) ** 2 + points.getY(i) ** 2;
      const height = hill.height_m * Math.exp(-squared / (2 * hill.radius_m ** 2));
      points.setZ(i, height * HEIGHT_SCALE - 3);
    }
    shape.computeVertexNormals();
    const mesh = new THREE.Mesh(shape, new THREE.MeshLambertMaterial({ color: COLOURS.hill }));
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.copy(place(hill.centre[0], hill.centre[1], 0));
    this.fixed.add(mesh);
    this.name(`hill ${hill.height_m} m`, place(hill.centre[0], hill.centre[1], hill.height_m), "scale");
  }

  private drawArea(area: Area, colour: number, width: number): void {
    this.fixed.add(ribbon(outline(area), width * 4, colour, 1));
    // From far away the ribbon is thinner than a pixel, so a plain line keeps it whole.
    this.fixed.add(
      new THREE.LineLoop(
        new THREE.BufferGeometry().setFromPoints(outline(area).map(([x, y]) => place(x, y, 1))),
        new THREE.LineBasicMaterial({ color: colour }),
      ),
    );
  }

  /** Short strokes pointing inwards: how aeronautical charts mark a prohibited area. */
  private drawTicks(area: Area): void {
    const points = outline(area);
    const [cx, cy] = area.centre ?? [0, 0];
    const ends: THREE.Vector3[] = [];
    for (const [x, y] of points) {
      const inwards = 1 - 55 / Math.max(Math.hypot(x - cx, y - cy), 56);
      ends.push(place(x, y, 1), place(cx + (x - cx) * inwards, cy + (y - cy) * inwards, 1));
    }
    this.fixed.add(
      new THREE.LineSegments(
        new THREE.BufferGeometry().setFromPoints(ends),
        new THREE.LineBasicMaterial({ color: COLOURS.magenta }),
      ),
    );
  }

  private drawVolume(area: Area, floor: number, ceiling: number): void {
    const points = outline(area);
    const wall: THREE.Vector3[] = [];
    points.forEach(([x, y], i) => {
      const [nx, ny] = points[(i + 1) % points.length]!;
      const [a, b] = [place(x, y, floor), place(nx, ny, floor)];
      const [c, d] = [place(x, y, ceiling), place(nx, ny, ceiling)];
      wall.push(a, b, d, a, d, c);
    });
    this.fixed.add(
      new THREE.Mesh(
        new THREE.BufferGeometry().setFromPoints(wall),
        new THREE.MeshBasicMaterial({
          color: COLOURS.green,
          transparent: true,
          opacity: 0.14,
          side: THREE.DoubleSide,
          depthWrite: false,
        }),
      ),
    );
    for (const height of [floor, ceiling]) {
      this.fixed.add(
        new THREE.LineLoop(
          new THREE.BufferGeometry().setFromPoints(points.map(([x, y]) => place(x, y, height + 1))),
          new THREE.LineBasicMaterial({ color: COLOURS.green }),
        ),
      );
    }
  }

  private name(text: string, at: THREE.Vector3, kind: string): void {
    const element = document.createElement("span");
    element.className = `place ${kind}`;
    element.textContent = text;
    this.labels.append(element);
    this.placeLabels.push({ element, at });
  }

  private pin(element: HTMLElement, at: THREE.Vector3, right: number, down: number): void {
    const point = at.clone().project(this.camera);
    const visible = point.z < 1 && Math.abs(point.x) < 1.05 && Math.abs(point.y) < 1.05;
    element.hidden = !visible;
    if (!visible) return;
    const width = this.holder.clientWidth;
    const x = ((point.x + 1) / 2) * width;
    const y = ((1 - point.y) / 2) * this.holder.clientHeight + down;
    // A track's label changes sides at the edge. The name of a place only moves inwards.
    const across =
      right && x + right > width - this.labelRoom
        ? `calc(${(x - right).toFixed(1)}px - 100%)`
        : `min(${(x + right).toFixed(1)}px, ${width - 4}px - 100%)`;
    element.style.transform = `translate(${across}, ${y.toFixed(1)}px)`;
  }

  private resize(): void {
    const { clientWidth: width, clientHeight: height } = this.holder;
    if (!width || !height) return;
    this.renderer?.setSize(width, height);
    // A narrow map looks wider, so that the outer zone still fits across it.
    const half = Math.max(Math.tan(THREE.MathUtils.degToRad(20)), (LEAST_ACROSS * height) / width);
    this.camera.fov = Math.min(2 * THREE.MathUtils.radToDeg(Math.atan(half)), 75);
    this.symbolSize = (Math.max(1, 560 / height) * half) / Math.tan(THREE.MathUtils.degToRad(20));
    this.labelRoom = 8.5 * parseFloat(getComputedStyle(document.documentElement).fontSize);
    this.camera.setViewOffset(width, height, -this.aside * width, 0, width, height);
  }
}

/** A closed line with a real width, lying on the ground. */
function ribbon(points: [number, number][], width: number, colour: number, opacity: number): THREE.Mesh {
  const corners: THREE.Vector3[] = [];
  points.forEach(([x, y], i) => {
    const [nx, ny] = points[(i + 1) % points.length]!;
    const length = Math.hypot(nx - x, ny - y) || 1;
    const [sx, sy] = [(-(ny - y) / length) * (width / 2), ((nx - x) / length) * (width / 2)];
    const [a, b] = [place(x + sx, y + sy, 0.7), place(x - sx, y - sy, 0.7)];
    const [c, d] = [place(nx + sx, ny + sy, 0.7), place(nx - sx, ny - sy, 0.7)];
    corners.push(a, b, d, a, d, c);
  });
  return new THREE.Mesh(
    new THREE.BufferGeometry().setFromPoints(corners),
    new THREE.MeshBasicMaterial({
      color: colour,
      side: THREE.DoubleSide,
      transparent: opacity < 1,
      opacity,
    }),
  );
}
