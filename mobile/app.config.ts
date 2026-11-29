import type { ConfigContext, ExpoConfig } from 'expo/config';
import { withAndroidManifest } from 'expo/config-plugins';

/**
 * Plain HTTP to a LAN server is allowed only in the development variant
 * (APP_VARIANT=development, set by the EAS "development" profile). Release builds use HTTPS,
 * e.g. the Tailscale `https://<pc>.ts.net` address. Expo Go already allows HTTP.
 */
export default ({ config }: ConfigContext): ExpoConfig => {
  const development = process.env.APP_VARIANT === 'development';
  let next: ExpoConfig = {
    ...(config as ExpoConfig),
    ios: {
      ...config.ios,
      infoPlist: {
        ...config.ios?.infoPlist,
        ...(development ? { NSAppTransportSecurity: { NSAllowsArbitraryLoads: true, NSAllowsLocalNetworking: true } } : {}),
      },
    },
  };
  if (development) {
    next = withAndroidManifest(next, (mod) => {
      const app = mod.modResults.manifest.application?.[0];
      if (app) app.$['android:usesCleartextTraffic'] = 'true';
      return mod;
    });
  }
  return next;
};
