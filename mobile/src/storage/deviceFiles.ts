import { Directory, File, Paths } from 'expo-file-system';

import type { StateFile } from './outbox';

/** local-state.json and waiting photos under the app's documents folder. */
export class DeviceStateFile implements StateFile {
  private readonly root: Directory;
  private readonly photos: Directory;
  private readonly stateFile: File;

  constructor(folder = 'MobiClues') {
    this.root = new Directory(Paths.document, folder);
    this.photos = new Directory(this.root, 'outbox');
    this.root.create({ idempotent: true, intermediates: true });
    this.photos.create({ idempotent: true, intermediates: true });
    this.stateFile = new File(this.root, 'local-state.json');
  }

  async read(): Promise<string | null> {
    return this.stateFile.exists ? this.stateFile.text() : null;
  }

  async write(text: string): Promise<void> {
    // Write to a temporary file and move it, so a crash never leaves half a JSON file.
    const temp = new File(this.root, 'local-state.json.tmp');
    temp.create({ overwrite: true });
    await temp.write(text);
    if (this.stateFile.exists) this.stateFile.delete();
    await temp.move(this.stateFile);
  }

  async keepPhoto(id: string, uri: string): Promise<string> {
    const target = new File(this.photos, `${id}.jpg`);
    if (target.exists) return target.uri;
    const pending = new File(this.photos, `${id}.pending.jpg`);
    if (pending.exists) pending.delete();
    await new File(uri).copy(pending);
    await pending.move(target);
    return target.uri;
  }

  async dropPhoto(uri: string): Promise<void> {
    const file = new File(uri);
    if (file.exists) file.delete();
  }

  /** Clears everything this app stored on the phone. */
  reset(): void {
    if (this.root.exists) this.root.delete();
    this.root.create({ idempotent: true, intermediates: true });
    this.photos.create({ idempotent: true, intermediates: true });
  }
}
