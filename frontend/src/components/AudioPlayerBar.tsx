import { useEffect, useRef, useState } from 'react';
import { Headphones, Pause, Play, RotateCcw, Volume2, VolumeX } from 'lucide-react';

interface AudioPlayerBarProps {
  src: string;
  title?: string;
  sectionName?: string;
  playLimit?: number | null;
  storageKey?: string;
}

function formatAudioTime(seconds: number): string {
  if (!seconds || isNaN(seconds)) return '00:00';
  const mins = Math.floor(seconds / 60);
  const secs = Math.floor(seconds % 60);
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export default function AudioPlayerBar({
  src,
  title,
  sectionName,
  playLimit = null,
  storageKey,
}: AudioPlayerBarProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1);
  const [isMuted, setIsMuted] = useState(false);
  const [playsUsed, setPlaysUsed] = useState<number>(() => {
    if (!storageKey) return 0;
    try {
      const saved = Number(localStorage.getItem(storageKey));
      return Number.isFinite(saved) && saved >= 0 ? saved : 0;
    } catch {
      return 0;
    }
  });
  const countedCurrentPlayRef = useRef(false);
  const hasLimit = typeof playLimit === 'number' && playLimit > 0;
  const limitReached = hasLimit && playsUsed >= (playLimit as number);

  const recordPlayIfNeeded = () => {
    if (!hasLimit || countedCurrentPlayRef.current) return;
    countedCurrentPlayRef.current = true;
    setPlaysUsed((prev) => {
      const next = prev + 1;
      if (storageKey) {
        try {
          localStorage.setItem(storageKey, String(next));
        } catch {
          /* ignore */
        }
      }
      return next;
    });
  };

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [src, playbackRate]);

  const togglePlay = () => {
    if (!audioRef.current) return;
    if (isPlaying) {
      audioRef.current.pause();
      setIsPlaying(false);
    } else {
      if (limitReached) return;
      audioRef.current
        .play()
        .then(() => {
          recordPlayIfNeeded();
          setIsPlaying(true);
        })
        .catch(() => setIsPlaying(false));
    }
  };

  const handleTimeUpdate = () => {
    if (audioRef.current) {
      setCurrentTime(audioRef.current.currentTime);
    }
  };

  const handleLoadedMetadata = () => {
    if (audioRef.current) {
      setDuration(audioRef.current.duration || 0);
    }
  };

  const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = Number(e.target.value);
    setCurrentTime(val);
    if (audioRef.current) {
      audioRef.current.currentTime = val;
    }
  };

  const cycleSpeed = () => {
    const speeds = [1, 1.25, 1.5];
    const nextIdx = (speeds.indexOf(playbackRate) + 1) % speeds.length;
    const nextSpeed = speeds[nextIdx];
    setPlaybackRate(nextSpeed);
    if (audioRef.current) {
      audioRef.current.playbackRate = nextSpeed;
    }
  };

  const toggleMute = () => {
    if (!audioRef.current) return;
    const next = !isMuted;
    audioRef.current.muted = next;
    setIsMuted(next);
  };

  const restartAudio = () => {
    if (!audioRef.current || limitReached) return;
    countedCurrentPlayRef.current = false;
    audioRef.current.currentTime = 0;
    setCurrentTime(0);
    audioRef.current.play().then(() => {
      recordPlayIfNeeded();
      setIsPlaying(true);
    }).catch(() => {});
  };

  return (
    <div
      className="audio-player-bar-container"
      style={{
        margin: '12px 0 16px',
        padding: '12px 16px',
        borderRadius: 14,
        background: 'linear-gradient(135deg, rgba(30, 41, 59, 0.95), rgba(15, 23, 42, 0.98))',
        border: '1px solid rgba(59, 130, 246, 0.35)',
        boxShadow: '0 8px 24px rgba(0, 0, 0, 0.3)',
        color: '#f8fafc',
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
      }}
    >
      <audio
        ref={audioRef}
        onLoadStart={() => {
          setIsPlaying(false);
          setCurrentTime(0);
          setDuration(0);
        }}
        src={src}
        preload="metadata"
        onTimeUpdate={handleTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        onEnded={() => {
          setIsPlaying(false);
          countedCurrentPlayRef.current = false;
        }}
      />

      {/* Top Header info */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              width: 36,
              height: 36,
              borderRadius: 10,
              background: 'rgba(59, 130, 246, 0.2)',
              border: '1px solid rgba(59, 130, 246, 0.4)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#60a5fa',
            }}
          >
            <Headphones size={20} className={isPlaying ? 'animate-pulse' : ''} />
          </div>
          <div>
            <div style={{ fontSize: '0.88rem', fontWeight: 700, color: '#f1f5f9', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span>{title || 'IELTS Listening Audio Track'}</span>
              {hasLimit && (
                <span
                  style={{
                    fontSize: '0.72rem',
                    fontWeight: 800,
                    padding: '2px 8px',
                    borderRadius: 999,
                    background: limitReached ? 'rgba(239, 68, 68, 0.22)' : 'rgba(59, 130, 246, 0.2)',
                    border: `1px solid ${limitReached ? 'rgba(248, 113, 113, 0.45)' : 'rgba(96, 165, 250, 0.4)'}`,
                    color: limitReached ? '#fca5a5' : '#93c5fd',
                  }}
                >
                  {playsUsed}/{playLimit}
                </span>
              )}
            </div>
            {sectionName && (
              <div style={{ fontSize: '0.74rem', color: '#94a3b8' }}>
                Bo'lim: <span style={{ color: '#60a5fa', fontWeight: 600 }}>{sectionName}</span>
              </div>
            )}
          </div>
        </div>

        {/* Speed & Mute & Restart controls */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <button
            type="button"
            onClick={restartAudio}
            disabled={limitReached}
            title="Boshidan o'ynatish"
            style={{
              background: 'rgba(255, 255, 255, 0.06)',
              border: '1px solid rgba(255, 255, 255, 0.12)',
              borderRadius: 8,
              padding: '6px 10px',
              color: '#94a3b8',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              fontSize: '0.76rem',
              fontWeight: 600,
            }}
          >
            <RotateCcw size={13} />
          </button>

          <button
            type="button"
            onClick={cycleSpeed}
            title="Ijro tezligi"
            style={{
              background: playbackRate > 1 ? 'rgba(59, 130, 246, 0.2)' : 'rgba(255, 255, 255, 0.06)',
              border: `1px solid ${playbackRate > 1 ? 'rgba(59, 130, 246, 0.5)' : 'rgba(255, 255, 255, 0.12)'}`,
              borderRadius: 8,
              padding: '6px 10px',
              color: playbackRate > 1 ? '#60a5fa' : '#94a3b8',
              cursor: 'pointer',
              fontSize: '0.76rem',
              fontWeight: 700,
            }}
          >
            {playbackRate}x
          </button>

          <button
            type="button"
            onClick={toggleMute}
            title={isMuted ? "Ovozni yoqish" : "Ovozni o'chirish"}
            style={{
              background: 'rgba(255, 255, 255, 0.06)',
              border: '1px solid rgba(255, 255, 255, 0.12)',
              borderRadius: 8,
              padding: '6px 10px',
              color: isMuted ? '#f87171' : '#94a3b8',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
            }}
          >
            {isMuted ? <VolumeX size={15} /> : <Volume2 size={15} />}
          </button>
        </div>
      </div>

      {/* Main playback control bar */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <button
          type="button"
          onClick={togglePlay}
          disabled={!isPlaying && limitReached}
          style={{
            width: 44,
            height: 44,
            borderRadius: '50%',
            background: limitReached && !isPlaying ? '#475569' : isPlaying ? '#2563eb' : '#3b82f6',
            border: 'none',
            color: '#fff',
            cursor: limitReached && !isPlaying ? 'not-allowed' : 'pointer',
            opacity: limitReached && !isPlaying ? 0.65 : 1,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            flexShrink: 0,
            boxShadow: '0 4px 12px rgba(37, 99, 235, 0.4)',
            transition: 'transform 0.1s ease',
          }}
          aria-label={isPlaying ? 'Pause' : 'Play'}
        >
          {isPlaying ? <Pause size={20} fill="#fff" /> : <Play size={20} fill="#fff" style={{ marginLeft: 2 }} />}
        </button>

        <span style={{ fontSize: '0.8rem', color: '#94a3b8', minWidth: 42, fontVariantNumeric: 'tabular-nums' }}>
          {formatAudioTime(currentTime)}
        </span>

        <input
          type="range"
          min={0}
          max={duration || 100}
          value={currentTime}
          onChange={handleSeek}
          style={{
            flex: 1,
            height: 6,
            borderRadius: 3,
            accentColor: '#3b82f6',
            cursor: 'pointer',
          }}
        />

        <span style={{ fontSize: '0.8rem', color: '#94a3b8', minWidth: 42, fontVariantNumeric: 'tabular-nums' }}>
          {formatAudioTime(duration)}
        </span>
      </div>
    </div>
  );
}
