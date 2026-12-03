import { Popover, Slider } from "radix-ui";
import { type KeyboardEvent, type PointerEvent, useId, useState } from "react";
import { isHexColor } from "../element-style";
import { TextField } from "./fields";

type Color = { hue: number; saturation: number; brightness: number };

function fromHex(hex: string): Color {
  const red = Number.parseInt(hex.slice(1, 3), 16) / 255;
  const green = Number.parseInt(hex.slice(3, 5), 16) / 255;
  const blue = Number.parseInt(hex.slice(5, 7), 16) / 255;
  const brightness = Math.max(red, green, blue);
  const chroma = brightness - Math.min(red, green, blue);
  if (chroma === 0) return { hue: 0, saturation: 0, brightness };

  const sector =
    brightness === red
      ? (green - blue) / chroma
      : brightness === green
        ? 2 + (blue - red) / chroma
        : 4 + (red - green) / chroma;
  return {
    hue: (sector * 60 + 360) % 360,
    saturation: chroma / brightness,
    brightness,
  };
}

function toHex({ hue, saturation, brightness }: Color): string {
  const chroma = brightness * saturation;
  const sector = hue / 60;
  const secondary = chroma * (1 - Math.abs((sector % 2) - 1));
  const channels = [
    [chroma, secondary, 0],
    [secondary, chroma, 0],
    [0, chroma, secondary],
    [0, secondary, chroma],
    [secondary, 0, chroma],
    [chroma, 0, secondary],
  ][Math.floor(sector)] ?? [chroma, 0, 0];
  return `#${channels
    .map((channel) =>
      Math.round((channel + brightness - chroma) * 255)
        .toString(16)
        .padStart(2, "0"),
    )
    .join("")}`;
}

const clamp = (value: number) => Math.max(0, Math.min(1, value));

function ColorPalette({
  value,
  onChange,
}: {
  value: string | undefined;
  onChange: (value: string | undefined) => void;
}) {
  const [color, setColor] = useState(() =>
    fromHex(value && isHexColor(value) ? value : "#ff0000"),
  );
  const instructions = useId();
  const { hue, saturation, brightness } = color;
  const hueColor = `hsl(${hue} 100% 50%)`;

  function change(next: Color) {
    setColor(next);
    const hex = toHex(next);
    if (hex !== value?.toLowerCase()) onChange(hex);
  }

  function point(event: PointerEvent<HTMLButtonElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (!(bounds.width && bounds.height)) return;
    change({
      hue,
      saturation: clamp((event.clientX - bounds.left) / bounds.width),
      brightness: 1 - clamp((event.clientY - bounds.top) / bounds.height),
    });
  }

  function nudge(event: KeyboardEvent<HTMLButtonElement>) {
    const { key, shiftKey } = event;
    if (!key.startsWith("Arrow")) return;
    event.preventDefault();
    const step = shiftKey ? 0.1 : 0.01;
    change({
      hue,
      saturation: clamp(
        saturation +
          (key === "ArrowRight" ? step : key === "ArrowLeft" ? -step : 0),
      ),
      brightness: clamp(
        brightness +
          (key === "ArrowUp" ? step : key === "ArrowDown" ? -step : 0),
      ),
    });
  }

  return (
    <>
      <p id={instructions} className="sr-only">
        Use left and right for saturation and up and down for brightness. Hold
        Shift for larger steps.
      </p>
      <button
        type="button"
        aria-label="Saturation and brightness"
        aria-describedby={instructions}
        className="relative block h-30 w-full touch-none cursor-crosshair rounded-md focus-visible:outline-2 focus-visible:outline-offset-2"
        style={{
          backgroundColor: hueColor,
          backgroundImage:
            "linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, transparent)",
        }}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          point(event);
        }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId))
            point(event);
        }}
        onKeyDown={nudge}
      >
        <span
          aria-hidden
          className="pointer-events-none absolute size-3.5 -translate-1/2 rounded-full border-2 border-white shadow-sm outline outline-black/45"
          style={{
            left: `${saturation * 100}%`,
            top: `${(1 - brightness) * 100}%`,
            backgroundColor: toHex(color),
          }}
        />
      </button>
      <Slider.Root
        value={[Math.min(359, Math.round(hue))]}
        max={359}
        onValueChange={([next]) => {
          if (next !== undefined) change({ ...color, hue: next });
        }}
        className="relative flex h-5 w-full touch-none select-none items-center"
      >
        <Slider.Track
          className="h-2 w-full rounded-full"
          style={{
            backgroundImage:
              "linear-gradient(to right, red, yellow, lime, cyan, blue, magenta, red)",
          }}
        />
        <Slider.Thumb
          aria-label="Hue"
          className="block size-3.5 cursor-ew-resize rounded-full border-2 border-white shadow-sm outline outline-black/45 focus-visible:outline-foreground"
          style={{ backgroundColor: hueColor }}
        />
      </Slider.Root>
      <Popover.Close asChild>
        <button
          type="button"
          disabled={value === undefined}
          onClick={() => onChange(undefined)}
          className="ml-auto block rounded px-1.5 py-0.5 text-muted-foreground text-xs enabled:cursor-pointer enabled:hover:bg-highlight enabled:hover:text-foreground disabled:opacity-40"
        >
          Reset color
        </button>
      </Popover.Close>
    </>
  );
}

export function ColorField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string | undefined;
  onChange: (value: string | undefined) => void;
}) {
  const [typed, setTyped] = useState<string>();
  const color = value && isHexColor(value) ? value : undefined;
  const pickerLabel = `Pick ${label.toLowerCase()}`;
  return (
    <div className="flex min-w-0 items-center justify-end gap-2">
      <TextField
        label={label}
        value={typed ?? value ?? ""}
        placeholder="Default"
        showLabel={false}
        className="w-21 border-transparent bg-transparent px-1.5 tabular-nums focus-within:border-input [&>input]:text-right"
        onChange={(next) => {
          setTyped(next);
          const color = next.trim();
          if (!color || color === "transparent" || isHexColor(color))
            onChange(color || undefined);
        }}
        onBlur={() => setTyped(undefined)}
      />
      <Popover.Root>
        <Popover.Trigger asChild>
          <button
            type="button"
            aria-label={pickerLabel}
            title={pickerLabel}
            className="size-4 shrink-0 cursor-pointer rounded-full outline outline-foreground/25 hover:outline-foreground/55 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground/75"
            style={{ backgroundColor: color }}
          />
        </Popover.Trigger>
        <Popover.Portal>
          <Popover.Content
            aria-label={pickerLabel}
            align="end"
            sideOffset={8}
            collisionPadding={8}
            className="z-50 w-52 space-y-2 rounded-lg border border-border bg-popover p-2.5 text-foreground shadow-xl motion-safe:data-[state=open]:animate-in motion-safe:data-[state=open]:fade-in-0 motion-safe:data-[state=closed]:animate-out motion-safe:data-[state=closed]:fade-out-0"
          >
            <ColorPalette value={value} onChange={onChange} />
          </Popover.Content>
        </Popover.Portal>
      </Popover.Root>
    </div>
  );
}
