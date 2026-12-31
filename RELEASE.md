# Windows release guide

## Build and publish an optional installer

Use the contents of the source ZIP as the repository root. Ensure the hidden .github/workflows/build-exe.yml file is included. Keep dist, local settings, API keys and model files out of Git. Attach the EXE and its matching .sha256 as **release assets**. They are too large for ordinary Git uploads.

1. On a clean Windows x64 PC, check the checksum, install, launch and follow TEST-NOTES.txt for a microphone and Gemini check with your own key. Quit before uninstalling.
2. On GitHub, open Releases → Draft a new release. Select the commit containing this version and create the tag v4.3.0 if it is available. Do not reuse an existing published tag.
3. Use the title **Desktop AI Pet v4.3.0** and copy RELEASE-NOTES-v4.3.0.md into the description. Attach both files, then review and publish. For the automatic route below, use the draft produced by Actions instead of creating a second release.

## Build with GitHub Actions

A manual run of **DesktopPetAI Windows release** creates a downloadable setup-candidate artifact. Check that the Windows job is green before using it. For a draft release, push a new tag matching src.__version__ (v4.3.0). GitHub builds the x64 installer, verifies the checksum, runs silent installation, checks both Windows file versions, runs the installed app's offline smoke test, checks uninstall, then runs the Python test suite. The release job creates a draft with the installer, its checksum and the versioned release notes. Publishing requires review on GitHub.

The artifact is unsigned. If you sign it using your own trusted code-signing certificate, recompute the checksum for the signed file. Keep checksums paired with the exact build that generated them.

## Build locally

Start with a clean checkout, Python 3.11, uv, curl, MinGW-w64 x86-64 POSIX and NSIS 3.11 on Debian 13. Run `python build/windows.py` from the project root. The script checks the embedded CPython 3.11.9 download, installs the Windows wheels pinned in build/windows.lock into dist/site and builds the launcher and installer. It includes Qt Essentials and the native audio libraries. For a new release, review dependency updates, adjust src/__init__.py, and add versioned release notes. The legacy Inno script is not part of this build.

On Windows PowerShell, compare the first field of the checksum file with the result of
`Get-FileHash .\DesktopPetAI-v4.3.0-Setup-x64.exe -Algorithm SHA256`.

A successful offline smoke test checks the Qt image plugin, native voice processors, audio filter, PortAudio loading and a local OCR scan of a generated test image. It cannot verify hardware or Gemini responses. Run the installed app manually to test these.
