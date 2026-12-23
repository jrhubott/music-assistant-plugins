/** The places of the lights as a text that the user can keep, and back. */

import type { Changes, Light, Position } from "@/types";

const FORMAT = "light-positions";
const VERSION = 1;

interface StoredLight {
  /** The key of the light without its output, which is another one in another zone. */
  key: string;
  name: string;
  position: Position;
  moved: boolean;
}

interface StoredOutput {
  id: string;
  kind: string;
  name: string;
  lights: StoredLight[];
}

export interface Import {
  changes: Changes;
  /** How many lights of the text are in this zone. */
  found: number;
  /** How many are not. */
  missing: number;
}

/** Return the places of the lights as text. */
export function writeBackup(zone: string, lights: Light[]): string {
  const outputs = new Map<string, StoredOutput>();
  for (const light of lights) {
    if (!light.key) continue;
    const { id, kind, name } = light.output;
    if (!outputs.has(id)) outputs.set(id, { id, kind, name, lights: [] });
    outputs.get(id)!.lights.push({
      key: tailOf(light),
      name: light.name,
      position: light.moved ?? light.default,
      moved: light.moved !== null,
    });
  }
  const data = {
    format: FORMAT,
    version: VERSION,
    zone,
    outputs: [...outputs.values()],
  };
  return JSON.stringify(data, null, 2);
}

/**
 * Find the lights of a text among those of the zone.
 *
 * Lights are found by their key, or else by a name that only one of them has. Those the user had not
 * moved go back to the place of their output.
 *
 * @returns Null when the text is something else.
 */
export function readBackup(text: string, lights: Light[]): Import | null {
  const outputs = parse(text);
  if (!outputs) return null;
  const result: Import = { changes: new Map(), found: 0, missing: 0 };
  for (const output of outputs) {
    const own = lightsOf(output, lights);
    const free = new Set(own);
    const targets = new Map<StoredLight, Light>();
    const take = (stored: StoredLight, matches: Light[]) => {
      if (targets.has(stored) || matches.length !== 1) return;
      if (free.delete(matches[0])) targets.set(stored, matches[0]);
    };
    for (const stored of output.lights)
      take(
        stored,
        own.filter((light) => tailOf(light) === stored.key),
      );
    for (const stored of output.lights)
      if (output.lights.filter(({ name }) => name === stored.name).length === 1)
        take(
          stored,
          own.filter((light) => light.name === stored.name),
        );
    for (const [stored, light] of targets) {
      const place = stored.moved ? stored.position : null;
      if (String(place) !== String(light.moved))
        result.changes.set(light.key, place);
    }
    result.found += targets.size;
    result.missing += output.lights.length - targets.size;
  }
  return result;
}

const tailOf = (light: Light) => light.key.slice(light.output.id.length + 1);

/** Return the lights of the same output, or of the only one that looks like it. */
function lightsOf(stored: StoredOutput, lights: Light[]): Light[] {
  const keyed = lights.filter((light) => light.key);
  const same = keyed.filter((light) => light.output.id === stored.id);
  if (same.length) return same;
  const alike = keyed.filter(
    ({ output }) => output.kind === stored.kind && output.name === stored.name,
  );
  return new Set(alike.map((light) => light.output.id)).size === 1 ? alike : [];
}

function parse(text: string): StoredOutput[] | null {
  try {
    const data = JSON.parse(text);
    if (data.format !== FORMAT || data.version !== VERSION) return null;
    const outputs = data.outputs as StoredOutput[];
    return outputs.every((output) => output.lights.every(isLight))
      ? outputs
      : null;
  } catch {
    return null;
  }
}

const isLight = (light: StoredLight): boolean =>
  typeof light.key === "string" &&
  typeof light.name === "string" &&
  typeof light.moved === "boolean" &&
  Array.isArray(light.position) &&
  light.position.length === 3 &&
  light.position.every((part) => Number.isFinite(part) && Math.abs(part) <= 1);
