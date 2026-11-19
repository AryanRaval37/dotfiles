# fastfetch

`config.jsonc` shows a random nature photo as the logo (iTerm2 only, `"type": "iterm"`) with a caption
like `K2 ─ ▲ 8,611 m · 28,251 ft` under the colour blocks. The photo setup lives in a separate private folder,
so to recreate it you also need:

- A folder of photos plus `current.jpg` (a symlink to the photo shown in this shell) and `logo-caption.sh`
  (prints the caption, then picks the next random photo).
- Both `/path/to/fastfetch-assets/...` entries in `config.jsonc` pointed at that folder.
- iTerm2. Other terminals can't show the image, so `.zshrc` only runs fastfetch in iTerm.

`mountains/`, `goechala-ascii/` and `generator/` are the older ASCII-art version. To use it instead, set the logo to
`{"type": "file-raw", "source": "~/.config/fastfetch/mountains/*.txt"}`, copy `mountains/` into `~/.config/fastfetch/`,
and drop the `command` module.
