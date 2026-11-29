import type { TextStyle } from 'react-native';

/** PixelifySans, loaded in the root layout. Mirrors RetroType in Design/Retro.swift. */
export const PIXEL_FONT = 'PixelifySans';

function pixel(size: number, bold = false): TextStyle {
  return { fontFamily: PIXEL_FONT, fontSize: size, fontWeight: bold ? '600' : '400' };
}

export const RetroType = {
  largeTitle: pixel(32, true),
  title: pixel(24, true),
  headline: pixel(18, true),
  label: pixel(17, true),
  caption: pixel(13),
  captionBold: pixel(13, true),
  body: { fontSize: 17 } satisfies TextStyle,
  subheadline: { fontSize: 15 } satisfies TextStyle,
  footnote: { fontSize: 13 } satisfies TextStyle,
  small: { fontSize: 12 } satisfies TextStyle,
  pixel,
};

export const Spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  /** Max readable width on tablets, like `.readableWidth` in Adaptive.swift. */
  readable: 720,
};
