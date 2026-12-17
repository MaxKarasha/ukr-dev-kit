"""Рушій клонування OmniVoice — запускається ЛИШЕ інтерпретатором його оточення (ukr_voice.py setup omnivoice).

OmniVoice — модель k2-fsa (код Apache 2.0, ваги CC-BY-NC 4.0 — лише некомерційне використання):
https://github.com/k2-fsa/OmniVoice. Озвучує текст голосом з короткого еталона (3–10 с) і його точного тексту.

Модель живе тільки під час виконання: завантажилась → озвучила всі завдання → процес завершився.

    omnivoice_engine.py batch jobs.json    # [{"text", "ref", "ref_text", "out", "speed"?, "steps"?}]

Розмітка ukr-voice: «/ // ///» стають розділовими знаками, [0.6] — тишею; ручний наголос «за+мок» і словник
вимови — знаком наголосу U+0301, його модель слухається. Решта знімається: емоцію й манеру модель бере
з еталона, тому для іншої подачі потрібен інший еталон.
"""
import hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import markup as M  # noqa: E402

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402

REPO = 'k2-fsa/OmniVoice'
REV = os.environ.get('UKR_VOICE_OMNI_REVISION') or None
CACHE = os.environ.get('UKR_VOICE_CACHE', os.path.expanduser('~/.cache/ukr-voice'))
SR = 24000
_model = None


def device():
    want = os.environ.get('UKR_VOICE_DEVICE')
    if want:
        return want
    if torch.cuda.is_available():
        return 'cuda:0'
    if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available():
        return 'mps'
    return 'cpu'


def model():
    global _model
    if _model is None:
        from huggingface_hub import snapshot_download
        from omnivoice import OmniVoice
        path = snapshot_download(REPO, revision=REV)
        _model = OmniVoice.from_pretrained(path, device_map=device(), dtype=torch.float32)
    return _model


def prompt(ref, ref_text):
    """Еталон → VoiceClonePrompt; кешується за вмістом аудіо й текстом (повторний запуск не кодує заново)."""
    from omnivoice import VoiceClonePrompt
    h = hashlib.sha1(open(ref, 'rb').read() + ref_text.encode('utf-8')).hexdigest()[:16]
    path = os.path.join(CACHE, 'omnivoice', f'{h}.pt')
    if os.path.exists(path):
        return VoiceClonePrompt.load(path)
    p = model().create_voice_clone_prompt(ref_audio=ref, ref_text=ref_text)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    p.save(path)
    return p


def say(text, ref, ref_text, speed=1.0, steps=32):
    m, p = model(), prompt(ref, ref_text)
    wavs = []
    for chunk, pause in M.pause_segments(text, stress=True):
        for piece in M.split_sentences(chunk, 400):
            a = m.generate(text=piece, language='uk', voice_clone_prompt=p, speed=float(speed or 1.0),
                           num_step=int(steps or 32))[0]
            wavs.append(np.asarray(a, np.float32))
        if pause:
            wavs.append(np.zeros(int(pause * SR), np.float32))
    x = np.concatenate(wavs) if wavs else np.zeros(SR // 4, np.float32)
    return (x / (np.abs(x).max() or 1) * .9).astype(np.float32)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'check':
        model()
        print(f'ok {device()}')
    elif cmd == 'batch':
        jobs = json.load(open(sys.argv[2], encoding='utf-8'))
        for j in jobs:
            os.makedirs(os.path.dirname(os.path.abspath(j['out'])), exist_ok=True)
            sf.write(j['out'], say(j['text'], j['ref'], j['ref_text'], j.get('speed', 1.0), j.get('steps', 32)), SR)
            print('ok', j['out'], flush=True)
    else:
        raise SystemExit(__doc__)
