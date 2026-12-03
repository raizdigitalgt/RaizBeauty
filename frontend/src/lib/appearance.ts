import type { CSSProperties } from "react";

export type Appearance = {
  platform_name: string;
  commercial_name: string;
  logo_url: string | null;
  favicon_url: string | null;
  login_logo_url: string | null;
  login_image_url: string | null;
  welcome: string;
  slogan: string;
  support_email: string | null;
  support_phone: string;
  address: string;
  accent: string;
  secondary: string;
};

export function appearanceTokens(
  primary?: string,
  secondary?: string,
): CSSProperties {
  function accessible(color: string | undefined, fallback: string) {
    if (!color || !/^#[0-9a-f]{6}$/i.test(color)) return fallback;
    const [red, green, blue] = [1, 3, 5].map((offset) => {
      const channel = parseInt(color.slice(offset, offset + 2), 16) / 255;
      return channel <= 0.04045
        ? channel / 12.92
        : ((channel + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue >= 0.34
      ? color.toLowerCase()
      : fallback;
  }
  const main = accessible(primary, "#b784f5");
  return {
    "--primary": main,
    "--primary-hover":
      main === "#b784f5"
        ? "#a66ceb"
        : `color-mix(in srgb, ${main} 90%, #141416)`,
    "--accent": accessible(secondary, "#d4b5ff"),
  } as CSSProperties;
}
