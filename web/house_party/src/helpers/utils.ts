import api from "@/plugins/api";
import {
  ImageType,
  type Artist,
  type ItemMapping,
  type MediaItemImage,
  type MediaItemPalette,
  type MediaItemType,
  type QueueItem,
} from "@/plugins/api/interfaces";
import Color from "color";

export const getArtistsString = function (
  artists: Array<Artist | ItemMapping>,
  size?: number,
) {
  if (!artists) return "";
  if (size)
    return artists
      .slice(0, size)
      .map((x) => {
        return x.name;
      })
      .join(" | ");
  return artists
    .map((x) => {
      return x.name;
    })
    .join(" | ");
};

// Sizes accepted by the imageproxy. 0 means
// no resize. Anything else returns HTTP 400, so we round up to the next
// allowed value for arbitrary caller-supplied sizes.
const IMAGEPROXY_ALLOWED_SIZES = [80, 160, 256, 512, 1024] as const;

const normalizeImageProxySize = function (size?: number): number {
  if (!size || size <= 0) return 0;
  for (const allowed of IMAGEPROXY_ALLOWED_SIZES) {
    if (size <= allowed) return allowed;
  }
  return IMAGEPROXY_ALLOWED_SIZES[IMAGEPROXY_ALLOWED_SIZES.length - 1];
};

/**
 * Get the proper image URL for player media, handling protocol mismatches
 * and backend-provided imageproxy URLs.
 *
 * - If URL is HTTP but frontend is served over HTTPS, return an empty string (mixed content)
 * - If URL is already an imageproxy URL from another host, transform to use our baseUrl
 * - Otherwise return the URL as-is
 *
 * Returns an empty string when there is no url the browser can load, so callers
 * can fall back to another image instead of rendering a broken one.
 */
export const getMediaImageUrl = function (
  imageUrl: string | null | undefined,
): string {
  if (!imageUrl) return "";

  // Handle data URLs directly
  if (imageUrl.startsWith("data:image")) return imageUrl;

  // Rebuild existing imageproxy URLs (/imageproxy/<64-hex-id>?size=256&fmt=jpg)
  // with our baseUrl. Pass a base so relative inputs like `/imageproxy/<id>?size=...` parse,
  // and swallow parse errors so a malformed input falls through unchanged.
  if (imageUrl.includes("/imageproxy")) {
    try {
      const url = new URL(imageUrl, api.baseUrl || window.location.href);
      if (url.pathname.startsWith("/imageproxy/")) {
        const proxyId = url.pathname.slice("/imageproxy/".length);
        const params = url.searchParams.toString();
        return params
          ? `${api.baseUrl}/imageproxy/${proxyId}?${params}`
          : `${api.baseUrl}/imageproxy/${proxyId}`;
      }
    } catch {
      // fall through and return imageUrl as-is below
    }
  }

  // Check for protocol mismatch: HTTP image URL but HTTPS frontend
  const urlProtocol = imageUrl.split("://")[0];
  const pageProtocol = window.location.protocol.replace(":", "");

  if (urlProtocol === "http" && pageProtocol === "https") {
    // The browser blocks it as mixed content, and proxying it needs a
    // server-issued proxy_id which we don't have here
    return "";
  }

  return imageUrl;
};

/**
 * Whether an image can be fetched: the server resolves a remote one by its
 * address, and proxies one of a source this account can't see. Any other needs
 * its provider.
 */
const imageIsUsable = function (img: MediaItemImage) {
  if (img.remotely_accessible) return true;
  const provider = api.providers[img.provider];
  if (!provider) return !!img.proxy_id || img.provider === "builtin";
  return provider.available;
};

/**
 * Get image from a MediaItem, ItemMapping, or QueueItem.
 */
export const getMediaItemImage = function (
  mediaItem?: MediaItemType | ItemMapping | QueueItem,
  type: ImageType = ImageType.THUMB,
): MediaItemImage | undefined {
  if (!mediaItem) return undefined;

  // handle QueueItem
  if ("media_item" in mediaItem && mediaItem.media_item) {
    // prefer image_url provided in queueItem's streamdetails
    const liveImageUrl = mediaItem.streamdetails?.stream_metadata?.image_url;
    if (liveImageUrl && getMediaImageUrl(liveImageUrl))
      return {
        type: ImageType.THUMB,
        path: liveImageUrl,
        provider: "builtin",
        remotely_accessible: true,
      };
    // fallback to media_item's image
    const mediaItemImage = getMediaItemImage(mediaItem.media_item);
    if (mediaItemImage) return mediaItemImage;
  }

  // handle image in queueitem or itemmapping
  if (
    "image" in mediaItem &&
    mediaItem.image &&
    mediaItem.image.type == type &&
    imageIsUsable(mediaItem.image)
  )
    return mediaItem.image;

  // always prefer album image for tracks
  if ("album" in mediaItem && mediaItem.album) {
    const albumImage = getMediaItemImage(mediaItem.album, type);
    if (albumImage) return albumImage;
  }

  // handle regular image within mediaitem
  if ("metadata" in mediaItem && mediaItem.metadata.images) {
    for (const img of mediaItem.metadata.images) {
      if (img.type == type && imageIsUsable(img)) return img;
    }
  }

  // retry with album/track artist(s)
  if ("artists" in mediaItem && mediaItem.artists) {
    for (const artist of mediaItem.artists) {
      const artistImage = getMediaItemImage(artist, type);
      if (artistImage) return artistImage;
    }
  }

  // allow landscape fallback
  if (type == ImageType.THUMB) {
    return getMediaItemImage(mediaItem, ImageType.LANDSCAPE);
  }
};

/**
 * Get the URL for a MediaItemImage, handling protocol mismatches and resizing.
 * This is used for MediaItem images (albums, tracks, artists, etc.)
 */
export const getMediaItemImageUrl = function (
  img: MediaItemImage,
  size?: number,
): string {
  if (!img || !img.path) return "";
  if (img.path.startsWith("data:image")) return img.path;
  if (
    !img.remotely_accessible ||
    size ||
    img.path.split("//")[0] != window.location.protocol
  ) {
    // force imageproxy if image is not remotely accessible or we need a resized thumb
    // Note that we play it safe here and always enforce the proxy if the schema is different
    if (img.proxy_id) {
      const normalizedSize = normalizeImageProxySize(size);
      return normalizedSize
        ? `${api.baseUrl}/imageproxy/${img.proxy_id}?size=${normalizedSize}`
        : `${api.baseUrl}/imageproxy/${img.proxy_id}`;
    }
    return img.remotely_accessible ? getMediaImageUrl(img.path) : "";
  }
  // else: return image as-is (use getMediaImageUrl for protocol handling)
  return getMediaImageUrl(img.path);
};

/**
 * Get the image thumbnail URL for a MediaItem, ItemMapping, or QueueItem.
 */
export const getImageThumbForItem = function (
  mediaItem?: MediaItemType | ItemMapping | QueueItem,
  type: ImageType = ImageType.THUMB,
  size?: number,
): string | undefined {
  if (!mediaItem) return;
  // find image in mediaitem
  const img = getMediaItemImage(mediaItem, type);
  if (!img || !img.path) return undefined;
  return getMediaItemImageUrl(img, size);
};

export const numberRange = function (start: number, end: number): number[] {
  return Array(end - start + 1)
    .fill(start)
    .map((x, y) => x + y);
};

//Get correct colour

export interface ImageColorPalette {
  lightColor: string;
  darkColor: string;
}

/** The colors the server took from the artwork, empty when it has none. */
export function paletteFromServer(
  palette: MediaItemPalette | null | undefined,
): ImageColorPalette {
  return {
    lightColor: palette?.on_dark ? Color.rgb(palette.on_dark).hex() : "",
    darkColor: palette?.on_light ? Color.rgb(palette.on_light).hex() : "",
  };
}

/**
 * Copy text to the clipboard.
 *
 * :param text: The text to copy.
 * :return: Promise that resolves to true only when the text actually reached
 *   the clipboard.
 */
export async function copyToClipboard(text: string): Promise<boolean> {
  if (!text) return false;

  // Only exposed in secure contexts (https / localhost); the catch also
  // covers a permission the browser refuses.
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (error) {
      console.error(
        "Clipboard API failed, falling back to legacy method:",
        error,
      );
    }
  }

  return legacyCopy(text);
}

/**
 * Copy text by selecting it and running the copy command, for contexts without
 * the Clipboard API.
 *
 * :param text: The text to copy.
 * :return: True when the text reached the clipboard.
 */
const legacyCopy = function (text: string): boolean {
  // Reka UI menus and dialogs trap focus and pull it back into themselves, which
  // clears a selection made anywhere else, so keep the node inside the trap.
  const host =
    document.activeElement?.closest<HTMLElement>(
      "[role=dialog], [role=menu]",
    ) ?? document.body;

  const node = document.createElement("span");
  node.textContent = text;
  node.setAttribute("aria-hidden", "true");
  // Browsers refuse to copy from a node they treat as not rendered, so clip it
  // out of sight instead of hiding it.
  node.style.all = "unset";
  node.style.position = "fixed";
  node.style.top = "0";
  node.style.clip = "rect(0, 0, 0, 0)";
  node.style.whiteSpace = "pre";
  // global.css disables selection on every element
  node.style.setProperty("-webkit-user-select", "text");
  node.style.userSelect = "text";

  let copied = false;
  const onCopy = function (event: ClipboardEvent) {
    // without a clipboard to write to, leave the copy to the browser and let
    // the caller report a failure rather than an unverifiable success
    if (!event.clipboardData) return;
    event.preventDefault();
    event.clipboardData.setData("text/plain", text);
    copied = true;
  };
  node.addEventListener("copy", onCopy);

  const selection = window.getSelection();
  host.appendChild(node);
  try {
    const range = document.createRange();
    range.selectNodeContents(node);
    selection?.removeAllRanges();
    selection?.addRange(range);
    // The command reports success even when nothing was written, so the handler
    // above is what tells us whether the text really got there.
    document.execCommand("copy");
  } catch (error) {
    console.error("Failed to copy to clipboard:", error);
  } finally {
    selection?.removeAllRanges();
    node.removeEventListener("copy", onCopy);
    node.remove();
  }

  return copied;
};
