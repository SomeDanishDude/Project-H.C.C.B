// Environment detection (spec 9.3 iOS realities).
// In-app browsers (WhatsApp/Instagram/Facebook open links in WKWebView) block or
// break getUserMedia — detect the context and steer the user to a real browser.

export interface AppContext {
  secure: boolean;
  hasGetUserMedia: boolean;
  inApp: boolean;
  inAppName: string | null;
  ios: boolean;
  standalone: boolean;
  demo: boolean;
}

// Known in-app browser UA markers. Order matters only for the display name.
const IN_APP_MARKERS: [RegExp, string][] = [
  [/WhatsApp/i, "WhatsApp"],
  [/Instagram/i, "Instagram"],
  [/FBAN|FBAV|FB_IAB|FBIOS/i, "Facebook"],
  [/Messenger/i, "Messenger"],
  [/MicroMessenger/i, "WeChat"],
  [/musical_ly|TikTok|Bytedance/i, "TikTok"],
  [/Snapchat/i, "Snapchat"],
  [/LinkedInApp/i, "LinkedIn"],
  [/Twitter/i, "Twitter/X"],
  [/Line\//i, "LINE"],
  [/GSA\//i, "Google app"],
];

export function detectContext(): AppContext {
  const ua = navigator.userAgent;
  const params = new URLSearchParams(location.search);
  const ios = /iPhone|iPad|iPod/i.test(ua)
    || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1); // iPadOS lies

  let inAppName: string | null = null;
  for (const [re, name] of IN_APP_MARKERS) {
    if (re.test(ua)) {
      inAppName = name;
      break;
    }
  }
  // Generic iOS WKWebView heuristic: real iOS browsers (Safari, CriOS, FxiOS,
  // EdgiOS) all carry a "Safari/" token; embedded WKWebViews do not.
  if (!inAppName && ios && !/Safari\//i.test(ua)) {
    inAppName = "an in-app browser";
  }
  if (params.get("forceinapp") === "1") {
    inAppName = inAppName ?? "a simulated in-app browser (forceinapp=1)";
  }

  const standalone =
    window.matchMedia?.("(display-mode: standalone)").matches === true
    || (navigator as unknown as { standalone?: boolean }).standalone === true;

  return {
    secure: window.isSecureContext,
    hasGetUserMedia: !!navigator.mediaDevices?.getUserMedia,
    inApp: inAppName !== null,
    inAppName,
    ios,
    standalone,
    demo: params.get("demo") === "1",
  };
}
