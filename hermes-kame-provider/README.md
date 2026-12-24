# hermes-kame-provider

The Gemini half of [KAME API Rotation](https://github.com/Kame696/kame-api-rotation-for-hermes) on Hermes 1.0.

**On Hermes 1.1 or newer you do not need it:** API Rotation 1.9.1.6 carries the same code inside and Hermes loads it with
the plugin. If you have both, nothing changes; you can remove this one (`hermes plugins remove hermes-kame-provider`).

From Hermes 1.0, Gemini's provider profile comes from a plugin installed in each Hermes home. Hermes lets a
`model-provider` plugin of that home replace a profile through its public `register_provider`, while it scans the
home's plugins in name order. This plugin loads right after Gemini's own and registers, for every API-key profile a
plugin of this home added, a copy that keeps everything of the original (endpoints, models, auth, request shaping)
and adds only its client factories, which ask `hermes-kame-api-rotation` for a client that rotates the provider's
keys.

- Nothing in Hermes is replaced, wrapped or rebound, and only Hermes' public provider functions are used.
- Without `hermes-kame-api-rotation` loaded for the same Hermes home, or with KAME switched off
  (`KAME_ROTATION_DISABLED=1`), each profile answers exactly as its own plugin's does.
- Hermes before 1.0 does not need it: API Rotation rotates the bundled Gemini profile by itself.

```bash
hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-api-rotation
hermes plugins install Kame696/kame-api-rotation-for-hermes/hermes-kame-provider
hermes plugins enable hermes-kame-api-rotation
```

Restart Hermes once after installing. MIT licence.
