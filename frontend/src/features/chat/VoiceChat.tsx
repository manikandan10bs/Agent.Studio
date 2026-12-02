/**
 * VoiceChat – Speech-to-text microphone input + text-to-speech output.
 *
 * Uses:
 * - Web Speech API (SpeechRecognition) for STT — works in Chrome/Edge/Safari
 * - SpeechSynthesis API for TTS — available in all modern browsers
 *
 * Falls back gracefully if Speech Recognition is not supported.
 */
import React, { useState, useRef, useCallback, useEffect } from 'react';
import { Mic, MicOff, Volume2, VolumeX, Loader2 } from 'lucide-react';

interface VoiceChatProps {
  onTranscript: (text: string) => void;
  onStateChange?: (state: 'idle' | 'listening' | 'processing') => void;
  disabled?: boolean;
  ttsEnabled?: boolean;
  textToSpeak?: string | null;        // When set, TTS will read this text
  onTtsDone?: () => void;
}

// Extend Window for SpeechRecognition
declare global {
  interface Window {
    SpeechRecognition?: any;
    webkitSpeechRecognition?: any;
  }
}

export const VoiceChat: React.FC<VoiceChatProps> = ({
  onTranscript,
  onStateChange,
  disabled = false,
  ttsEnabled = true,
  textToSpeak,
  onTtsDone,
}) => {
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [ttsOn, setTtsOn] = useState(ttsEnabled);
  const [supported, setSupported] = useState(true);
  const recognitionRef = useRef<any>(null);
  const synthRef = useRef<SpeechSynthesis | null>(null);

  // Check browser support
  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setSupported(false);
    }
    synthRef.current = window.speechSynthesis || null;
  }, []);

  // TTS — speak when textToSpeak changes
  useEffect(() => {
    if (!textToSpeak || !ttsOn || !synthRef.current) return;
    if (isSpeaking) {
      synthRef.current.cancel();
    }
    const utter = new SpeechSynthesisUtterance(textToSpeak);
    utter.rate = 1.0;
    utter.pitch = 1.0;
    utter.onstart = () => setIsSpeaking(true);
    utter.onend = () => {
      setIsSpeaking(false);
      onTtsDone?.();
    };
    utter.onerror = () => {
      setIsSpeaking(false);
      onTtsDone?.();
    };
    synthRef.current.speak(utter);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [textToSpeak]);

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      recognitionRef.current.stop();
      recognitionRef.current = null;
    }
    setIsListening(false);
    onStateChange?.('idle');
  }, [onStateChange]);

  const startListening = useCallback(() => {
    if (disabled || !supported) return;

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return;

    // Stop TTS if speaking
    if (isSpeaking && synthRef.current) {
      synthRef.current.cancel();
      setIsSpeaking(false);
    }

    const recognition = new SpeechRecognition();
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.lang = 'en-US';

    recognition.onstart = () => {
      setIsListening(true);
      onStateChange?.('listening');
    };

    recognition.onresult = (event: any) => {
      const transcript = Array.from(event.results as any[])
        .map((r: any) => r[0].transcript)
        .join('');
      if (transcript.trim()) {
        onTranscript(transcript.trim());
        onStateChange?.('processing');
      }
    };

    recognition.onerror = () => {
      setIsListening(false);
      onStateChange?.('idle');
    };

    recognition.onend = () => {
      setIsListening(false);
      onStateChange?.('idle');
      recognitionRef.current = null;
    };

    recognitionRef.current = recognition;
    recognition.start();
  }, [disabled, supported, isSpeaking, onTranscript, onStateChange]);

  const handleMicToggle = () => {
    if (isListening) {
      stopListening();
    } else {
      startListening();
    }
  };

  const handleTtsToggle = () => {
    if (isSpeaking && synthRef.current) {
      synthRef.current.cancel();
      setIsSpeaking(false);
    }
    setTtsOn(!ttsOn);
  };

  if (!supported) {
    return (
      <button
        disabled
        title="Speech recognition not supported in this browser"
        className="p-2 rounded-lg text-slate-600 cursor-not-allowed"
      >
        <MicOff className="w-4 h-4" />
      </button>
    );
  }

  return (
    <div className="flex items-center gap-1">
      {/* Microphone button */}
      <button
        onClick={handleMicToggle}
        disabled={disabled}
        title={isListening ? 'Stop listening' : 'Start voice input'}
        className={`p-2 rounded-lg transition-all duration-200 ${
          isListening
            ? 'bg-red-500/20 text-red-400 ring-1 ring-red-500/40 animate-pulse'
            : disabled
            ? 'text-slate-600 cursor-not-allowed'
            : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
        }`}
      >
        {isListening ? <Loader2 className="w-4 h-4 animate-spin" /> : <Mic className="w-4 h-4" />}
      </button>

      {/* TTS toggle button */}
      <button
        onClick={handleTtsToggle}
        title={ttsOn ? 'Disable voice responses' : 'Enable voice responses'}
        className={`p-2 rounded-lg transition-colors duration-200 ${
          isSpeaking
            ? 'text-cyan-400 animate-pulse'
            : ttsOn
            ? 'text-slate-300 hover:bg-slate-700'
            : 'text-slate-600 hover:bg-slate-700'
        }`}
      >
        {ttsOn ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
      </button>
    </div>
  );
};

export default VoiceChat;
