import { CryptoDigestAlgorithm, digest, randomUUID } from 'expo-crypto';
import { Directory, File, Paths } from 'expo-file-system';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

import { PrivacyRejection } from '../api/problem';
import type { SanitizedPhoto } from '../api/types';
import { API_CONTRACT_VERSION } from '../api/types';
import { pixelSize, remainingMetadata, stripMetadata } from './jpeg';

/**
 * On-device person detection. Expo Go has no Vision equivalent, so the default reports "not checked"
 * and the server's face gate decides (see docs/adr/012-expo-client.md, Risk 1). A development build can
 * plug in an ML Kit detector here without touching the rest of the pipeline.
 */
export interface FaceDetector {
  readonly available: boolean;
  countPeople(uri: string): Promise<number>;
}

export const serverOnlyFaceCheck: FaceDetector = {
  available: false,
  countPeople: async () => 0,
};

export interface SanitizerOptions {
  maxPixelSize?: number;
  quality?: number;
  faceDetector?: FaceDetector;
}

function hex(buffer: ArrayBuffer): string {
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, '0')).join('');
}

function workDirectory(): Directory {
  const dir = new Directory(Paths.cache, 'MobiClues', 'sanitized');
  dir.create({ idempotent: true, intermediates: true });
  return dir;
}

/** SHA-256 of a byte array, in hex. */
export async function sha256(bytes: Uint8Array): Promise<string> {
  return hex(await digest(CryptoDigestAlgorithm.SHA256, new Uint8Array(bytes)));
}

/**
 * Decode, orient, downscale to 2048 px, and re-encode as JPEG. Then strip any metadata segment the
 * encoder kept and refuse the photo if GPS, camera make or model, or capture time survive.
 * The original capture is deleted when `deleteSource` is set, and never returned.
 */
export async function preparePhoto(
  sourceUri: string,
  { maxPixelSize = 2048, quality = 0.8, faceDetector = serverOnlyFaceCheck }: SanitizerOptions = {},
  deleteSource = false,
): Promise<SanitizedPhoto> {
  const started = Date.now();
  let encodedUri: string;
  try {
    const context = ImageManipulator.manipulate(sourceUri, { maxWidth: maxPixelSize, maxHeight: maxPixelSize });
    const image = await context.renderAsync();
    const saved = await image.saveAsync({ format: SaveFormat.JPEG, compress: quality });
    encodedUri = saved.uri;
  } catch {
    throw new PrivacyRejection({ kind: 'unparseable' }, null);
  } finally {
    if (deleteSource) {
      try {
        const original = new File(sourceUri);
        if (original.exists) original.delete();
      } catch {
        // The camera may already have removed its temporary file.
      }
    }
  }

  const encoded = new File(encodedUri);
  let bytes: Uint8Array;
  try {
    bytes = stripMetadata(await encoded.bytes());
  } catch {
    throw new PrivacyRejection({ kind: 'unparseable' }, null);
  }

  const clean = new File(workDirectory(), `${randomUUID()}.jpg`);
  clean.create({ overwrite: true });
  await clean.write(bytes);
  if (encoded.uri !== clean.uri && encoded.exists) encoded.delete();

  const left = remainingMetadata(bytes);
  if (left) throw new PrivacyRejection({ kind: 'metadataRemained', field: left }, clean.uri);

  let facesFound = 0;
  if (faceDetector.available) {
    facesFound = await faceDetector.countPeople(clean.uri);
    if (facesFound > 0) throw new PrivacyRejection({ kind: 'faceDetected', count: facesFound }, clean.uri);
  }

  const size = pixelSize(bytes);
  return {
    uri: clean.uri,
    width: size.width,
    height: size.height,
    sha256: await sha256(bytes),
    checks: {
      exif_stripped: true,
      faces_checked: faceDetector.available,
      faces_found: facesFound,
      // Text in the photo is checked by the server; Expo Go has no on-device OCR.
      pii_checked: false,
      client_version: API_CONTRACT_VERSION,
      sanitize_ms: Date.now() - started,
    },
  };
}
