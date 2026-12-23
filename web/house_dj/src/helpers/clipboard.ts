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
