/**
 * Artwork for the party reactions: Noto Emoji by Google (see the LICENSE next
 * to the images).
 *
 * TVs often lack a color emoji font and draw black outlines instead, so the
 * phones and the party screen both show these images.
 */
import dancer from "@/assets/party-reactions/dancer.svg";
import fire from "@/assets/party-reactions/fire.svg";
import heart from "@/assets/party-reactions/heart.svg";
import joy from "@/assets/party-reactions/joy.svg";
import partyPopper from "@/assets/party-reactions/party-popper.svg";
import raisedHands from "@/assets/party-reactions/raised-hands.svg";

export const REACTION_IMAGES: Partial<Record<string, string>> = {
  "🔥": fire,
  "❤️": heart,
  "😂": joy,
  "🙌": raisedHands,
  "🎉": partyPopper,
  "💃": dancer,
};
