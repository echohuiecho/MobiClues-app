import { type AudioPlayer, createAudioPlayer, setAudioModeAsync } from 'expo-audio';

export type SoundCue = 'tap' | 'tarot' | 'win' | 'wrongAnswer';

const CUES: Record<SoundCue, number> = {
  tap: require('../../assets/audio/tap.mp3'),
  tarot: require('../../assets/audio/tarot.mp3'),
  win: require('../../assets/audio/win.mp3'),
  wrongAnswer: require('../../assets/audio/wrong_answer.mp3'),
};
const MUSIC = require('../../assets/audio/bgm.mp3') as number;

/** Short cues and a looping bed that mix with other audio. Ports AppAudio.swift. */
class AppAudio {
  effectsEnabled = true;
  musicEnabled = true;
  private players = new Map<SoundCue, AudioPlayer>();
  private music: AudioPlayer | null = null;
  private musicShouldPlay = false;
  private prepared = false;

  prepare() {
    if (this.prepared) return;
    this.prepared = true;
    // Ambient: respect the silent switch and mix with other apps, like AVAudioSession.ambient.
    void setAudioModeAsync({ playsInSilentMode: false, interruptionMode: 'mixWithOthers' }).catch(() => undefined);
    try {
      for (const [cue, source] of Object.entries(CUES) as [SoundCue, number][]) {
        this.players.set(cue, createAudioPlayer(source));
      }
      this.music = createAudioPlayer(MUSIC);
      this.music.loop = true;
      this.music.volume = 0.35;
    } catch {
      // Audio is decoration. A missing codec must not stop the app.
    }
    this.refreshMusic();
  }

  configure(effects: boolean, music: boolean) {
    this.effectsEnabled = effects;
    this.musicEnabled = music;
    this.refreshMusic();
  }

  play(cue: SoundCue) {
    if (!this.effectsEnabled) return;
    const player = this.players.get(cue);
    if (!player) return;
    void player.seekTo(0).then(() => player.play()).catch(() => undefined);
  }

  /** True while the app is in the foreground and past onboarding. */
  setMusicActive(active: boolean) {
    this.musicShouldPlay = active;
    this.refreshMusic();
  }

  private refreshMusic() {
    const music = this.music;
    if (!music) return;
    if (this.musicEnabled && this.musicShouldPlay) {
      if (!music.playing) music.play();
    } else if (music.playing) {
      music.pause();
    }
  }
}

export const appAudio = new AppAudio();
