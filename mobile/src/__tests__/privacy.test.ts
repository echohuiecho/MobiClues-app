import { inspectMetadata, pixelSize, remainingMetadata, stripMetadata } from '../privacy/jpeg';
import { loadPatterns, passesLuhn, TextPIIScanner } from '../privacy/pii';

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
