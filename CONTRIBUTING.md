# Contributing

Bug reports, ideas and pull requests are welcome.

## Report a problem

Open an issue and say:

- what you said and what Vocanto wrote
- the language setting (Auto, English or Hinglish) and whether something was playing
- your Windows version and graphics card

The log is `vocanto.log` in the install folder. It has no text of what you said, only times and character counts. Do not
attach `settings.json`: it has your personal words.

## Change the code

1. Install Vocanto and quit it from the tray icon.
2. Fork and clone this repository.
3. Replace the `app` folder of the installed copy with your changed one, and start it again.
4. Run the tests from the repository folder with the Python of the installed copy:

   ```powershell
   & "$env:LOCALAPPDATA\Programs\Vocanto\runtime\python\python.exe" -m unittest discover tests
   ```

   Three of the tests need the speech models and are skipped in a plain clone.
5. Open a pull request that says what changes for the user.

## Good places to start

- Hinglish spellings: `app/hinglish.py`
- How words are matched by sound, for other accents: `app/vocab.py`
- Small text tests: `tests/test_text.py`

## Please keep

- Everything offline. No audio and no text may be saved or sent.
- The memory of the graphics card free for other programs. New models should run on the processor or be very small.
