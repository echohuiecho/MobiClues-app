import { File } from 'expo-file-system';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import { convertFormDataAsync } from 'expo/src/winter/fetch/convertFormData';

import { captureForm, jpegFileForm, sortedChecks } from '../api/multipart';
import { PrivacyRejection } from '../api/problem';
import { inspectMetadata, pixelSize, remainingMetadata, stripMetadata } from '../privacy/jpeg';
import { loadPatterns, passesLuhn, TextPIIScanner } from '../privacy/pii';
import { preparePhoto } from '../privacy/sanitize';
import { DeviceStateFile } from '../storage/deviceFiles';

jest.mock('expo-image-manipulator', () => ({
  ImageManipulator: { manipulate: jest.fn() },
  SaveFormat: { JPEG: 'jpeg' },
}));

jest.mock('expo-crypto', () => ({
  CryptoDigestAlgorithm: { SHA256: 'SHA-256' },
  digest: async () => new ArrayBuffer(32),
  randomUUID: () => 'clean',
}));

jest.mock('expo-file-system', () => {
  const files = new Map<string, Uint8Array>();
  return {
    Paths: { cache: 'file:///cache' },
    Directory: class {
      uri = 'file:///cache/sanitized';
      create() {}
    },
    File: class {
      uri: string;
      constructor(path: string | { uri: string }, name?: string) {
        this.uri = typeof path === 'string' ? path : path.uri + '/' + name;
      }
      get name() { return this.uri.split('/').pop(); }
      get type() { return this.name?.endsWith('.jpg') ? 'image/jpeg' : ''; }
      get exists() { return files.has(this.uri); }
      create() {}
      async write(bytes: Uint8Array) {
        await new Promise(resolve => setTimeout(resolve, 1));
        files.set(this.uri, bytes);
      }
      async copy(target: { uri: string }) {
        await new Promise(resolve => setTimeout(resolve, 1));
        files.set(target.uri, files.get(this.uri)!);
      }
      async move(target: { uri: string }) {
        await this.copy(target);
        this.delete();
      }
      delete() { files.delete(this.uri); }
      async bytes() { return files.get(this.uri); }
    },
  };
});

// Ports PrivacyTests.swift. The phone re-encodes with expo-image-manipulator, then strips any
// metadata segment the encoder kept. These tests build JPEG headers by hand to prove the strip.

function u16(n: number) {
  return [(n >> 8) & 0xff, n & 0xff];
}
function u32(n: number) {
  return [(n >>> 24) & 0xff, (n >>> 16) & 0xff, (n >>> 8) & 0xff, n & 0xff];
}
function segment(marker: number, payload: number[]) {
  return [0xff, marker, ...u16(payload.length + 2), ...payload];
}
function ascii(text: string) {
  return [...text].map((c) => c.charCodeAt(0));
}

/** A big-endian EXIF block with IFD0 holding Make, Model, a GPS pointer, and an EXIF IFD with DateTimeOriginal. */
function exifPayload(): number[] {
  const tiff: number[] = [0x4d, 0x4d, ...u16(42), ...u32(8)];
  const entry = (tag: number, type: number, count: number, value: number) => [...u16(tag), ...u16(type), ...u32(count), ...u32(value)];
  // IFD0 at offset 8: 4 entries, then next-IFD pointer.
  const ifd0Offset = 8;
  const exifIfdOffset = ifd0Offset + 2 + 4 * 12 + 4;
  const ifd0 = [
    ...u16(4),
    ...entry(0x010f, 2, 4, 0), // Make
    ...entry(0x0110, 2, 4, 0), // Model
    ...entry(0x8769, 4, 1, exifIfdOffset), // ExifIFD
    ...entry(0x8825, 4, 1, 0), // GPS IFD
    ...u32(0),
  ];
  const exifIfd = [...u16(1), ...entry(0x9003, 2, 20, 0), ...u32(0)];
  return [...ascii('Exif'), 0, 0, ...tiff, ...ifd0, ...exifIfd];
}

function jpeg({ withExif = true, withXMP = false } = {}): Uint8Array {
  const sof = segment(0xc0, [8, ...u16(1536), ...u16(2048), 3, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1]);
  const parts = [
    0xff,
    0xd8,
    ...segment(0xe0, [...ascii('JFIF'), 0, 1, 1, 0, 0, 1, 0, 1, 0, 0]),
    ...(withExif ? segment(0xe1, exifPayload()) : []),
    ...(withXMP ? segment(0xe1, [...ascii('http://ns.adobe.com/xap/1.0/'), 0, ...ascii('<x/>')]) : []),
    ...segment(0xfe, ascii('made on a phone')),
    ...sof,
    ...segment(0xda, [1, 1, 0, 0, 0x3f, 0]),
    0x12,
    0x34,
    0xff,
    0xd9,
  ];
  return new Uint8Array(parts);
}

describe('JPEG metadata', () => {
  it('finds GPS, make, model, and capture time in a camera JPEG', () => {
    const report = inspectMetadata(jpeg());
    expect(report).toMatchObject({ hasExif: true, hasGPS: true, hasMake: true, hasModel: true, hasDateTimeOriginal: true });
    expect(remainingMetadata(jpeg())).toBe('GPS');
  });

  it('strips GPS, make, model, XMP, and comments but keeps pixels', () => {
    const original = jpeg({ withXMP: true });
    const clean = stripMetadata(original);
    expect(remainingMetadata(clean)).toBeNull();
    expect(clean.length).toBeLessThan(original.length);
    expect(Array.from(clean.slice(-4))).toEqual([0x12, 0x34, 0xff, 0xd9]);
    expect(pixelSize(clean)).toEqual({ width: 2048, height: 1536 });
  });

  it('leaves an already clean JPEG unchanged', () => {
    const clean = stripMetadata(jpeg({ withExif: false }));
    expect(stripMetadata(clean)).toBe(clean);
  });

  it('rejects bytes that are not a JPEG', () => {
    expect(() => stripMetadata(new Uint8Array([0x89, 0x50, 0x4e, 0x47]))).toThrow();
  });
});

describe('photo uploads', () => {
  const originalFormData = globalThis.FormData;
  beforeAll(() => {
    // Jest supplies Node's browser FormData. Install the native implementation used on phones.
    const native = jest.requireActual('react-native/Libraries/Network/FormData').default;
    const { installFormDataPatch } = jest.requireActual('expo/src/winter/FormData');
    installFormDataPatch(native);
    globalThis.FormData = native;
  });
  afterAll(() => { globalThis.FormData = originalFormData; });

  it('rejects invalid encoder output before a photo can enter the outbox', async () => {
    const encoded = new File('file:///cache/invalid.jpg');
    await encoded.write(new Uint8Array([0x89, 0x50, 0x4e, 0x47]));
    (ImageManipulator.manipulate as jest.Mock).mockReturnValue({
      renderAsync: async () => ({ saveAsync: async () => ({ uri: encoded.uri }) }),
    });
    await expect(preparePhoto('file:///cache/input.png')).rejects.toBeInstanceOf(PrivacyRejection);
  });

  it.each(['camera.jpg', 'library.png', 'library.heic', 'library.webp'])(
    'encodes %s as JPEG and sends only the sanitized bytes through Expo fetch',
    async (name) => {
      const encoded = new File('file:///cache/encoded.jpg');
      await encoded.write(jpeg());
      const saveAsync = jest.fn(async () => ({ uri: encoded.uri }));
      const renderAsync = jest.fn(async () => ({ saveAsync }));
      (ImageManipulator.manipulate as jest.Mock).mockReturnValue({ renderAsync });
      const uri = 'file:///cache/' + name;
      const photo = await preparePhoto(uri);
      expect(ImageManipulator.manipulate).toHaveBeenCalledWith(uri, expect.anything());
      expect(saveAsync).toHaveBeenCalledWith(expect.objectContaining({ format: SaveFormat.JPEG }));

      const queued = await new DeviceStateFile().keepPhoto(name, photo.uri);
      expect(await new File(queued).bytes()).toEqual(stripMetadata(jpeg()));
      const capture = await captureForm(queued, photo.checks);
      const artifact = await jpegFileForm(photo.uri);
      for (const form of [capture, artifact]) {
        // Exercise the same serializer that rejected URI-only parts on Android.
        const { body } = await convertFormDataAsync(form, 'boundary');
        const wire = Buffer.from(body).toString('latin1');
        expect(wire).toMatch(/name="image"; filename="[^"]+\.jpg"\r\ncontent-type: image\/jpeg/i);
        const clean = Buffer.from(stripMetadata(jpeg())).toString('latin1');
        expect(wire).toContain('\r\n\r\n' + clean + '\r\n--boundary');
        expect(wire.includes('name="meta"')).toBe(form === capture);
        if (form === capture) expect(wire).toContain(JSON.stringify(sortedChecks(photo.checks)));
      }
    },
  );
});

describe('personal data patterns', () => {
  const scanner = TextPIIScanner.bundled();

  it('loads every shared pattern', () => {
    expect(scanner.patterns.map((p) => p.name)).toEqual(['hkid', 'hk_phone', 'email', 'payment_card', 'hk_plate']);
  });

  // The same cases as PrivacyTests.matchesSharedPersonalDataPatterns.
  it.each([
    ['HKID A123456(7) on the desk', 'hkid'],
    ['call 9123 4567', 'hk_phone'],
    ['learner@example.com', 'email'],
    ['card 4242424242424242', 'payment_card'],
    ['plate AB1234', 'hk_plate'],
  ])('%s matches %s', (line, name) => {
    expect(scanner.matchLine(line)?.patternName).toBe(name);
  });

  it('ignores ordinary object text and an invalid card number', () => {
    expect(scanner.match(['a woven bamboo basket'])).toBeNull();
    expect(scanner.match(['card 4242424242424241'])).toBeNull();
  });

  it('needs a valid Luhn checksum for cards', () => {
    expect(passesLuhn('4111111111111111')).toBe(true);
    expect(passesLuhn('4111111111111112')).toBe(false);
    const cardOnly = new TextPIIScanner(loadPatterns({ patterns: [{ name: 'payment_card', regex: '\\b(?:[0-9][ -]*?){13,19}\\b', luhn: true }] }));
    expect(cardOnly.matchLine('4111 1111 1111 1112')).toBeNull();
  });
});
