"""Офлайн-тести ukr-voice: розмітка, запити до Gemini, сценарії, пресети. Мережа й моделі не потрібні."""
import argparse
import json
import os
import tempfile
import unittest
import wave

from _paths import add_script_path

add_script_path('ukr-voice')
import gemini_tts as G  # noqa: E402
import markup as M  # noqa: E402
import subtitles as SUBS  # noqa: E402
import ukr_voice as V  # noqa: E402


class MarkupTest(unittest.TestCase):
    def test_emotions_split_parts(self):
        parts = M.to_gemini('(обурено) Не собак! / (радісно) *Котів*!')
        self.assertEqual(len(parts), 2)
        self.assertIn('indignant', parts[0][1][0])
        self.assertIn('[short pause]', parts[0][0])
        self.assertEqual(parts[1][0], 'Котів!')
        self.assertTrue(any('«Котів»' in s for s in parts[1][1]))

    def test_pauses_and_stress(self):
        (text, _), = M.to_gemini('Замок /// за+мок [0.2] кінець')
        self.assertIn('[long pause]', text)
        self.assertIn('за́мок', text)
        self.assertIn('[pause]', text)

    def test_unknown_parentheses_stay(self):
        (text, style), = M.to_gemini('Деталі (див. нижче) тут')
        self.assertEqual(text, 'Деталі (див. нижче) тут')
        self.assertEqual(style, [])

    def test_spans(self):
        parts = M.to_gemini('Звичайно {тихо повільно: таємниця} кінець')
        self.assertEqual([p[0] for p in parts], ['Звичайно', 'таємниця', 'кінець'])
        self.assertEqual(parts[1][1], ['quietly', 'slower pace'])

    def test_plain(self):
        self.assertEqual(M.plain('(радісно) Ого~! / *Дуже* за+мок {швидко: так}'), 'Ого! Дуже замок так')

    def test_lexicon(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'lex.json')
        json.dump({'Ніко': 'Ніко+'}, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertEqual(M.apply_lexicon('Привіт, Ніко! Ніко+ вже тут.', p), 'Привіт, Ніко+! Ніко+ вже тут.')

    def test_split_sentences(self):
        text = 'Речення номер один. ' * 50
        chunks = M.split_sentences(text.strip(), 200)
        self.assertTrue(all(len(c) <= 200 for c in chunks))
        self.assertEqual(' '.join(chunks), text.strip())


class GeminiBodyTest(unittest.TestCase):
    def test_single_voice_modern(self):
        b = G.build_body([{'text': 'Привіт', 'style': ['joyful']}], 'Kore', 'gemini-3.8-flash-tts', 'warm')
        part = b['contents'][0]['parts'][0]
        self.assertEqual(part['text'], 'Привіт')
        self.assertEqual(part['speechMetadata']['style'], 'warm; joyful')
        self.assertEqual(b['generationConfig']['speechConfig']['voiceConfig']['prebuiltVoiceConfig']['voiceName'], 'Kore')

    def test_multi_speaker(self):
        b = G.build_body([{'text': 'А', 'speaker': 'Оля'}, {'text': 'Б', 'speaker': 'Тарас'}],
                         {'Оля': 'Zephyr', 'Тарас': 'Charon'}, 'gemini-3.8-flash-tts')
        cfg = b['generationConfig']['speechConfig']['multiSpeakerVoiceConfig']['speakerVoiceConfigs']
        self.assertEqual([c['speaker'] for c in cfg], ['Оля', 'Тарас'])
        self.assertEqual(b['contents'][0]['parts'][1]['speechMetadata']['speaker'], 'Тарас')

    def test_legacy_model_style_prefix(self):
        b = G.build_body([{'text': 'Привіт', 'style': ['calm']}], 'Kore', 'gemini-2.5-flash-preview-tts')
        self.assertTrue(b['contents'][0]['parts'][0]['text'].startswith('Read in this manner (calm)'))

    def test_pcm_to_wav(self):
        wav = G.pcm_to_wav(b'\x00\x00' * 2400)
        p = os.path.join(tempfile.mkdtemp(), 'a.wav')
        open(p, 'wb').write(wav)
        with wave.open(p) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getnframes()), (24000, 1, 2400))

    def test_aliases(self):
        self.assertEqual(G.resolve_model('lite'), 'gemini-3.8-flash-lite-tts')


class SubtitlesTest(unittest.TestCase):
    def test_align_keeps_original_text(self):
        words = SUBS.words_from([('', 'Лінтер знайшов «на протязі» й «настройки».')])
        heard = [(0.0, 0.5, 'Лінтр'), (0.5, 1.0, 'знайшов,'), (1.0, 1.2, 'на'), (1.2, 1.6, 'протязі'),
                 (1.6, 1.7, 'є'), (1.7, 2.4, 'настройки.')]
        SUBS.align(words, heard)
        self.assertTrue(all(w.start >= 0 and w.end >= w.start for w in words))
        self.assertEqual(words[1].start, 0.5)
        cues = SUBS.build_cues(words)
        self.assertEqual(cues[0].text, 'Лінтер знайшов «на протязі» й «настройки».')

    def test_speakers_split_cues_and_formats(self):
        words = SUBS.words_from([('Оля', 'Привіт!'), ('Тарас', 'Вітаю.')])
        SUBS.proportional(words, 2.0)
        cues = SUBS.build_cues(words)
        self.assertEqual([c.speaker for c in cues], ['Оля', 'Тарас'])
        vtt = SUBS.to_vtt(cues, speakers=True)
        self.assertTrue(vtt.startswith('WEBVTT'))
        self.assertIn('<v Тарас>Вітаю.', vtt)
        srt = SUBS.to_srt(cues, speakers=True)
        self.assertIn('00:00:00,000 --> ', srt)
        self.assertIn('Оля: Привіт!', srt)

    def test_long_text_wraps_and_splits(self):
        words = SUBS.words_from([('', 'Це дуже довге речення для перевірки того, як субтитри переносяться на '
                                      'другий рядок і діляться на кілька титрів, коли тексту забагато.')])
        SUBS.proportional(words, 9.0)
        cues = SUBS.build_cues(words)
        self.assertGreater(len(cues), 1)
        for c in cues:
            self.assertTrue(all(len(line) <= 42 for line in c.text.split('\n')), c.text)
            self.assertLessEqual(c.end - c.start, 6.0 + 1e-6)


class CliHelpersTest(unittest.TestCase):
    def test_dialog_parse(self):
        p = os.path.join(tempfile.mkdtemp(), 's.txt')
        open(p, 'w', encoding='utf-8').write('# коментар\nОля: Привіт!\nТарас: Вітаю.\nпродовження репліки\n')
        self.assertEqual(V.parse_dialog(p), [('Оля', 'Привіт!'), ('Тарас', 'Вітаю. продовження репліки')])

    def test_auto_cast_gemini(self):
        cast = V.auto_cast(['Оля', 'Тарас', 'Микола', 'Ірина'], 'gemini')
        self.assertEqual(len(set(cast.values())), 4)
        female = {v['name'] for v in V.gemini_voices() if v['gender'] == 'f'}
        self.assertIn(cast['Оля'], female)
        self.assertNotIn(cast['Микола'], female)

    def test_presets_cover_both_engines(self):
        for name, p in json.load(open(os.path.join(V.SKILL, 'assets', 'presets.json'), encoding='utf-8')).items():
            self.assertIn('gemini', p, name)
            self.assertIn('holos', p, name)
            self.assertTrue(V.is_gemini_voice(p['gemini']['voice']), name)

    def test_concat_wavs(self):
        d = tempfile.mkdtemp()
        a, out = G.pcm_to_wav(b'\x01\x00' * 240), os.path.join(d, 'o.wav')
        V.concat_wavs([a, a], out, gap=0.01)
        with wave.open(out) as w:
            self.assertEqual(w.getnframes(), 240 * 2 + 240)


class LibraryTest(unittest.TestCase):
    """Бібліотека голосів для клонів OmniVoice: проби, затвердження, пресети, вибір рушія."""

    def setUp(self):
        self.old = (V.LIBRARY, V.PRESETS, V.omni_installed, G.find_key)
        V.LIBRARY = tempfile.mkdtemp()
        V.PRESETS = os.path.join(V.LIBRARY, 'немає.json')

    def tearDown(self):
        V.LIBRARY, V.PRESETS, V.omni_installed, G.find_key = self.old

    def take(self, vid, delivery='основна', n=1, match=0.98, source=None):
        d = os.path.join(V.LIBRARY, vid, 'takes')
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, f'{delivery}-{n}.wav'), 'wb').write(G.pcm_to_wav(b'\x00\x00' * 2400))
        json.dump({'text': 'Тебе вже нема в полотні.', 'match': match,
                   'source': source or {'engine': 'gemini', 'voice': 'Rasalgethi', 'style': 'old, hoarse'}},
                  open(os.path.join(d, f'{delivery}-{n}.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        V.save_voice(vid, V.load_voice(vid) or {'id': vid, 'kind': 'synthetic', 'deliveries': {}})

    def approve(self, vid, delivery=None, force=False):
        V.cmd_approve(argparse.Namespace(id=vid, delivery=delivery, take=None, force=force))

    def test_approve_makes_presets_for_each_delivery(self):
        self.take('нестор')
        self.take('нестор', 'сумно')
        self.approve('нестор')
        self.approve('нестор', 'сумно')
        p = V.library_presets()
        self.assertEqual(set(p), {'нестор', 'нестор/сумно'})
        self.assertTrue(os.path.exists(p['нестор']['omnivoice']['ref']))
        self.assertEqual(p['нестор']['omnivoice']['ref_text'], 'Тебе вже нема в полотні.')
        self.assertEqual(p['нестор/сумно']['gemini']['voice'], 'Rasalgethi')

    def test_low_whisper_match_is_refused(self):
        self.take('нестор', match=0.8)
        with self.assertRaises(SystemExit):
            self.approve('нестор')
        self.approve('нестор', force=True)
        self.assertIn('нестор', V.library_presets())

    def test_person_recording_needs_consent(self):
        rec = os.path.join(V.LIBRARY, 'rec.wav')
        open(rec, 'wb').write(G.pcm_to_wav(b'\x00\x00' * 2400))
        a = argparse.Namespace(id='я', delivery=None, file=rec, consent=None, synthetic=None, voice=None,
                               style=None, name=None, gender=None, model=None, no_cache=False, text='Привіт')
        with self.assertRaises(SystemExit):
            V.cmd_clone(a)
        self.assertFalse(os.path.exists(os.path.join(V.LIBRARY, 'я')))

    def test_voice_name_is_a_folder_name(self):
        for bad in ('../x', 'a/b', ''):
            with self.assertRaises(SystemExit):
                V.voice_dir(bad)
        self.assertTrue(V.voice_dir('нестор-2').endswith('нестор-2'))

    def test_engine_and_params_for_library_voice(self):
        self.take('нестор')
        self.approve('нестор')
        G.find_key = lambda: ('key', 'test')
        V.omni_installed = lambda: True
        self.assertEqual(V.pick_engine('auto', {'voice': 'нестор'}), 'omnivoice')
        r = V.resolve({'voice': 'нестор', 'speed': 0.95, 'steps': 16}, 'omnivoice')
        self.assertEqual((r['voice'], r['speed'], r['steps']), ('нестор', 0.95, 16))
        V.omni_installed = lambda: False                  # клону нема на чому запустити — тим самим голосом Gemini
        self.assertEqual(V.pick_engine('auto', {'voice': 'нестор'}), 'gemini')
        self.assertEqual(V.resolve({'voice': 'нестор'}, 'gemini')['voice'], 'Rasalgethi')

    def test_pause_segments(self):
        # «/ // ///» стають розділовими знаками (окремий прохід моделі дорогий), ріже лише точна пауза [0.5]
        self.assertEqual(M.pause_segments('(сумно) Там *троє*. / Теплі. // [0.5] Одна.'),
                         [('Там троє. Теплі.', 0.5), ('Одна.', 0.0)])
        self.assertEqual(M.pause_segments('Грай, старий / Я почекаю /// Іди // далі'),
                         [('Грай, старий, Я почекаю… Іди… далі', 0.0)])
        # наголос: OmniVoice слухається знака U+0301 (сліпий тест: «то́рбі» 2/2, без знака 0/2)
        self.assertEqual(M.pause_segments('У то+рбі / *кі+нчик*', stress=True), [('У то\u0301рбі, кі\u0301нчик', 0.0)])
        self.assertEqual(M.pause_segments('У то+рбі'), [('У торбі', 0.0)])


if __name__ == '__main__':
    unittest.main()
