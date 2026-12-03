import { File } from 'expo-file-system';
import { Platform } from 'react-native';

import type { ClientChecks } from './types';

/** Expo fetch reads the sanitized .jpg through File.bytes() and supplies the multipart boundary. */
async function imageForm(uri: string, webFilename: string): Promise<FormData> {
  const form = new FormData();
  if (Platform.OS === 'web') {
    const response = await fetch(uri);
    form.append('image', await response.blob(), webFilename);
  } else {
    form.append('image', new File(uri));
  }
  return form;
}

/** `image` is the sanitised JPEG and `meta` is the ClientChecks JSON string, as the contract requires. */
export async function captureForm(jpegUri: string, checks: ClientChecks): Promise<FormData> {
  const form = await imageForm(jpegUri, 'capture.jpg');
  form.append('meta', JSON.stringify(sortedChecks(checks)));
  return form;
}

export function jpegFileForm(jpegUri: string): Promise<FormData> {
  return imageForm(jpegUri, 'artifact.jpg');
}

/** Keys sorted, like the Swift encoder, so a resend is byte-identical. */
export function sortedChecks(checks: ClientChecks): ClientChecks {
  return {
    client_version: checks.client_version,
    exif_stripped: checks.exif_stripped,
    faces_checked: checks.faces_checked,
    faces_found: checks.faces_found,
    pii_checked: checks.pii_checked,
    sanitize_ms: checks.sanitize_ms,
  };
}
