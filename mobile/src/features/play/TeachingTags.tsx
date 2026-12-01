import { Text, View } from 'react-native';

import type { TeachingTag } from '../../api/types';
import { useT } from '../../components/retro';
import { alpha, usePalette } from '../../theme/colors';
import { RetroType } from '../../theme/type';

export function TeachingTags({ tags }: { tags: TeachingTag[] }) {
  const p = usePalette();
  const t = useT();
  return <View testID="teaching.tags" style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 5, marginTop: 6, maxWidth: '100%' }}>
    {tags.map(tag => {
      const values = Object.fromEntries((tag.values ?? []).map((v, i) => [i, typeof v === 'string' ? t(v) : v]));
      return <Text key={tag.role} style={[RetroType.footnote, {
        maxWidth: '100%', minWidth: 0, flexShrink: 1, color: p.ink, backgroundColor: alpha(p.teal, 0.16),
        borderColor: p.secondary, borderWidth: 1, borderRadius: 5, paddingHorizontal: 7, paddingVertical: 3,
      }]}>{t(tag.role)} · {t(tag.label, values)}</Text>;
    })}
  </View>;
}
