# Vendored companions

Base upstream https://github.com/lfnovo/open-notebook.git, branch `main`, commit `ef2ef536f0a22af363c03429333af699f0e643ca`.

All five companions match the versions in the upstream uv.lock. Each repository passed `git lfs pull`, `git lfs checkout`, and `git lfs fsck` before its Git metadata was removed. None contains Git LFS objects. Upstream legal files are preserved verbatim.

| Directory | Upstream URL | Tag | Commit | License |
|---|---|---|---|---|
| esperanto | https://github.com/lfnovo/esperanto.git | v2.28.0 | df27be2a78f6e43dd3b89d5d70a9317381298f7c | MIT (see esperanto/LICENSE) |
| surreal-commands | https://github.com/lfnovo/surreal-commands.git | v1.3.1 | 2abbdd7f4581b9f3514669721cb949f536cc2a87 | MIT (see surreal-commands/LICENSE) |
| ai-prompter | https://github.com/lfnovo/ai-prompter.git | v0.4.0 | 7e0cbaf004f4a5f6ba5080ed2bb3acf89dee6fe4 | MIT (see ai-prompter/LICENSE) |
| content-core | https://github.com/lfnovo/content-core.git | v2.3.0 | dbeb9b72f55c9dcf919a8f194652d929771d1dfa | MIT (see content-core/LICENSE) |
| podcast-creator | https://github.com/lfnovo/podcast-creator.git | v0.13.1 | 592e63587b5ead66ff223f8408166b3d196d7271 | MIT (see podcast-creator/LICENSE) |

## Dependency and payload audit

All six dependency manifests and lockfiles were inspected. No direct Git URL dependency or additional lfnovo package was found. Registry packages continue to resolve from PyPI and npm. All five companion distributions were imported from their local editable `vendor/` paths, including content-core and podcast-creator's transitive companion imports.

The selected upstream revisions contain zero LFS objects and zero unresolved LFS pointer files. Total LFS payload is 0 bytes. The largest source file is `content-core/tests/input_content/file.mp4` at 12,540,837 bytes. All original source files are retained, including files that match upstream ignore rules. Git metadata and submodule declarations were removed before assembly.
