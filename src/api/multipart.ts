import { Platform } from 'react-native';

import type { ClientChecks } from './types';

/**
 * React Native's FormData accepts a `{ uri, name, type }` file part. On web it needs a Blob.
 * Never set Content-Type yourself: fetch adds the boundary.
 */
async function filePart(uri: string, name: string): Promise<Blob | { uri: string; name: string; type: string }> {
  if (Platform.OS === 'web') {
    const response = await fetch(uri);
    return response.blob();
  }
  return { uri, name, type: 'image/jpeg' };
}

/** `image` is the sanitised JPEG and `meta` is the ClientChecks JSON string, as the contract requires. */
export async function captureForm(jpegUri: string, checks: ClientChecks): Promise<FormData> {
  const form = new FormData();
  form.append('image', (await filePart(jpegUri, 'capture.jpg')) as unknown as Blob, 'capture.jpg');
  form.append('meta', JSON.stringify(sortedChecks(checks)));
  return form;
}

export async function jpegFileForm(jpegUri: string): Promise<FormData> {
  const form = new FormData();
  form.append('image', (await filePart(jpegUri, 'artifact.jpg')) as unknown as Blob, 'artifact.jpg');
  return form;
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
