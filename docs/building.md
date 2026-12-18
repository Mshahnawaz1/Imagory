# Building Imagory

Install [uv](https://docs.astral.sh/uv/) and Git. Use a checkout of the desired
release tag. Run the commands from the repository root on the target OS.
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
