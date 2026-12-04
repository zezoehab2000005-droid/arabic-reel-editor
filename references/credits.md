# Credits and licences

- **HyperFrames** (heygen-com/hyperframes, Apache-2.0): the render engine, run via `npx hyperframes`. Its lint rules and composition contract shaped build.py.
- **ghost-editor** (kurbaitaev, MIT): ideas adapted for take selection, the face-safe caption zone, SFX roles relative to voice, and the reel.json approach. No code copied verbatim.
- **talking-head-reel** (mariagorskikh, MIT): the take-selection procedure (via ghost-editor).
- **cut-video** (louisedesadeleer, MIT): cut on word times, trim+concat, noise-floor lessons.
- **claude-youtube-editor** (hassancs91, MIT): the "felt not heard" SFX principle, per-client brand setup.
- **bang-motion** (MIT): the "video not slides" rules. **saas-motion-kit** (MIT): variety rules.
- **GSAP** (templates/gsap.min.js): GreenSock standard licence (free, including commercial use).
- **Fonts:** Alexandria and Readex Pro, SIL Open Font License (templates/fonts/OFL-*.txt).
- **OpenCV YuNet** face model (MIT), downloaded on first use.
- **Not used:** OpenMontage (AGPL). Ideas only, no code.
- **HyperFrames online catalog** (`hyperframes add`: whip-pan-cut, zoom-through-transition, svg-mask-reveal ...): NOT used and not downloaded (patch 127). Its files live in the same heygen-com/hyperframes repository (`registry/`, per the URL in the vendored 0.8.114 dist), whose package is Apache-2.0, but the registry items' own licence was not checked offline. The two-shot transitions and K.carry / expand / collapse / grab in build.py are Locanda's own code, written from the idea only (both shots move; no blur because of ziad-rules 6). Before porting a catalog item: fetch it in a scratch folder, read its licence, credit it here.
