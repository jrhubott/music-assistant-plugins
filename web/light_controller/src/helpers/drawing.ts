/** Draws the room and its lights from one side, straight into an SVG. */

import { clamp } from "@/helpers/geometry";
import type { Line } from "@/helpers/geometry";
import { $t } from "@/plugins/i18n";
import type { Light, Position, ViewName } from "@/types";

const NAMESPACE = "http://www.w3.org/2000/svg";
const MARGIN = 30;
const MANY_LIGHTS = 90;
const CHARACTER_WIDTH = 6.9;

export type Point = [number, number];
export type Box = [number, number, number, number];
/** The color of a light, and how bright it is from 0 to 1. */
export type Glow = [color: string, brightness: number];

export interface Scene {
  lights: Light[];
  /** Whether the lights of an output are left out. */
  isHidden: (light: Light) => boolean;
  selected: ReadonlySet<string>;
  placeOf: (light: Light) => Position;
  isMoved: (light: Light) => boolean;
  /** What an effect shows, null for the colors of the outputs. */
  glowOf: ((light: Light) => Glow) | null;
  showDefaults: boolean;
  /** The ends of a line that the user can drag. */
  line: Line | null;
  box: Box | null;
  /** How far the room is turned in the 3D view, in radians. */
  turn: number;
}

/** Return where a place in the room is in the picture. */
export function project(
  view: ViewName,
  [x, y, z]: Position,
  width: number,
  height: number,
  turn: number,
): Point {
  const across = (part: number, size: number) =>
    MARGIN + ((part + 1) / 2) * (size - 2 * MARGIN);
  if (view === "plan") return [across(x, width), across(-y, height)];
  if (view === "side") return [across(x, width), across(-z, height)];
  const turnedX = x * Math.cos(turn) - y * Math.sin(turn);
  const depth = x * Math.sin(turn) + y * Math.cos(turn);
  const scale = 1 / (1 + (depth + 1) * 0.16);
  return [
    width / 2 + turnedX * width * 0.33 * scale,
    height * 0.52 - z * height * 0.25 * scale - depth * height * 0.13 * scale,
  ];
}

/** Return how far a movement in the picture goes in the room. */
export function unproject(
  view: ViewName,
  [dx, dy]: Point,
  width: number,
  height: number,
): Position {
  const across = (dx / (width - 2 * MARGIN)) * 2;
  const up = (-dy / (height - 2 * MARGIN)) * 2;
  return view === "side" ? [across, 0, up] : [across, up, 0];
}

function add<K extends keyof SVGElementTagNameMap>(
  parent: Element,
  tag: K,
  values: Record<string, string | number> = {},
): SVGElementTagNameMap[K] {
  const element = document.createElementNS(NAMESPACE, tag);
  update(element, values);
  parent.append(element);
  return element;
}

function update(element: Element, values: Record<string, string | number>) {
  for (const name in values) element.setAttribute(name, String(values[name]));
}

export class RoomDrawing {
  private readonly layers: Record<
    "room" | "defaults" | "poles" | "dots" | "names" | "tools",
    SVGGElement
  >;
  private dots: SVGCircleElement[] = [];
  private poles: SVGLineElement[] = [];
  private roomKey = "";

  constructor(
    private readonly svg: SVGSVGElement,
    private readonly view: ViewName,
  ) {
    const layer = () => add(svg, "g");
    this.layers = {
      room: layer(),
      defaults: layer(),
      poles: layer(),
      dots: layer(),
      names: layer(),
      tools: layer(),
    };
  }

  draw(scene: Scene): void {
    const { clientWidth: width, clientHeight: height } = this.svg;
    if (!width || !height) return;
    const at = (place: Position) =>
      project(this.view, place, width, height, scene.turn);
    this.drawRoom(width, height, scene.turn, at);
    const isCrowded = scene.lights.length > MANY_LIGHTS;
    this.countDots(scene.lights.length, this.view === "orbit" && !isCrowded);
    const points = scene.lights.map((light) => at(scene.placeOf(light)));
    this.drawDots(scene, points, isCrowded, at);
    this.drawNames(scene, points, width, height);
    this.drawDefaults(scene, points, at);
    this.drawTools(scene, at);
  }

  private countDots(count: number, withPoles: boolean): void {
    while (this.dots.length < count)
      this.dots.push(add(this.layers.dots, "circle"));
    while (this.dots.length > count) this.dots.pop()!.remove();
    const poles = withPoles ? count : 0;
    while (this.poles.length < poles)
      this.poles.push(add(this.layers.poles, "line", { class: "pole" }));
    while (this.poles.length > poles) this.poles.pop()!.remove();
  }

  private drawDots(
    scene: Scene,
    points: Point[],
    isCrowded: boolean,
    at: (place: Position) => Point,
  ): void {
    scene.lights.forEach((light, index) => {
      const [x, y] = points[index];
      const display = scene.isHidden(light) ? "none" : "inline";
      const isSelected = scene.selected.has(light.id);
      const isMoved = scene.isMoved(light);
      const isBig = !light.output.isDense;
      const [color, brightness] = scene.glowOf?.(light) ?? [
        light.output.color,
        1,
      ];
      const size = isBig ? 1 : isCrowded ? 0.3 : 0.6;
      update(this.dots[index], {
        cx: x.toFixed(1),
        cy: y.toFixed(1),
        r: (isBig ? 9 : isCrowded ? 3.2 : 4.6) + (isSelected ? 2 : 0),
        fill: color,
        "fill-opacity": (0.14 + 0.86 * brightness).toFixed(2),
        class: isSelected ? "chosen" : isMoved ? "moved" : "",
        "stroke-width": (isSelected ? 3 : isMoved ? 2.4 : 1.2) * size,
        display,
      });
      const pole = this.poles[index];
      if (!pole) return;
      const place = scene.placeOf(light);
      const [footX, footY] = at([place[0], place[1], -1]);
      update(pole, { x1: x, y1: y, x2: footX, y2: footY, display });
    });
  }

  /** Write the names where they cover neither a light nor each other. */
  private drawNames(
    scene: Scene,
    points: Point[],
    width: number,
    height: number,
  ): void {
    const { names } = this.layers;
    names.replaceChildren();
    const named = scene.lights
      .map((light, index) => ({ light, point: points[index] }))
      .filter(
        ({ light }) =>
          !scene.isHidden(light) &&
          (!light.output.isDense ||
            (scene.selected.size === 1 && scene.selected.has(light.id))),
      );
    if (named.length > MANY_LIGHTS) return;
    const taken: Box[] = named.map(({ point: [x, y] }) => [
      x - 8,
      y - 8,
      x + 8,
      y + 8,
    ]);
    // the selected ones first, because their names matter most
    named.sort(
      (a, b) =>
        Number(scene.selected.has(b.light.id)) -
        Number(scene.selected.has(a.light.id)),
    );
    for (const { light, point } of named) {
      const long = light.name.length * CHARACTER_WIDTH;
      const offsets: Point[] = [
        [14, 4],
        [-14 - long, 4],
        [-long / 2, 24],
        [-long / 2, -15],
        [14, 19],
        [-14 - long, 19],
      ];
      const box = offsets
        .map(([dx, dy]): Box => {
          const x = point[0] + dx;
          const y = point[1] + dy;
          return [x, y - 11, x + long, y + 3];
        })
        .find(
          ([left, top, right, bottom]) =>
            left > 2 &&
            right < width - 2 &&
            top > 0 &&
            bottom < height &&
            !taken.some(
              (other) =>
                other[0] < right &&
                other[2] > left &&
                other[1] < bottom &&
                other[3] > top,
            ),
        );
      if (!box) continue;
      taken.push(box);
      add(names, "text", { class: "name", x: box[0], y: box[3] - 3 }).append(
        light.name,
      );
    }
  }

  private drawDefaults(
    scene: Scene,
    points: Point[],
    at: (place: Position) => Point,
  ): void {
    const { defaults } = this.layers;
    defaults.replaceChildren();
    if (!scene.showDefaults) return;
    scene.lights.forEach((light, index) => {
      if (!light.output.positions_from) return;
      if (!scene.isMoved(light) || scene.isHidden(light)) return;
      const [x, y] = at(light.default);
      const [x1, y1] = points[index];
      add(defaults, "line", { class: "default", x1, y1, x2: x, y2: y });
      add(defaults, "circle", { class: "default", cx: x, cy: y, r: 6 });
    });
  }

  private drawTools(scene: Scene, at: (place: Position) => Point): void {
    const { tools } = this.layers;
    tools.replaceChildren();
    if (this.view !== "orbit")
      for (const end of scene.line ?? []) {
        const [x, y] = at(end);
        add(tools, "rect", {
          class: "handle",
          x: x - 9,
          y: y - 9,
          width: 18,
          height: 18,
          rx: 4,
        });
      }
    if (!scene.box) return;
    const [x1, y1, x2, y2] = scene.box;
    add(tools, "rect", {
      class: "box",
      x: Math.min(x1, x2),
      y: Math.min(y1, y2),
      width: Math.abs(x2 - x1),
      height: Math.abs(y2 - y1),
    });
  }

  private drawRoom(
    width: number,
    height: number,
    turn: number,
    at: (place: Position) => Point,
  ): void {
    const key = `${width} ${height} ${turn}`;
    if (key === this.roomKey) return;
    this.roomKey = key;
    this.svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    const { room } = this.layers;
    room.replaceChildren();
    const line = (from: Position, to: Position, isStrong = false) => {
      const [x1, y1] = at(from);
      const [x2, y2] = at(to);
      add(room, "line", { class: isStrong ? "wall" : "grid", x1, y1, x2, y2 });
    };
    const text = (name: string, x: number, y: number, angle = 0) =>
      add(room, "text", {
        transform: `translate(${x} ${y}) rotate(${angle})`,
        "text-anchor": "middle",
      }).append($t(`room.${name}`));

    if (this.view === "orbit") {
      for (const part of [-1, -0.5, 0, 0.5, 1]) {
        line([part, -1, -1], [part, 1, -1]);
        line([-1, part, -1], [1, part, -1]);
      }
      const corners: Point[] = [
        [-1, -1],
        [1, -1],
        [1, 1],
        [-1, 1],
      ];
      corners.forEach((corner, index) => {
        const next = corners[(index + 1) % corners.length];
        line([...corner, -1], [...corner, 1], true);
        line([...corner, -1], [...next, -1], true);
        line([...corner, 1], [...next, 1], true);
      });
      const [x, y] = at([0, 1.15, -1]);
      text("front", x, y + 4);
      return;
    }
    const isPlan = this.view === "plan";
    for (let step = -4; step <= 4; step++) {
      const part = step / 4;
      const isMiddle = step === 0;
      line([part, -1, -1], [part, 1, 1], isMiddle);
      const level: Position = isPlan ? [1, part, 0] : [1, 0, part];
      line([-1, level[1], level[2]], level, isMiddle);
    }
    const [top, bottom] = isPlan ? ["front", "back"] : ["ceiling", "floor"];
    text(top, width / 2, 19);
    text(bottom, width / 2, height - 10);
    text("left", 17, height / 2, -90);
    text("right", width - 13, height / 2, 90);
  }
}

/** Return the color of a light in a frame: its hue, and its brightness apart. */
export function glowOf(red: number, green: number, blue: number): Glow {
  const brightest = Math.max(red, green, blue);
  if (!brightest) return ["rgb(0 0 0)", 0];
  const part = (value: number) => Math.round((value / brightest) * 255);
  return [
    `rgb(${part(red)} ${part(green)} ${part(blue)})`,
    clamp(brightest / 255, 0, 1),
  ];
}
