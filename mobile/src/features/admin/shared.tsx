import { Image } from 'expo-image';
import type { ReactNode } from 'react';
import { View } from 'react-native';

import { Icon } from '../../components/Icon';
import { PixelFrame, Title } from '../../components/retro';
import { useApp } from '../../state/app';
import { alpha, usePalette } from '../../theme/colors';

export function PixelGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <PixelFrame>
      <View style={{ gap: 10 }}>
        <Title size="headline">{title}</Title>
        {children}
      </View>
    </PixelFrame>
  );
}

/** The artifact's picture. `stamp` busts the image cache after an upload. */
export function ArtifactThumb({ id, hasImage, size, stamp = 0, path }: { id: string; path?: string; hasImage: boolean; size: number | 'wide'; stamp?: number }) {
  const app = useApp();
  const p = usePalette();
  const style = size === 'wide' ? { height: 180, alignSelf: 'stretch' as const } : { width: size, height: size };
  const source = hasImage ? app.env.client.imageSource(path ?? `/v1/artifacts/${encodeURIComponent(id)}/image?v=${stamp}`) : null;
  return (
    <View style={[style, { borderWidth: 2, borderColor: p.ink, backgroundColor: alpha(p.ink, 0.08), alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }]}>
      {source ? (
        <Image source={source} style={{ width: '100%', height: '100%' }} contentFit="cover" cachePolicy="none" accessibilityLabel="Artifact picture" />
      ) : (
        <Icon name="photo" color={p.secondary} />
      )}
    </View>
  );
}
