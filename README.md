# Vocanto

**Talk instead of typing, in any Windows program.** Press Win+H and speak. It runs entirely on your PC: no account, no
internet, and no audio is ever saved.

![The Vocanto popup](docs/popup.png)

- **English and Hinglish.** Hindi and mixed speech are written in Roman letters, the way people type it.
- **Corrects itself as you go.** At each pause, grammar and punctuation are fixed. "Monday… no wait, Tuesday" becomes
  "Tuesday".
- **Knows your words.** Add names and brands, and teach it the ones it mishears.
- **Copes with background sound.** It filters out what your speakers play and turns them down a little while you talk.
- **Light on the graphics card.** About 2 GB while you dictate, and most of it is released when you stop.

## Install

The first public installer is being prepared. It will be on the **Releases** page, with everything included.

Windows may say "Windows protected your PC", because the installer is not signed with a paid certificate. Choose
**More info**, then **Run anyway**.

| | |
|---|---|
| Windows | 10 or 11, 64-bit |
| Memory | 8 GB or more |
| Disk | About 5 GB |
| Graphics card | Recommended: NVIDIA with 4 GB or more. Without one, text appears a few seconds after each pause |

## Use

1. Click where the text should go.
2. Press **Win+H** and talk.
3. Tap **Shift** to finish.

Right-click the microphone icon near the clock for the language, the microphone, **My words** and other settings. The
button in the popup also switches the language.

Once you type, click or change window, the app stops revising what it wrote, so it never overwrites your own edits.
While it is running, Win+H opens it instead of the Windows dictation. Quit it to get the Windows one back.

## Privacy

Speech is processed in memory and never written to disk. The log holds only times and character counts, never text.
Your words and settings stay in `settings.json` in the install folder.

## How it works

1. [Silero VAD](https://github.com/snakers4/silero-vad) finds the speech in the microphone signal.
2. Two speech models listen, one for Hinglish and one for general speech. Where they agree on English, the general
   one is used.
3. `app/vocab.py` matches what was heard with your own words by sound, allowing for accents.
4. A small language model on the processor cleans up the message. `app/polish.py` rejects its answer if it strays from
   what was said.
5. `app/typer.py` types the result and goes back to correct it.

## Change the code

The models and libraries are too big for Git, so start from an installed copy:

1. Install the app, then quit it from the tray icon.
2. Replace the `app` folder in `%LOCALAPPDATA%\Programs\Vocanto` with the one from this repository.
3. Start the app again.

`requirements.txt` lists the library versions. `installer/build-files` has the scripts that make the installer
(Inno Setup 7).

## Credits

| Part | Made by | Licence |
|---|---|---|
| [Whisper-Hindi2Hinglish-Apex](https://huggingface.co/Oriserve/Whisper-Hindi2Hinglish-Apex) | Oriserve | Apache 2.0 |
| [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | OpenAI | MIT |
| [Utter dictation cleanup](https://huggingface.co/hpal007/utter-dictation-cleanup-GGUF), based on Qwen3 1.7B | hpal007 | Apache 2.0 |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [llama.cpp](https://github.com/ggml-org/llama.cpp) | their authors | MIT |

The full list is in [LICENSES.txt](installer/build-files/LICENSES.txt).

Made by Emogi.
