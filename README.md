# foliage-audit

Finds the settings that make Unreal Engine trees look wrong: canopies that thin out in the distance, leaves that vanish
from behind, missing parent materials, and data textures read as color.

One Python file. It never changes your assets; it only writes a text report.

## Use

You need the **Python Editor Script Plugin** enabled. Tested on Unreal Engine 5.8.4, Windows.

**In the editor:** open the Output Log, switch the input from `Cmd` to `Python`, and run:

```python
import sys; sys.path.append(r"C:\path\to\foliage-audit"); import foliage_audit; foliage_audit.run("/Game/MyTrees")
```

**From the command line (PowerShell):**

```powershell
& "C:\path\to\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "C:\path\to\MyGame.uproject" -run=pythonscript '-script="C:\path\to\foliage-audit\foliage_audit.py /Game/MyTrees"' -nullrhi -unattended -NoLiveCoding
```

The report is printed to the log and saved to `Saved/foliage_audit.txt` in your project.

## What it checks

| Asset | Check | Level |
|---|---|---|
| Mesh | Nanite Shape Preservation is None on a mesh with masked leaves | WARN |
| Mesh | Nanite is off | INFO |
| Material | Parent material is missing | WARN |
| Material | Masked material is not Two Sided | INFO |
| Material | Masked material uses Default Lit instead of Two Sided Foliage | INFO |
| Material | Wind (World Position Offset) has no maximum displacement | INFO |
| Texture | Opacity texture does not scale mips for alpha coverage | WARN |
| Texture | Normal map has sRGB on or the wrong compression | WARN |
| Texture | Mask texture (ORM, roughness, AO...) has sRGB on | WARN |

`WARN` is probably a mistake. `INFO` depends on your intent. `SKIP` means the tool could not check something, so look at
it yourself.

## Example

From a forest project, scanning a downloaded tree library:

```
139 meshes, 4 warnings, 0 notes, 0 checks skipped

WARN  parent material is missing, so Unreal falls back to its default grid material. Restore the parent asset, or enable
      the plugin that contains it (4)
```

The parent lived in a plugin that was not enabled in that project.

## Limits

- Normal and mask textures are recognized by name (`_N`, `_ORM`, `_Roughness`...), so other naming schemes are missed.
- Materials that use Material Attributes are not traced for wind or opacity. They are listed as `SKIP`.
- Good settings do not make a forest realistic on their own. Lighting, models and placement still matter.

## Tests

The rules run without Unreal:

```
python -m unittest
```

## License

MIT
