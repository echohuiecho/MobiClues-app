import { SymbolView } from 'expo-symbols';
import type { AndroidSymbol } from 'expo-symbols';
import { Text } from 'react-native';
import type { SFSymbol } from 'sf-symbols-typescript';

/** SF Symbols on iOS, Material Symbols on Android, from one semantic name. */
const ICONS = {
  play: ['camera.viewfinder', 'center_focus_strong'],
  inventory: ['square.grid.2x2', 'grid_view'],
  chat: ['bubble.left.and.bubble.right', 'forum'],
  profile: ['person.crop.circle', 'account_circle'],
  more: ['ellipsis.circle', 'more_horiz'],
  checked: ['checkmark.square.fill', 'check_box'],
  warning: ['exclamationmark.triangle', 'warning'],
  chevron: ['chevron.right', 'chevron_right'],
  photo: ['photo', 'photo'],
  library: ['photo.on.rectangle', 'photo_library'],
  close: ['xmark.circle.fill', 'close'],
  plus: ['plus', 'add'],
  send: ['arrow.up.circle.fill', 'arrow_upward'],
  star: ['star.fill', 'star'],
  starEmpty: ['star', 'star_border'],
  question: ['questionmark.circle', 'help'],
  circle: ['circle', 'circle'],
  diamond: ['diamond', 'diamond'],
  sparkles: ['sparkles', 'auto_awesome'],
  eye: ['eye', 'visibility'],
  flask: ['flask', 'science'],
  chart: ['chart.bar', 'bar_chart'],
  cap: ['graduationcap', 'school'],
  seal: ['checkmark.seal', 'verified'],
  trade: ['arrow.left.arrow.right', 'swap_horiz'],
  shield: ['shield', 'shield'],
  trophy: ['trophy.fill', 'emoji_events'],
  book: ['book', 'menu_book'],
  gear: ['gearshape', 'settings'],
  stethoscope: ['stethoscope', 'monitor_heart'],
  stack: ['square.stack.3d.up', 'stacks'],
  newItem: ['plus.square', 'add_box'],
  lock: ['lock', 'lock'],
  filter: ['line.3.horizontal.decrease.circle', 'filter_list'],
  check: ['checkmark.circle.fill', 'check_circle'],
  trash: ['trash', 'delete'],
  copy: ['doc.on.doc', 'content_copy'],
  wifi: ['antenna.radiowaves.left.and.right', 'wifi'],
  box: ['shippingbox', 'inventory_2'],
  bubble: ['bubble.left', 'chat_bubble'],
  expand: ['arrow.up.left.and.arrow.down.right', 'open_in_full'],
  noPerson: ['person.fill.xmark', 'person_off'],
  shutter: ['circle.inset.filled', 'camera'],
  scroll: ['scroll', 'description'],
  note: ['note.text', 'sticky_note_2'],
} satisfies Record<string, [SFSymbol, AndroidSymbol]>;

export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 20, color }: { name: IconName; size?: number; color: string }) {
  const [ios, android] = ICONS[name];
  return (
    <SymbolView
      name={{ ios, android, web: android }}
      size={size}
      tintColor={color}
      fallback={<Text style={{ color, fontSize: size * 0.8 }}>•</Text>}
    />
  );
}
