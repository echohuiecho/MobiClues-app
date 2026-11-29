/**
 * A small JPEG segment walker. The phone re-encodes every capture, then strips any metadata segment
 * the encoder may have kept, then checks the result. Pure functions, so they run under Jest.
 */

const SOI = 0xd8;
const SOS = 0xda;
const EOI = 0xd9;

/** Segments that carry camera, location, or editing metadata. APP0 (JFIF) and APP14 (Adobe colour) stay. */
const METADATA_MARKERS = new Set([
  0xe1, // APP1: EXIF or XMP
  0xe2, // APP2: ICC profile, FlashPix
  0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xeb, 0xec,
  0xed, // APP13: Photoshop IPTC
  0xef,
  0xfe, // COM: comment
]);

export interface JpegSegment {
  marker: number;
  start: number;
  /** Exclusive end, including the marker and length bytes. */
  end: number;
}

export function isJpeg(bytes: Uint8Array): boolean {
  return bytes.length > 3 && bytes[0] === 0xff && bytes[1] === SOI;
}

/** Lists the header segments up to start-of-scan. Throws on a malformed file. */
export function segments(bytes: Uint8Array): JpegSegment[] {
  if (!isJpeg(bytes)) throw new Error('Not a JPEG');
  const found: JpegSegment[] = [];
  let offset = 2;
  while (offset + 4 <= bytes.length) {
    if (bytes[offset] !== 0xff) throw new Error('Malformed JPEG marker');
    let marker = bytes[offset + 1];
    while (marker === 0xff) {
      offset += 1;
      marker = bytes[offset + 1];
    }
    if (marker === SOS || marker === EOI) break;
    const length = (bytes[offset + 2] << 8) | bytes[offset + 3];
    if (length < 2) throw new Error('Malformed JPEG segment');
    const end = offset + 2 + length;
    if (end > bytes.length) throw new Error('Truncated JPEG segment');
    found.push({ marker, start: offset, end });
    offset = end;
  }
  return found;
}

/** Returns a copy of the JPEG without metadata segments. Pixel data is untouched. */
export function stripMetadata(bytes: Uint8Array): Uint8Array {
  const all = segments(bytes);
  const drop = all.filter((s) => METADATA_MARKERS.has(s.marker));
  if (drop.length === 0) return bytes;
  const removed = drop.reduce((total, s) => total + (s.end - s.start), 0);
  const out = new Uint8Array(bytes.length - removed);
  let write = 0;
  let read = 0;
  for (const s of drop) {
    out.set(bytes.subarray(read, s.start), write);
    write += s.start - read;
    read = s.end;
  }
  out.set(bytes.subarray(read), write);
  return out;
}

export interface MetadataReport {
  hasExif: boolean;
  hasGPS: boolean;
  hasMake: boolean;
  hasModel: boolean;
  hasDateTimeOriginal: boolean;
  hasXMP: boolean;
}

const TAG_MAKE = 0x010f;
const TAG_MODEL = 0x0110;
const TAG_EXIF_IFD = 0x8769;
const TAG_GPS_IFD = 0x8825;
const TAG_DATETIME_ORIGINAL = 0x9003;

function readTags(view: DataView, tiff: number, ifd: number, little: boolean): Map<number, number> {
  const tags = new Map<number, number>();
  if (tiff + ifd + 2 > view.byteLength) return tags;
  const count = view.getUint16(tiff + ifd, little);
  for (let i = 0; i < count; i += 1) {
    const entry = tiff + ifd + 2 + i * 12;
    if (entry + 12 > view.byteLength) break;
    tags.set(view.getUint16(entry, little), view.getUint32(entry + 8, little));
  }
  return tags;
}

/** Reports which sensitive fields a JPEG still carries. Mirrors ImageSanitizer.verifyClean. */
export function inspectMetadata(bytes: Uint8Array): MetadataReport {
  const report: MetadataReport = {
    hasExif: false,
    hasGPS: false,
    hasMake: false,
    hasModel: false,
    hasDateTimeOriginal: false,
    hasXMP: false,
  };
  for (const s of segments(bytes)) {
    if (s.marker !== 0xe1) continue;
    const payload = bytes.subarray(s.start + 4, s.end);
    const header = String.fromCharCode(...payload.subarray(0, 6));
    if (header.startsWith('http:') || String.fromCharCode(...payload.subarray(0, 28)).includes('ns.adobe.com/xap')) {
      report.hasXMP = true;
      continue;
    }
    if (header !== 'Exif\0\0') continue;
    report.hasExif = true;
    const view = new DataView(payload.buffer, payload.byteOffset, payload.byteLength);
    const tiff = 6;
    if (view.byteLength < tiff + 8) continue;
    const little = view.getUint16(tiff) === 0x4949;
    const ifd0 = view.getUint32(tiff + 4, little);
    const tags = readTags(view, tiff, ifd0, little);
    report.hasMake ||= tags.has(TAG_MAKE);
    report.hasModel ||= tags.has(TAG_MODEL);
    report.hasGPS ||= tags.has(TAG_GPS_IFD);
    const exifIfd = tags.get(TAG_EXIF_IFD);
    if (exifIfd !== undefined) {
      report.hasDateTimeOriginal ||= readTags(view, tiff, exifIfd, little).has(TAG_DATETIME_ORIGINAL);
    }
  }
  return report;
}

/** The first sensitive field still present, or null when the file is clean. */
export function remainingMetadata(bytes: Uint8Array): string | null {
  const report = inspectMetadata(bytes);
  if (report.hasGPS) return 'GPS';
  if (report.hasMake) return 'Make';
  if (report.hasModel) return 'Model';
  if (report.hasDateTimeOriginal) return 'DateTimeOriginal';
  if (report.hasExif) return 'EXIF';
  if (report.hasXMP) return 'XMP';
  return null;
}

/** Width and height from the first start-of-frame segment. */
export function pixelSize(bytes: Uint8Array): { width: number; height: number } {
  for (const s of segments(bytes)) {
    if (s.marker >= 0xc0 && s.marker <= 0xcf && s.marker !== 0xc4 && s.marker !== 0xc8 && s.marker !== 0xcc) {
      const height = (bytes[s.start + 5] << 8) | bytes[s.start + 6];
      const width = (bytes[s.start + 7] << 8) | bytes[s.start + 8];
      return { width, height };
    }
  }
  return { width: 0, height: 0 };
}
