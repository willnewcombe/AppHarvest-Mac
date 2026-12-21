"""Optional Linux cross build with ziglang 0.14.1."""

from pathlib import Path
import subprocess, tempfile, struct, sys

base = Path(__file__).resolve().parent
out = base.parent / "AppHarvest.app/Contents/MacOS/AppHarvest"
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    libs = []
    for name, classes in {
        "Foundation": "NSObject NSException NSArray NSString NSBundle NSTask NSPipe NSData NSMutableData NSTimer",
        "AppKit": "NSMenu NSApplication NSScreen NSWindow",
        "WebKit": "WKWebView WKWebViewConfiguration",
        "CoreFoundation": "",
        "objc": "",
    }.items():
        path = f"/System/Library/Frameworks/{name}.framework/Versions/{'C' if name in ['Foundation', 'AppKit'] else 'A'}/{name}"
        symbols = ["_OBJC_CLASS_$_" + x for x in classes.split()]
        if name == "Foundation":
            symbols += ["_OBJC_METACLASS_$_NSObject", "_OBJC_EHTYPE_$_NSException"]
        if name == "CoreFoundation":
            symbols = ["___CFConstantStringClassReference"]
        if name == "objc":
            path = "/usr/lib/libobjc.A.dylib"
            symbols = [
                "_objc_msgSend",
                "_objc_msgSend_stret",
                "_objc_autoreleasePoolPush",
                "_objc_autoreleasePoolPop",
                "_objc_begin_catch",
                "_objc_end_catch",
                "___objc_personality_v0",
                "_objc_exception_throw",
                "__objc_empty_cache",
                "_objc_opt_class",
                "_objc_opt_isKindOfClass",
                "_objc_alloc",
                "_objc_alloc_init",
                "_objc_retain",
                "_objc_release",
                "_objc_opt_self",
                "_objc_msgSendSuper2",
            ]
        lib = td / f"lib{name}.tbd"
        lib.write_text(f"""--- !tapi-tbd
tbd-version: 4
targets: [ arm64-macos, x86_64-macos ]
install-name: '{path}'
exports:
  - targets: [ arm64-macos, x86_64-macos ]
    symbols: [ {", ".join(symbols)} ]
...
""")
        libs.append(str(lib))
    hdr = struct.pack(">II", 0xCAFEBABE, 2)
    data = b""
    for arch, cpu, sub in [("x86_64", 0x01000007, 3), ("aarch64", 0x0100000C, 0)]:
        dst = td / arch
        subprocess.run(
            [
                sys.executable,
                "-m",
                "ziglang",
                "cc",
                "-target",
                arch + "-macos.12.0",
                "-O2",
                "-Wl,-headerpad,0x1000",
                "-DAPPHARVEST_CROSS",
                "-fobjc-exceptions",
                "-fexceptions",
                "-Wno-undeclared-selector",
                str(base / "desktop.m"),
                *libs,
                "-o",
                str(dst),
            ],
            check=True,
        )
        b = dst.read_bytes()
        hdr += struct.pack(">IIIII", cpu, sub, 16384 + len(data), len(b), 14)
        data += b + b"\0" * (-len(b) % 16384)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(hdr.ljust(16384, b"\0") + data)
    out.chmod(0o755)
