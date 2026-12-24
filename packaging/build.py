"""Makes dist/Sayso.msi and dist/Sayso.exe. Either one installs Sayso on a PC without Python; the .msi is the one to give away.

Uses only what is already here: this Python, its installed httpx and pillow, and the C# compiler in Windows.
Two builds of the same sources differ only in the stamps csc puts into the two .exe files.
"""
import compileall
import os
import py_compile
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from pathlib import Path

import msi

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging"
PY, SITE = Path(sys.base_prefix), Path(sysconfig.get_paths()["purelib"])
NET = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
TAG = f"python{sys.version_info.major}{sys.version_info.minor}"
VERSION = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text("utf-8"), re.M)[1]
PYDS = "_bz2 _ctypes _decimal _hashlib _lzma _queue _socket _ssl _uuid _asyncio _overlapped select unicodedata pyexpat".split()
SKIP_STDLIB = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages", "__pycache__",
               "pydoc_data", "venv", "distutils", "msilib", "sqlite3", "unittest", "curses", "dbm"}
# What httpx needs for plain blocking requests; its async side (anyio) is never imported.
PACKAGES = {"httpx": "httpx", "httpcore": "httpcore", "h11": "h11", "certifi": "certifi", "idna": "idna", "pillow": "PIL"}
# Image formats, colour profiles, Tk and FreeType: Sayso only grabs the screen, draws boxes and saves PNG or JPEG.
UNUSED = re.compile(r"_avif|_imagingcms|_imagingft|_imagingtk|\.pyi$|\.lib$|__pycache__")
STAMP = (2026, 1, 1, 0, 0, 0)  # one date for every packed file, so the same sources give the same payload


def csc(out: Path, *more: str) -> None:
    refs = ["WPF/PresentationCore.dll", "WPF/PresentationFramework.dll", "WPF/WindowsBase.dll", "WPF/System.Speech.dll",
            "WPF/UIAutomationClient.dll", "WPF/UIAutomationTypes.dll", "System.Xaml.dll", "System.Web.Extensions.dll",
            "System.Core.dll", "Microsoft.CSharp.dll", "System.IO.Compression.dll",
            "System.IO.Compression.FileSystem.dll", "System.Windows.Forms.dll", "System.Drawing.dll"]
    r = subprocess.run([NET / "csc.exe", "/nologo", "/target:winexe", "/platform:x64", "/optimize+", f"/out:{out}",
                        f"/win32icon:{ROOT / 'sayso/ui/sayso.ico'}", f"/win32manifest:{HERE / 'app.manifest'}",
                        *[f"/r:{NET / x}" for x in refs], *more], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)


def about(tmp: Path, title: str, text: str) -> str:
    """What Windows shows under Properties > Details. Scanners distrust a program that doesn't say what it is."""
    out = tmp / f"{title}.cs"
    says = {"Title": title, "Description": text, "Product": "Sayso", "Company": "Sayso", "Copyright": "Copyright (c) 2026 Sayso",
            "FileVersion": f"{VERSION}.0", "InformationalVersion": VERSION}
    out.write_text("using System.Reflection;\n" + "".join(f'[assembly: Assembly{k}("{v}")]\n' for k, v in says.items())
                   + f'[assembly: AssemblyVersion("{VERSION}.0")]\n'
                   '[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8", FrameworkDisplayName = ".NET Framework 4.8")]\n'
                   f'static class Version {{ public const string Number = "{VERSION}.0"; }}\n', "utf-8")
    return str(out)


def pack(z: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, STAMP)
    info.compress_type = z.compression
    z.writestr(info, data, compresslevel=z.compresslevel)


def stage(app: Path) -> None:
    lib = app / "lib"
    lib.mkdir(parents=True)
    for name in (f"{TAG}.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(PY / name, app)
    for name in [p + ".pyd" for p in PYDS] + ["libcrypto-3.dll", "libssl-3.dll", "libffi-8.dll"]:
        shutil.copy2(PY / "DLLs" / name, lib)
    for name in PACKAGES.values():
        shutil.copytree(SITE / name, lib / name, ignore=lambda d, names: [n for n in names if UNUSED.search(n)])
    shutil.copytree(ROOT / "sayso", lib / "sayso", ignore=lambda d, names: [
        n for n in names if n == "__pycache__" or n.endswith((".cs", ".ps1"))
        or (Path(d) == ROOT / "sayso" and n not in ("ui", "lists") and not n.endswith(".py"))])  # nothing else that lies there
    if not compileall.compile_dir(lib, quiet=1, stripdir=str(lib),  # no build folder inside the .pyc files
                                  invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH):
        raise SystemExit("Some Python files do not compile.")
    (app / f"{TAG}._pth").write_text(f"{TAG}.zip\nlib\n")  # Python looks here and nowhere else
    # Stored, not deflated: the app starts faster, and the setup file that wraps it all gets smaller.
    with zipfile.ZipFile(app / f"{TAG}.zip", "w", zipfile.ZIP_STORED) as z, tempfile.TemporaryDirectory() as t:
        for src in sorted((PY / "Lib").rglob("*.py")):
            rel = src.relative_to(PY / "Lib")
            if not SKIP_STDLIB & set(rel.parts):
                pyc = Path(t) / "x.pyc"
                py_compile.compile(str(src), str(pyc), dfile=str(rel), doraise=True,
                                   invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                pack(z, rel.with_suffix(".pyc").as_posix(), pyc.read_bytes())
    notices = app / "licenses"
    notices.mkdir()
    shutil.copy2(PY / "LICENSE.txt", notices / "Python.txt")
    shutil.copy2(ROOT / "THIRD_PARTY.md", notices)
    shutil.copy2(ROOT / "LICENSE", notices / "Sayso.txt")
    for name in PACKAGES:
        found = [f for f in SITE.glob(f"{name}-*.dist-info/**/*")
                 if f.is_file() and re.match(r"licen[sc]e|copying|notice", f.name, re.I)]
        if not found:
            raise SystemExit(f"No licence file found for {name}.")
        for f in found:
            shutil.copy2(f, notices / f"{name}-{f.name}")


def main() -> None:
    if f'"{TAG}.dll"' not in (HERE / "host.cs").read_text("utf-8"):
        raise SystemExit(f"host.cs loads another Python than this one ({TAG}).")
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        app = tmp / "app"
        stage(app)
        ui = ROOT / "sayso/ui"
        csc(app / "Sayso.exe", str(HERE / "host.cs"), about(tmp, "Sayso", "Say it, and your Windows PC does it."), *map(str, sorted(ui.glob("*.cs"))))
        # The setup and the uninstaller hold nothing of the app itself: only their own window, with its three pages inside.
        installer = [str(HERE / "installer.cs"), str(ui / "stage.cs"), *(f"/resource:{ui / n},{n}" for n in ("styles.xaml", "mascot.xaml", "install.xaml"))]
        csc(app / "Uninstall.exe", about(tmp, "Sayso Uninstall", "Removes Sayso from this PC."), *installer)
        # The app's files go behind the program, as other installers do it. Inside, as a resource, they would lie in its code
        # section, and packed data there is what scanners know from malware. Appending keeps the zip readable in place.
        setup = tmp / "Sayso.exe"
        csc(setup, "/define:SETUP", about(tmp, "Sayso Setup", "Installs Sayso for this user."), *installer)
        with zipfile.ZipFile(setup, "a", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(app.rglob("*")):
                if f.is_file():
                    pack(z, f.relative_to(app).as_posix(), f.read_bytes())
        shutil.copyfile(setup, dist / "Sayso.exe")
        (app / "Uninstall.exe").unlink()  # Windows removes what it installed
        msi.make(app, dist / "Sayso.msi", VERSION, ui / "sayso.ico")
    for name in ("Sayso.msi", "Sayso.exe"):
        print(f"dist/{name} {VERSION}, {(dist / name).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
