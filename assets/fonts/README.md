# Interface fonts bundled with Imagory

The four families offered in Settings, each under the SIL Open Font License 1.1 (see the
`OFL.txt` in each folder). The files are used unmodified. Total size of the font files:
4,451,700 bytes (4.5 MB).

Each family ships static Regular, Medium and SemiBold. Variable-only families are not bundled:
Qt ignores `QFont` weight on a variable font and draws its default instance, so stylesheet
weights would have no effect (DM Sans, Figtree, Manrope and Nunito Sans were dropped for this,
2026-12-04).

| Folder | Family (as Qt reports it) | Version | Upstream |
|---|---|---|---|
| `source-sans-3` | Source Sans 3 | 3.052R | https://github.com/adobe-fonts/source-sans/releases/tag/3.052R (`TTF-source-sans-3.052R.zip`; licence from the same tag's `LICENSE.md`) |
| `inter` | Inter | 4.1 | https://github.com/rsms/inter/releases/tag/v4.1 (`Inter-4.1.zip`, `extras/ttf/`) |
| `ibm-plex-sans` | IBM Plex Sans | 1.3.6 | https://github.com/IBM/plex/releases (`@ibm/plex-sans@1.3.6`, `ibm-plex-sans.zip`, `fonts/complete/ttf/`) |
| `noto-sans` | Noto Sans | v2.015 | https://github.com/notofonts/latin-greek-cyrillic/releases/tag/NotoSans-v2.015 (`NotoSans-v2.015.zip`, `NotoSans/unhinted/ttf/`) |

## Files

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `source-sans-3/SourceSans3-Regular.ttf` | 431196 | `4644c81b86ec9caaa76b634889968ed3c4f4f52f054855933acc7c2b21e53b0f` |
| `source-sans-3/SourceSans3-Medium.ttf` | 424748 | `a7af35c1cab5dd0b29d742f86f2edfdf83fa7ec213643e765c5c51a2dc24edbc` |
| `source-sans-3/SourceSans3-Semibold.ttf` | 425904 | `a3f4f8dcf343a8f24dc61951de93f3ba1558b15cd250ba24af8a40e957081b7d` |
| `inter/Inter-Regular.ttf` | 411640 | `40d692fce188e4471e2b3cba937be967878f631ad3ebbbdcd587687c7ebe0c82` |
| `inter/Inter-Medium.ttf` | 417300 | `97ad806f526e41546d46365bb3a393145f75b7b1568913db74549ad8b8dba872` |
| `inter/Inter-SemiBold.ttf` | 419744 | `78a843fade9d4612a5567302fb595b56976eb5fcebf4fea5a5912d638bafcde3` |
| `ibm-plex-sans/IBMPlexSans-Regular.ttf` | 207768 | `b47ebd72b5ce53b60f909033ff84d6fc12358cc147e2981f8c321ad3f36246b6` |
| `ibm-plex-sans/IBMPlexSans-Medium.ttf` | 209592 | `a494d5a69fa094f7071a9ffbc98e86c85337d1a29f3fc1ff7c2e1c46161ddf27` |
| `ibm-plex-sans/IBMPlexSans-SemiBold.ttf` | 209768 | `c51119b25f4a296da2b66edf3201b9aa1735091ed7efc1fca0313346f3851a4d` |
| `noto-sans/NotoSans-Regular.ttf` | 431364 | `f3961a9cde016d41a4879aecda1474d3a36d6bf54fa0e4643de029cc2248b0e8` |
| `noto-sans/NotoSans-Medium.ttf` | 431176 | `220e74546aee1b9a17cd50025dd917a064d0224e653f562287446c2328e4160b` |
| `noto-sans/NotoSans-SemiBold.ttf` | 431500 | `a7af8d4a11e8e49fea9a19786a6469210b512cd4061413e8036bdd2425722795` |
