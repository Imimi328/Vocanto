# Publishing an update

1. Change the code in `app`.
2. Put a higher number in `app/VERSION`, for example `1.2.1`.
3. Add a section with the same number at the top of `CHANGELOG.md`: `## 1.2.1`.
4. Commit and push to `main`.

GitHub then runs the tests and publishes the release (see the **Actions** tab). Installed copies check once a day, install
it by themselves and restart when nobody has dictated for five minutes. If the new version does not start, the old one
comes back.

A push that does not change `app/VERSION` publishes nothing, so work in progress is safe to push.

## When the models or libraries change

Updates only replace the `app` folder. If a version needs new models or libraries:

1. Raise the number in `app/RUNTIME` as well. Older copies then do not install the update by themselves.
2. Run `installer/build-files/pack.py`, then `ISCC /DSplit installer\build-files\setup.iss` with Inno Setup 7.
3. Add the three files from `installer/github` to the release, and change the links in `README.md`.
