# claude-code-acp (zed-profiles)

Local change on top of [zed-industries/claude-code-acp](https://github.com/zed-industries/claude-code-acp)
at `3205f0b`: adds `CLAUDE_ACP_PROFILE=ask|manual` session profiles, used by the
`claude-ask` / `claude-manual` agent servers in `../settings.json`.

```sh
git clone https://github.com/zed-industries/claude-code-acp && cd claude-code-acp
git checkout -b zed-profiles 3205f0b && git apply /path/to/zed-profiles.patch
npm install && npm run build   # -> dist/index.js
```
