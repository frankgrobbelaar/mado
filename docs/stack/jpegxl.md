# libjxl (JPEG XL)

[libjxl](https://github.com/libjxl/libjxl) 0.13.0, JPEG XL's own library (BSD-3-Clause, with
Google's patent grant; Brotli's DLLs, which come with it, MIT), makes a JPEG into a JPEG XL that
keeps every bit of it, and rebuilds the
very JPEG from one, byte for byte. Mado uses it to shrink pictures exactly
([shrinking.md](shrinking.md)) and to read the JPEG XL files that makes. The PC downloads it the
first time the owner shrinks pictures exactly (or a JPEG XL is read), from the address
[engine/src/mado/downloads.json](../../engine/src/mado/downloads.json) names, and uses it only when
its size and SHA-256 match the list, as the installer's first page lists it. Its licence files
come with it, kept beside it.

| File | Does |
| --- | --- |
| `mado/jpegxl.py` | libjxl's DLL through ctypes: a JPEG made into a JPEG XL (`from_jpeg`), the JPEG rebuilt (`to_jpeg`); `Tools`, which fetches it the first time it's needed; Pillow taught to open a JPEG XL as the JPEG inside it |
| `mado/core/inflate64.py` | Pure: Deflate64, the zip method libjxl's Windows builds come in, which Python's zipfile can't read |
| `mado/tools.py` | Unpacks a download's Deflate64 files with Mado's own inflater, each checked by its CRC |
| `tests/test_jpegxl.py` | The real libjxl, fetched once into pytest's cache (`libjxl_folder`), on made-up JPEGs |

## Which build, and which part

- **libjxl's own build**: `jxl-x64-windows.zip` (23.6 MB) from libjxl's GitHub release v0.13.0,
  its SHA-256 the one GitHub publishes for the asset. Of it Mado keeps the DLLs it loads, from its
  `bin` folder (`"only"` in `downloads.json`): `jxl.dll` (libjxl, with Highway and skcms inside
  it), `jxl_cms.dll`, `jxl_threads.dll` and Brotli's three, about 4.3 MB; and the licences of
  those (`licenses/LICENSE.libjxl`, `.brotli`, `.highway`, `.skcms`). Not its programs.
  `MADO_LIBJXL_DIR` stands in with a copy for an engine run from its source (the tests); the
  installed engine never takes one.
- **Its DLL, not its programs.** `cjxl` and `djxl` take a file's name in the PC's old code page
  (a folder named in Japanese wouldn't open, as with LibRaw's programs) and would start a process
  for every picture read; the DLL works on bytes in memory, so nothing is written anywhere but
  where Mado writes it. A file's bytes go in and come out: no paths cross into C.
- **The C++ runtime.** `jxl.dll` needs Microsoft's `MSVCP140.dll` and `VCRUNTIME140.dll`, which
  the engine's bundle carries for Python and ONNX Runtime; the bundle's folder is added to the DLL
  search, as for LibRaw.
- **Deflate64.** libjxl's Windows zips are packed with Deflate64 (zip's method 9, as Windows' own
  zip folders write big files), which Python's zipfile refuses. `mado/core/inflate64.py` unpacks
  it (Deflate with a 64 KB window, length code 285 taking 16 extra bits, distance codes 30 and 31),
  about 3 MB a second: 1.5 s for the files Mado keeps. Each file is checked against the CRC the zip
  keeps for it. Written from the format's description (RFC 1951 and PKWARE's note on Deflate64):
  the packages that read Deflate64 are LGPL (`inflate64`) or have no wheel for Python 3.14
  (`zipfile-deflate64`).

## What Mado does with it

- **Exact**: `JxlEncoderStoreJPEGMetadata` and `JxlEncoderAddJPEGFrame` at effort 7 (libjxl's
  own default), in a container, the JPEG's EXIF, XMP and every other part kept, on up to six
  threads. A JPEG libjxl can't keep exactly (arithmetic coding, CMYK, a damaged colour profile)
  is refused in words, and the picture stays as it is.
- **The very JPEG back**: `JxlDecoderSetJPEGBuffer` on the `JXL_DEC_JPEG_RECONSTRUCTION` event.
  Every new file is checked by rebuilding its JPEG and comparing it, byte for byte, with the
  original before the original moves.
- **Reading**: Pillow is taught JPEG XL (`Image.register_open`): opening one rebuilds the JPEG
  inside it and hands it to Pillow's JPEG reader, so the scan, the copies the window shows, every
  tool, Save, duplicates and search read a JPEG XL as the JPEG it keeps, its EXIF, colour profile
  and an HDR photo's gain map included (`hdr.py` reads the gain map from the rebuilt JPEG). The
  last few rebuilt (96 MB) are kept by the file's path, size and time, so a picture's facts, gain
  map and copies rebuild it once. The window can't show JPEG XL (WebView2 doesn't), so a JPEG XL's
  full size is its rebuilt JPEG, kept with the full-size copies.
- **What it doesn't read**: a JPEG XL made from pixels (no JPEG inside) won't open, saying Mado
  reads the JPEG XL files it makes from JPEGs. While the library isn't there, a JPEG XL waits for
  it (the scan reads it once it comes), and reading one asks for it.
- **Save**: a JPEG XL picture saves as JPEG (Mado writes no JPEG XL from pixels), and Save starts
  at JPEG whatever the picture shows, as it's a JPEG inside. Saved as it is in JPEG, it's the very
  JPEG it keeps, rebuilt and written byte for byte (and checked so): the JPEG as it was before it
  shrank, with everything that was in it (its XMP, comments, the little thumbnail in its EXIF, a
  second picture such as a depth map), as long as nothing Save would leave out is in it. So it's
  made again as any picture is made, at the quality chosen, whenever the save leaves out something
  it holds: its date and camera's details or its colours unticked, its HDR not kept while it has a
  gain map (one Mado can't read included, as the save dialog then says it's saved as an ordinary
  picture), where it was taken unticked while it says so (GPS in its EXIF or XMP, a place's name
  in its XMP or IPTC, or in what follows its picture: a second picture read the same way, and a
  motion photo's video taken to say), or anyone named in it (a face tag's name another app wrote
  into its XMP, or IPTC's persons shown, which Save never writes into a copy, as people.md says;
  a face tag with no name, as phones write them, names no one, and a name kept only as a keyword
  can't be told from any other keyword); or when it's asked for at less
  than the quality it was saved at, as a JPEG can't come back better than it was saved. A batch
  that's just Save asks every picture for its one quality, so those saved at it or below come back
  as they were (`core/quality.py`'s `gives_back_its_jpeg`, `core/jpegs.py`'s `names_a_place` and
  `names_someone`). Its JPEG blocks are known by their tables, as a JPEG's are, for the Fix tab and
  a batch's fixes.

## Gotchas

- `JxlDecoderVersion` says 13000 for 0.13.0: major × 1,000,000 + minor × 1,000 + patch.
- A JPEG XL with no JPEG inside answers `JXL_DEC_NEED_IMAGE_OUT_BUFFER` (or full image without a
  reconstruction event): `to_jpeg` says None.
- Windows' Photos opens JPEG XL once Microsoft's free JPEG XL Image Extension is installed from
  the Microsoft Store (Windows 11 24H2 and later); File Explorer's thumbnails come with it. Edge and
  Chrome don't show JPEG XL; Safari and iPhones do. Mado says so in the review.

## Upgrading

Change the version, address, size and SHA-256 in `downloads.json` (the SHA-256 GitHub publishes
beside the asset), check the DLLs kept and their imports are the same, and run
`uv run pytest tests/test_jpegxl.py tests/test_api_shrinks.py`: they make JPEGs into JPEG XL and
back with the real library. A newer release moves up once it makes the same files (or smaller)
as fast on the owner's PC.
