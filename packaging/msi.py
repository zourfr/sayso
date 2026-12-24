"""Packs a folder with the app into a Windows Installer package (.msi). Windows does the installing, updating and removing, so no
program of ours has to: a home-made setup .exe is what virus scanners distrust most.

Uses only Python 3.12's own msilib. It installs for this user only, into the same folder as the .exe setup, and takes over from it.
"""
import tempfile
import uuid
import warnings
from pathlib import Path

with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    import msilib
    from msilib import schema, sequence

UPGRADE = "{6C0B7B1E-5B5B-4C7E-9D0B-5A1E8F0C2D87}"  # what makes Windows see two versions as the same app: never change it
APPS = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def make(app: Path, out: Path, version: str, icon: Path, name: str = "Sayso", upgrade: str = UPGRADE) -> None:
    """`name` and `upgrade` differ only in tests, which must not touch the user's own Sayso."""
    db = msilib.init_database(str(out), schema, name, msilib.gen_uuid(), version, "Sayso")
    info = db.GetSummaryInformation(20)
    info.SetProperty(msilib.PID_TITLE, f"{name} {version}")
    info.SetProperty(msilib.PID_COMMENTS, "Say it, and your Windows PC does it.")
    info.SetProperty(msilib.PID_APPNAME, name)
    info.SetProperty(msilib.PID_WORDCOUNT, 2 | 8)  # long names, compressed; for this user, so no administrator is asked for
    info.Persist()
    msilib.add_data(db, "Property", [
        ("UpgradeCode", upgrade), ("ALLUSERS", "2"), ("MSIINSTALLPERUSER", "1"),
        ("LIMITUI", "1"),  # Windows' own small progress window, which can also close a running Sayso
        ("REINSTALLMODE", "amus"),  # every file is replaced, also those the .exe setup wrote
        ("ARPNOMODIFY", "1"), ("ARPPRODUCTICON", "app.ico"), ("SecureCustomProperties", "OLDER")])
    msilib.add_data(db, "Icon", [("app.ico", msilib.Binary(str(icon)))])
    # Any other version, older or newer, goes first: this file always leaves exactly what is packed in it.
    msilib.add_data(db, "Upgrade", [(upgrade, "0.0.0", None, None, 256, None, "OLDER")])

    feature = msilib.Feature(db, "App", name, "The app", 1, directory="HOME")
    feature.set_current()
    cab = msilib.CAB("app.cab")
    msilib._directories.clear()
    root = msilib.Directory(db, cab, None, str(app.parent), "TARGETDIR", "SourceDir", 0)
    local = msilib.Directory(db, cab, root, ".", "LocalAppDataFolder", ".", 0)
    programs = msilib.Directory(db, cab, local, ".", "ProgramsDir", "Programs", 0)
    msilib.Directory(db, cab, root, ".", "ProgramMenuFolder", ".", 0)
    exe, made = "", []  # `made`: folders, the innermost first

    def add(folder: Path, parent: msilib.Directory, logical: str) -> None:
        nonlocal exe
        top = folder == app
        long = name if top else folder.name
        here = msilib.Directory(db, cab, parent, str(folder), logical, f"{parent.make_short(long)}|{long}", 0)
        files = sorted(f.name for f in folder.iterdir() if f.is_file())
        if files:
            key = "Sayso.exe" if top else files[0]
            where = folder.relative_to(app).as_posix()
            here.start_component(here.logical, feature, 0, key, "{" + str(uuid.uuid5(uuid.UUID(upgrade), f"{version}/{where}")) + "}")
            for f in files:
                got = here.add_file(f)
                if top and f == key:
                    exe = got
            # What another version left there could still be imported. In the top folder only the old uninstaller has to go.
            msilib.add_data(db, "RemoveFile", [("old" + here.logical, here.component, "UNINST~1.EXE|Uninstall.exe" if top else "*.*", here.logical, 1 if top else 3)])
            made.insert(0, (here.logical, here.component))
        for d in sorted(f for f in folder.iterdir() if f.is_dir()):
            add(d, here, f"D_{d.name}")

    # msilib adds removal rows for every .py file, which makes it slow; the wildcard rows above cover them.
    real, msilib.add_data = msilib.add_data, lambda db, table, rows: None if table == "RemoveFile" and not rows[0][0].startswith("old") else real(db, table, rows)
    try:
        add(app, programs, "HOME")
        # Windows leaves folders it did not make itself, such as those of the .exe setup, unless it is told: no file name means the folder.
        msilib.add_data(db, "RemoveFile", [(f"old{i:03}", part, None, where, 2) for i, (where, part) in enumerate(made)])
    finally:
        msilib.add_data = real
    msilib.add_data(db, "Shortcut", [("Start", "ProgramMenuFolder", name if len(name) < 9 else f"{name[:6]}~1|{name}", "HOME", f"[#{exe}]", None, "Say it, and your PC does it",
                                      None, "app.ico", 0, None, "HOME")])
    # The .exe setup's entry in Windows' list of apps, or Sayso would stand there twice.
    msilib.add_data(db, "RemoveRegistry", [("OldEntry", 1, rf"{APPS}\{name}", "-", "HOME")])
    msilib.add_data(db, "CustomAction", [("Repair", 51, "REINSTALL", "ALL"), ("Open", 18 | 192, exe, None)])

    steps = [s for s in sequence.InstallExecuteSequence if s[0] != "RemoveExistingProducts" and "ODBC" not in s[0]]
    steps += [("RemoveExistingProducts", None, 1501), ("Repair", "Installed AND NOT REMOVE AND NOT REINSTALL", 50),
              ("Open", "NOT REMOVE AND UILevel > 2", 6700)]  # not when it was installed silently
    msilib.add_data(db, "InstallExecuteSequence", steps)
    msilib.add_data(db, "InstallUISequence", [("Repair", "Installed AND NOT REMOVE AND NOT REINSTALL", 50), ("FindRelatedProducts", None, 200),
        ("CostInitialize", None, 800), ("FileCost", None, 900), ("CostFinalize", None, 1000), ("MigrateFeatureStates", None, 1200), ("ExecuteAction", None, 1300)])
    cab.commit(db)
    db.Commit()
    db.Close()


if __name__ == "__main__":
    raise SystemExit("Run packaging/build.py. It makes the .exe setup and the .msi.")
