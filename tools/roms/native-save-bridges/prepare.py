"""Apply the session save bridge to an isolated checkout of a pinned release."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess

FILES = Path(__file__).resolve().parent
REVISIONS = {
    "flycast": "5aa091fde632fb332c8d8c34e280d62dc951954c",
    "melonds": "b86390e4428bf38ce4c1ce0e9ca446d6d25955e8",
}


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Não foi possível identificar a preimagem: {old.splitlines()[0]}")
    return text.replace(old, new, 1)


def source_changes(runtime, tree):
    if runtime == "flycast":
        target = Path("core/ui/mainui.cpp")
        text = (tree / target).read_text()
        text = replace_once(text, "static bool forceReinit;\n",
                            'static bool forceReinit;\n\n#include "emuatlas-save-bridge.inc"\n')
        text = replace_once(text, "\tos_UpdateInputState();\n",
                            "\tos_UpdateInputState();\n"
                            "\tif (gui_is_open())\n"
                            "\t\tflycastRenderedContent.clear();\n"
                            "\tsaveBridge.poll(flycastSaveHooks);\n"
                            "\tif (saveBridge.ownsPause() && !emu.running() && !gui_is_open())\n"
                            "\t{\n\t\tstd::this_thread::sleep_for(std::chrono::milliseconds(16));\n"
                            "\t\treturn false;\n\t}\n")
        text = replace_once(text, "\t\t\tif (!emu.render())\n\t\t\t\treturn false;\n",
                            "\t\t\tif (!emu.render())\n\t\t\t\treturn false;\n"
                            "\t\t\tflycastRenderedContent = settings.content.path;\n")
        return {target: text}

    base = Path("src/frontend/qt_sdl")
    thread = base / "EmuThread.cpp"
    source = (tree / thread).read_text()
    source = replace_once(source, '#include "Savestate.h"\n',
                          '#include "Savestate.h"\n#include "emuatlas-save-bridge.hpp"\n')
    source = replace_once(source, "    while (emuStatus != emuStatus_Exit)\n",
                          '#include "emuatlas-save-bridge.inc"\n\n    while (emuStatus != emuStatus_Exit)\n')
    source = replace_once(source, "        emuInstance->inputProcess();\n",
                          "        saveBridge.poll(melonSaveHooks);\n"
                          "        emuInstance->inputProcess();\n")

    instance_header = base / "EmuInstance.h"
    header = (tree / instance_header).read_text()
    instance = base / "EmuInstance.cpp"
    implementation = (tree / instance).read_text()
    for method in ("loadState", "saveState"):
        header = replace_once(header, f"bool {method}(const std::string& filename);",
                              f"bool {method}(const std::string& filename, bool relocateSRAM = true);")
        declaration = f"bool EmuInstance::{method}(const std::string& filename)"
        start = implementation.index(declaration)
        end = implementation.index("\n}\n", start)
        block = implementation[start:end]
        block = replace_once(block, declaration,
                             f"bool EmuInstance::{method}(const std::string& filename, bool relocateSRAM)")
        block = replace_once(block, 'if (globalCfg.GetBool("Savestate.RelocSRAM") && ndsSave)',
                             'if (relocateSRAM && globalCfg.GetBool("Savestate.RelocSRAM") && ndsSave)')
        implementation = implementation[:start] + block + implementation[end:]
    return {thread: source, instance_header: header, instance: implementation}


def prepare(runtime, tree):
    tree = tree.resolve(strict=True)
    prefix = ("git", "-C", str(tree))
    revision = subprocess.check_output([*prefix, "rev-parse", "HEAD"], text=True).strip()
    if revision != REVISIONS[runtime]:
        raise ValueError(f"Revisão incompatível de {runtime}: espera-se {REVISIONS[runtime]}.")
    changes = source_changes(runtime, tree)
    directory = next(iter(changes)).parent
    additions = {
        directory / "emuatlas-save-bridge.hpp": (FILES / "bridge.hpp").read_text(),
        directory / "emuatlas-save-bridge.inc": (FILES / f"{runtime}.inc").read_text(),
    }
    clean = subprocess.check_output([*prefix, "status", "--porcelain", "--",
                                     *map(str, (*changes, *additions))], text=True)
    if clean or any((tree / path).exists() for path in additions):
        raise ValueError("Use um checkout isolado com as fontes do emulador intactas.")
    for path, text in {**changes, **additions}.items():
        (tree / path).write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", choices=REVISIONS)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    try:
        prepare(args.runtime, args.checkout)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
