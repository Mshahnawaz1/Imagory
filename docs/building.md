# Building Imagory

Install [uv](https://docs.astral.sh/uv/) and Git. Use a checkout of the desired
revision. Run the build commands from the repository root on the target OS.
Use Windows PowerShell for a Windows executable. WSL builds a Linux binary.

## Desktop build

```sh
uv sync --locked
uv run --no-sync pyinstaller --noconfirm --clean imagory.spec
```

Windows writes `dist/Imagory-<version>.exe`. Linux writes `dist/Imagory-<version>`.
For Linux distribution, build on the Ubuntu version in the
[Linux workflow](../.github/workflows/linux-build.yml). Its Qt runtime step lists
the packages to install if the app reports missing shared libraries.

## macOS

You can build the desktop app for personal use on macOS 14 Sonoma or newer.
The build targets the architecture of your Python installation. On Apple
Silicon, use a Terminal running natively so uv installs arm64 Python.

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the
Xcode Command Line Tools. If you need the tools, run `xcode-select --install`
and wait for installation to finish. Then run these commands in Terminal.

```sh
git clone https://github.com/Mshahnawaz1/Imagory.git
cd Imagory
uv sync --locked
uv run --no-sync pyinstaller --noconfirm --clean imagory.spec
open dist/Imagory.app
```

uv installs Python 3.12 if needed. After building, you can also open
`dist/Imagory.app` from Finder or move it into Applications. The first launch
asks where to store your library. To update, run `git pull` and repeat the
sync and build commands.

To move focus between buttons with Tab, turn on **Keyboard navigation** in
macOS **System Settings › Keyboard**. Use **Command+R** to rescan all sources.

This is an experimental source build for personal use. The optional face
recognition extension currently has builds for Windows and Linux. The
[macOS workflow](../.github/workflows/macos-build.yml) runs the desktop test
suite, builds the app and checks that it starts on Apple Silicon and Intel
macOS 15 runners.

## Test a build

Set `IMAGORY_LIBRARY` to a scratch directory before starting the executable.
In PowerShell use `$env:IMAGORY_LIBRARY = "$PWD\.dev-library"`. In Bash use
`export IMAGORY_LIBRARY="$PWD/.dev-library"`. Open a folder of generated photos
and verify that the grid and viewer load. See [test data instructions](../CONTRIBUTING.md#setup).

## Release artifacts

The Windows and Linux build workflows run on pushes to main and release branches.
They launch the packaged app with Qt offscreen and check that it stays up for eight
seconds. The [faces workflow](../.github/workflows/faces-build.yml) separately tests
installation and detection using a generated image.

Download each build artifact into its own folder and extract the outer GitHub ZIP.
Keep the enclosed Linux tarball or faces archive intact. In that folder run
`sha256sum --check SHA256SUMS` using Linux or Git Bash. In PowerShell compare
`Get-FileHash -Algorithm SHA256 .\Imagory-<version>.exe` against the published digest,
substituting the actual filename. Publish the verified files and their checksum
lines together in the release notes.
