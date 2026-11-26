// Kamera-Scanner für QR-Etiketten (und, wo der Browser es kann, Hersteller-Barcodes).
//
// Bevorzugt die eingebaute Barcode-Erkennung des Browsers (Chrome/Edge auf Android und
// Desktop: QR und Strichcodes). Wo es sie nicht gibt (iPhone/iPad), übernimmt die mitgelieferte
// Bibliothek jsQR die Erkennung von QR-Codes. Es werden keine Bilder gespeichert oder übertragen.
import { useEffect, useRef, useState } from 'react';
import { Modal } from './ui';

interface DetectedCode {
  rawValue: string;
}

interface BarcodeDetectorLike {
  detect(source: HTMLVideoElement): Promise<DetectedCode[]>;
}

declare global {
  interface Window {
    BarcodeDetector?: new () => BarcodeDetectorLike;
  }
}

/** Aus dem gescannten Inhalt die Artikelnummer gewinnen: Etiketten enthalten https://…/s/<Nummer>. */
export function parseScan(text: string): string {
  const value = text.trim();
  const match = /\/s\/([^/?#]+)/.exec(value);
  if (match) {
    try {
      return decodeURIComponent(match[1]);
    } catch {
      return match[1];
    }
  }
  return value;
}

export default function Scanner({ onResult, onClose }: { onResult: (code: string) => void; onClose: () => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  // Stets die aktuelle Rückruffunktion verwenden, ohne die Kamera neu zu starten
  const resultRef = useRef(onResult);
  resultRef.current = onResult;

  useEffect(() => {
    let stopped = false;
    let stream: MediaStream | null = null;
    let timer = 0;

    async function start() {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError('Die Kamera steht hier nicht zur Verfügung. Sie funktioniert nur über eine sichere Verbindung (https).');
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 } },
          audio: false,
        });
      } catch (err) {
        const name = (err as DOMException).name;
        setError(
          name === 'NotAllowedError'
            ? 'Der Zugriff auf die Kamera wurde nicht erlaubt. Bitte in den Einstellungen des Browsers freigeben.'
            : 'Die Kamera konnte nicht gestartet werden.',
        );
        return;
      }
      const video = videoRef.current;
      if (stopped || !video) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      video.srcObject = stream;
      await video.play().catch(() => undefined);
      setReady(true);

      const detector = window.BarcodeDetector ? new window.BarcodeDetector() : null;
      const jsQR = detector ? null : (await import('jsqr')).default;
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('2d', { willReadFrequently: true });

      async function scan() {
        if (stopped || !video) {
          return;
        }
        let found: string | null = null;
        if (video.readyState >= 2 && video.videoWidth > 0) {
          try {
            if (detector) {
              found = (await detector.detect(video))[0]?.rawValue ?? null;
            } else if (jsQR && context) {
              // Verkleinert auswerten: schneller und für QR-Codes völlig ausreichend
              const scale = Math.min(1, 640 / video.videoWidth);
              canvas.width = Math.round(video.videoWidth * scale);
              canvas.height = Math.round(video.videoHeight * scale);
              context.drawImage(video, 0, 0, canvas.width, canvas.height);
              const image = context.getImageData(0, 0, canvas.width, canvas.height);
              found = jsQR(image.data, image.width, image.height)?.data || null;
            }
          } catch {
            // einzelner Fehlversuch – beim nächsten Bild erneut
          }
        }
        if (found && !stopped) {
          stopped = true;
          navigator.vibrate?.(60);
          resultRef.current(parseScan(found));
          return;
        }
        timer = window.setTimeout(scan, 160);
      }
      void scan();
    }

    void start();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  return (
    <div className="sheet">
      <Modal title="Etikett scannen" onClose={onClose}>
        {error ? (
          <div className="alert alert-error">{error}</div>
        ) : (
          <>
            <div className="scanner">
              <video ref={videoRef} playsInline muted />
              <div className="scanner-frame" aria-hidden="true" />
            </div>
            <p className="muted center-text">
              {ready ? 'QR-Code des Etiketts in den Rahmen halten.' : 'Kamera wird gestartet …'}
            </p>
          </>
        )}
      </Modal>
    </div>
  );
}
