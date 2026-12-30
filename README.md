# Ounce2NX

Ounce2NX runs Switch 2 games natively on a Switch 1, from your own game
dumps. Each game gets its own installable NSP.

The game's code runs directly on the Switch 1. Ounce2NX fills in what the
Switch 1 is missing and converts the game's shaders for its GPU.

## Games (work in progress)

- Pokopia
- Mario Tennis Fever
- Fast Fusion
- Donkey Kong Bananza (experimental)
- Mewgenics
- Zelda: Ocarina of Time (experimental, [see below](#zelda-ocarina-of-time-and-mario-kart-world))
- Mario Kart World (experimental, not playable yet, [see below](#zelda-ocarina-of-time-and-mario-kart-world))

To hide experimental games in the desktop app, turn off **Settings** >
**Show experimental games**.

## Zelda: Ocarina of Time and Mario Kart World

These two profiles, and the runtime work they need, come from
[arthur-moebios/Ounce2NX](https://github.com/arthur-moebios/Ounce2NX) (MIT).
Its Mario Kart World work builds on
[kbdfh98uv/Ounce2NX-MKW](https://github.com/kbdfh98uv/Ounce2NX-MKW) (MIT).
Both were made and tested on Ounce2NX 0.1.6.1. Here they are merged onto
0.1.7.1: that combination has not run on a console yet. The fork's own state,
as its authors tested it, is on the branch `claude/zelda-mkw-fork-0.1.6.1`.

- **Zelda: Ocarina of Time** (`games/oot-test`, update 131072). The fork's
  last status (2026-12-22, a Switch 1 "Mariko" in handheld mode): the game
  boots, plays, saves and holds over long sessions. With the grass, plants,
  tree leaves and distant trees off and a 512x288 floor it holds about
  20 fps; heavier places such as Lake Hylia are slower, and the game's
  memory does not fit in 4 GB, so it hitches while memory is packed to the SD
  card. It is research with heavy cuts, not a faithful copy of the game.
  [Its page](games/oot-test/README.md) and
  [the record, test by test](games/oot-test/PROGRESS.md).
- **Mario Kart World** (`games/mario-kart-world`, the base game 1.0.0 or
  update 1.8.0, offline only). Not playable yet: no console run has reached a
  race. [Its page](games/mario-kart-world/README.md).

## What you need

- A Switch 1 on firmware 23.5.0 or newer, with Atmosphère and signature
  patches
- Your own dump of the game: its `exefs` and `romfs` folders, or a `.nup`
  file
- Optional: your own dumps of the game's DLC
- Your console's keys (`prod.keys`)
- A PC with Linux or Windows 10/11, or a Mac with Apple silicon
- An FTP app on the Switch or a card reader, to copy the Ounce2NX app to the
  console the first time
- Optional: a USB cable, for installs and copies
- Optional: `Lossless.dll` from your own copy of Lossless Scaling 3.2.2 or
  3.3, for frame generation in Donkey Kong Bananza

## Getting started

1. Download the desktop app from [Releases](../../releases) and start it:

   | System | File |
   |---|---|
   | Linux | `Ounce2NX-x86_64.AppImage` |
   | Windows 10 and 11 | `Ounce2NX-windows-x86_64.zip` |
   | macOS 12 or newer, Apple silicon (beta) | `Ounce2NX-macos-arm64-beta.zip` |

   Windows and macOS warn before the first start:
   [what to click](docs/gui.md#start-the-app).
2. In **Setup**, choose your console keys.
3. In **Console**, choose how to reach the console and test it. Then press
   **Copy** beside **Settings app**. It puts the **Ounce2NX** app on the console.
   By hand: put `Ounce2NX.nro` from [Releases](../../releases) into
   `/switch/ounce2nx/` on the SD card.
4. In **Games**, open your game and follow its steps.
5. For the last step, open **Ounce2NX** in the console's homebrew menu, then
   **System**, **Install a title**. The desktop app installs the title over USB
   or the network. Then start the game from the home screen.

To change a game's settings, open the **Ounce2NX** app in the homebrew menu,
or press + or − on the game's start screen.

### Other NSP installers

Awoo, DBI and other installers can install the title too. The full title's
`.nsp` is all they need.

- If an older version is installed, remove it with **Delete Software** first.
  Other installers can leave its data behind, and you lose that space. Your
  saves stay. **Install a title** in the **Ounce2NX** app removes the old
  version itself.
- An `Update.nsp` only works on top of the full title it was made from.

More in [docs/gui.md](docs/gui.md#the-nsp-file).

## Building from source

With devkitPro installed:

```bash
./scripts/bootstrap.sh
source scripts/env.sh
make shader-tools
make gui
```

Details in [docs/building.md](docs/building.md). The command line tools are
in [docs/usage.md](docs/usage.md).

## Documentation

- [docs/gui.md](docs/gui.md): the desktop app
- [docs/usage.md](docs/usage.md): the command line tools
- [docs/building.md](docs/building.md): building from source
- [docs/profile.md](docs/profile.md): game profiles
- [docs/engine-switches.md](docs/engine-switches.md): GPU and memory
  switches for a profile
- [docs/romfs.md](docs/romfs.md): preparing a large game's RomFS
- [docs/faq.md](docs/faq.md): questions and answers
- [docs/licences.md](docs/licences.md): third-party licences

## Legal

Only use dumps of games you own, on a console you own.

Ounce2NX contains no game files, keys or Nintendo code. Your keys stay on
your PC and are only used to pack the title. What you build from your dump
(titles, shader packs, movie packs) contains game data, so don't share it.
The same goes for the frame generation file made from your `Lossless.dll`:
Ounce2NX contains nothing from Lossless Scaling.

Questions about getting games, keys or dumps will be closed.

Ounce2NX is not affiliated with Nintendo or Lossless Scaling. Nintendo
Switch is a trademark of Nintendo. Game names belong to their owners.

## Credits

- [traumzip](https://github.com/traumzip): Ounce2NX itself, which this
  fork builds on; the Zelda port also takes the shader packs' unbuffered
  reads and the log's larger buffer from 0.1.4
  ([5afa1fe](https://github.com/traumzip/Ounce2NX/commit/5afa1fe)); since
  EVT180 main is built on 0.1.5, merged whole, and the Zelda profile uses its
  `gpu_skip` diagnostic, extended to mesh draws, to leave out the plants (EVT183)
- [P4rfa1t](https://github.com/P4rfa1t/Ounce2NX): the shader compiler's
  products by negative constants
  ([7749df3](https://github.com/P4rfa1t/Ounce2NX/commit/7749df3b493be0c4cd6a09cf1158491cd26d917b)),
  the exit of shaders that return early
  ([96ed2e9](https://github.com/P4rfa1t/Ounce2NX/commit/96ed2e95316f6f9708768348a3f32314737e07aa)),
  and the idea behind the quicker reads by GPU address in mesh shaders
  ([traumzip/Ounce2NX#60](https://github.com/traumzip/Ounce2NX/pull/60))
- [nmorgowicz](https://github.com/nmorgowicz/Ounce2NX): the same exit fix,
  in the form used here
  ([10db3ac](https://github.com/nmorgowicz/Ounce2NX/commit/10db3ac1bfeb4ff52b1fe8b0212e97b827ad6c77))
- [ad3333m](https://github.com/ad3333m/Ounce2NX): command memory that ends
  past its pool
  ([16b96f3](https://github.com/ad3333m/Ounce2NX/commit/16b96f3158c602ce0ab0befd54eb53b219cd1fc3))
- [WhiteCoreWebUI](https://github.com/WhiteCoreWebUI): Zelda tests on
  another Switch 1 and findings used here: the check of depth-only mesh
  shaders, the mesh shaders missing from the pack, packing at a higher
  priority when memory is short, and the textures left in the Switch 2's
  byte order when the game fills them without a flush (EVT178)
  ([issue #1](https://github.com/arthur-moebios/Ounce2NX/issues/1)); and
  memory brought in for a thread that faults inside a preemption-free
  section, outside the exception, packed memory moved to a file on the
  SD card, and the runtime's own memory left out of what the game is told
  (EVT199)
  ([2e96055](https://github.com/WhiteCoreWebUI/Ounce2NX/commit/2e96055))
- [robbcocco](https://github.com/robbcocco): the IPC buffers a request in
  flight keeps from memory passes
  ([49a13ff](https://github.com/robbcocco/Ounce2NX/commit/49a13ff26f120f213f4c6f9da4fd712e0ca11413))
- [devkitPro](https://devkitpro.org/), [libnx](https://github.com/switchbrew/libnx),
  deko3d and uam: toolchain, system library and graphics
- [nxnative](https://github.com/seedds/nxnative): the video decoder
  protocol, the Switch 2 shader decoder, the shader extractor's design and
  the CRA archive reader
- Ryujinx's shader library: shader translation
- [Atmosphère](https://github.com/Atmosphere-NX/Atmosphere): kernel
  reference
- [nx-hbloader](https://github.com/switchbrew/nx-hbloader): how game code is
  loaded
- [libvpx](https://chromium.googlesource.com/webm/libvpx): movie decoding
- [AMD FidelityFX Super Resolution 1](https://github.com/GPUOpen-Effects/FidelityFX-FSR):
  upscaling, and the edge direction and length formulas of Zelda's resize
  (EVT165)
- [Mesa](https://gitlab.freedesktop.org/mesa/mesa)'s NAK compiler,
  Ryujinx's decoder tables and yuzu's instruction list: the encoding of
  Maxwell's image atomics (EVT165)
- Timothy Lottes' FXAA 3.11: the anti-aliasing algorithm
- [borealis](https://github.com/xfangfang/borealis): the settings app and
  desktop app UI
- [hacBrewPack](https://github.com/gayhearts/hacBrewPack) and
  [Mbed TLS](https://github.com/Mbed-TLS/mbedtls): NSP packing
- [FFmpeg](https://ffmpeg.org) and
  [astc-encoder](https://github.com/ARM-software/astc-encoder): movie and
  picture conversion
- [libusb](https://libusb.info) and
  [mimalloc](https://github.com/microsoft/mimalloc): USB installs and faster
  shader builds
- [IBM Plex](https://github.com/IBM/plex), [stb](https://github.com/nothings/stb),
  [SDL2](https://libsdl.org),
  [python-build-standalone](https://github.com/astral-sh/python-build-standalone),
  the [AppImage runtime](https://github.com/AppImage/type2-runtime) and the
  .NET runtime
- [arthur-moebios/Ounce2NX](https://github.com/arthur-moebios/Ounce2NX), with
  its testers and WhiteCoreWebUI, and
  [kbdfh98uv/Ounce2NX-MKW](https://github.com/kbdfh98uv/Ounce2NX-MKW): the
  Zelda: Ocarina of Time and Mario Kart World profiles and the runtime work
  behind them

Licence texts: [docs/licences.md](docs/licences.md).

## License

MIT, see [LICENSE](LICENSE).
