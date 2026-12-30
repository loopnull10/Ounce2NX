# deko3d

Parts of [deko3d](https://github.com/devkitPro/deko3d) 0.5.0 that Ounce2NX
builds with changes. The rest of deko3d comes from devkitPro's `deko3d`
package. The files in `source/` are unmodified; the build applies the
patches.

| File | What it changes |
|---|---|
| `o2n-deko3d.patch` | Clearing a command buffer keeps all of its memory for reuse. In 0.5.0 part of it was lost at each clear. Adds a render enable call (`o2n_dkCmdBufSetRenderEnable`: draws and clears the GPU skips unless two counters in memory compare as asked) |
| `o2n-deko3d-zcull.patch` | Depth targets of 8192x8192 work. Adds drawing into a chosen slice of a 3D texture, conditional rendering, and writing a single 3D engine method |
| `o2n-deko3d-sparse-layout.patch`, `o2n-deko3d-sparse-tic.patch` | Sparse textures are laid out as NVN gives them: tiled levels' rows padded to the sparse tile width, the mip tail packed, each layer aligned to 64 KiB, and the sparse bit set in the descriptor. Only for layouts with the private `O2N_DK_SPARSE` flag (`include/o2n/deko_sparse.h`); also a 64-bit product in `calcLevelOffset`. Ported from kbdfh98uv/Ounce2NX-MKW (MIT, commit `21460eb`) |
| `o2n_dk_blit.cpp` | Filtered blits no longer mix in pixels from past the right edge of the source image |
| `o2n_dk_fence.cpp` | Reads the GPU semaphore behind a fence |
| `o2n_dk_alias.cpp` | Makes an image that covers one level (and layer) of a block-compressed image as an uncompressed format whose texel is the image's block (`include/o2n/bcalias.h`), for games that encode BC textures on the GPU |

The three `.cpp` files are Ounce2NX's own. `source/dk_image.cpp`,
`source/maxwell/tic_generate.cpp` and the private headers
`dk_image_descriptor.h` and `maxwell/texture_image_control_block.h` are from
tag `v0.5.0`; the two `maxwell/engine_*.h` files are generated from that
tag's `source/maxwell/engine_*.def` with `dekodef -h` from
devkitPro/dekotools commit `c15523cea963c04fad77a46f23c3a96d26a86ab9`.

## License

zlib, see [LICENSE](LICENSE).
