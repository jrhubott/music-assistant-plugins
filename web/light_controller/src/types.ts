/** Left to right, back to front and floor to ceiling, each from -1 to 1. */
export type Position = [number, number, number];

export interface LightData {
  /** Its place in the colors of a preview. */
  index: number;
  /** Empty when the server cannot tell it apart for good yet. */
  key: string;
  name: string;
  /** Where its output puts it. */
  default: Position;
  /** Where the user put it, if anywhere. */
  moved: Position | null;
}

export interface OutputData {
  id: string;
  kind: string;
  name: string;
  /** The app that knows where the lights really are; empty without one. */
  positions_from: string;
  is_silent: boolean;
  lights: LightData[];
}

export interface LayoutData {
  zone: string;
  previews: string[];
  has_other_lights: boolean;
  outputs: OutputData[];
}

export interface PreviewData {
  rate: number;
  speed: number;
  count: number;
  frames: string;
}

export interface Light extends LightData {
  /** Identifies it on this page. */
  id: string;
  /** Its number within its output, from 1. */
  number: number;
  output: Output;
}

export interface Output extends Omit<OutputData, "lights"> {
  color: string;
  count: number;
  /** Drawn as small dots without names, because there are many. */
  isDense: boolean;
}

/** New places by the key of the light; null for the one of its output. */
export type Changes = Map<string, Position | null>;

export type ViewName = "plan" | "side" | "orbit";
