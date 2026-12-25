"""Read-only audit of Unreal Engine foliage assets. See README.md."""
import re
import sys

NORMAL_NAME = re.compile(r"(_n|_nrm|_nor|_normal|_normals)$", re.I)
DATA_NAME = re.compile(r"_(orm|ord|ordp|arm|rma|mask|masks|opacity|opacity_maps?|roughness|metallic|ao)$", re.I)
WOOD_NAME = re.compile(r"bark|trunk|branch|stem|wood|log", re.I)


# Rules: plain dicts in, findings out. No Unreal here, so they can be tested anywhere.
# None means "could not be read" and becomes a SKIP line, never a silent pass.

def check_mesh(m):
    if m["nanite"] is None:
        return [("SKIP", "Nanite settings could not be read")]
    if not m["nanite"]:
        return [("INFO", "Nanite is off. Enable it in the mesh editor, unless this mesh uses classic LODs on purpose")]
    if m["masked"] and m["shape"] == "NONE":
        return [("WARN", "Nanite Shape Preservation is None on a mesh with masked leaves, so the canopy can thin out "
                         "in the distance. Try Preserve Area or Voxelize")]
    if m["masked"] and m["shape"] is None:
        return [("SKIP", "Nanite Shape Preservation could not be read")]
    return []


def check_material(m):
    if m["orphan"]:
        return [("WARN", "parent material is missing, so Unreal falls back to its default grid material. Restore the "
                         "parent asset, or enable the plugin that contains it")]
    out = []
    if m["blend"] is None:
        out.append(("SKIP", "blend mode could not be read"))
    if m["blend"] == "BLEND_MASKED":
        if m["two_sided"] is None:
            out.append(("SKIP", "Two Sided could not be read"))
        elif not m["two_sided"] and not WOOD_NAME.search(m["name"]):
            out.append(("INFO", "masked material is not Two Sided. If it is used on leaf cards, they vanish from behind"))
        if m["shading"] is None:
            out.append(("SKIP", "shading model could not be read"))
        elif m["shading"] == "MSM_DEFAULT_LIT":
            out.append(("INFO", "masked material is Default Lit. Leaves need Two Sided Foliage to glow when backlit"))
    if m["wpo"] is None:
        out.append(("SKIP", "uses Material Attributes, so wind and opacity textures could not be traced"))
    elif m["wpo"]:
        if m["max_wpo"] is None:
            out.append(("SKIP", "Max World Position Offset Displacement could not be read"))
        elif m["max_wpo"] == 0:
            out.append(("INFO", "wind (World Position Offset) has no limit. If trees stretch or swing too far, set "
                                "Max World Position Offset Displacement"))
    return out


def check_texture(t):
    out = []
    if NORMAL_NAME.search(t["name"]):
        if t["compression"] != "TC_NORMALMAP":
            out.append(("WARN", "looks like a normal map but compression is %s, expected Normalmap" % t["compression"]))
        if t["srgb"]:
            out.append(("WARN", "looks like a normal map but sRGB is on"))
    elif DATA_NAME.search(t["name"]) and t["srgb"]:
        out.append(("WARN", "looks like mask data but sRGB is on, which shifts roughness, AO or metallic values"))
    if t["opacity"] and not t["coverage"]:
        out.append(("WARN", "drives leaf opacity but Scale Mips For Alpha Coverage is off, so leaves can thin out in "
                            "the distance. Enable it and set the threshold of the opacity channel"))
    return out


# Collection: the only part that talks to Unreal.

def _get(obj, prop):
    try:
        return obj.get_editor_property(prop)
    except Exception:  # Unreal raises a bare Exception for a property this engine version lacks
        return None


def _enum(value):
    return None if value is None else value.name


def _effective(mat, prop):
    """Value of a base property, honouring overrides along the material instance chain."""
    import unreal
    while isinstance(mat, unreal.MaterialInstance):
        overrides = _get(mat, "base_property_overrides")
        flag = _get(overrides, "override_" + prop) if overrides else None
        if flag is None:
            return None
        if flag:
            return _get(overrides, prop)
        mat = _get(mat, "parent")
    return _get(mat, prop) if mat else None


def _orphan(mat):
    import unreal
    while isinstance(mat, unreal.MaterialInstance):
        mat = _get(mat, "parent")
    return mat is None


def _opacity_textures(mat, base):
    """Textures feeding Opacity Mask, or None if the graph cannot be followed."""
    import unreal
    lib = unreal.MaterialEditingLibrary
    root = lib.get_material_property_input_node(base, unreal.MaterialProperty.MP_OPACITY_MASK)
    todo, seen, found = [root] if root else [], set(), []
    while todo:
        node = todo.pop()
        if node is None or node in seen:
            continue
        seen.add(node)
        if isinstance(node, unreal.MaterialExpressionTextureSampleParameter):
            name = _get(node, "parameter_name")
            if isinstance(mat, unreal.MaterialInstanceConstant):
                found.append(lib.get_material_instance_texture_parameter_value(mat, name))
            else:
                found.append(_get(node, "texture"))
        elif isinstance(node, unreal.MaterialExpressionTextureBase):
            found.append(_get(node, "texture"))
        # A sample's inputs are its UVs, not opacity.
        if not isinstance(node, unreal.MaterialExpressionTextureBase):
            todo.extend(lib.get_inputs_for_material_expression(base, node))
    return [t for t in found if t] or None


def _textures(mat, base):
    import unreal
    lib = unreal.MaterialEditingLibrary
    if isinstance(mat, unreal.MaterialInstanceConstant):
        # Instance parameters only: textures hard-wired in the parent are reported if the parent itself is used.
        return [lib.get_material_instance_texture_parameter_value(mat, n) for n in lib.get_texture_parameter_names(mat)]
    return list(lib.get_used_textures(base))


def audit(folder):
    """Return (mesh count, [(path, level, message)]) for every mesh under a content folder."""
    import unreal
    lib = unreal.MaterialEditingLibrary
    results, materials, textures, opacity, meshes = [], {}, {}, set(), 0
    for path in unreal.EditorAssetLibrary.list_assets(folder, recursive=True):
        kind = str(unreal.EditorAssetLibrary.find_asset_data(path).asset_class_path.asset_name)
        if kind not in ("StaticMesh", "SkeletalMesh"):
            continue
        mesh = unreal.EditorAssetLibrary.load_asset(path)
        if not mesh:
            results.append((path, "SKIP", "could not be loaded"))
            continue
        meshes += 1
        slots = _get(mesh, "static_materials" if kind == "StaticMesh" else "materials") or []
        used = [m for m in (_get(s, "material_interface") for s in slots) if m]
        for m in used:
            materials[m.get_path_name()] = m
        nanite = _get(mesh, "nanite_settings")
        facts = {"nanite": _get(nanite, "enabled") if nanite else None,
                 "shape": _enum(_get(nanite, "shape_preservation")) if nanite else None,
                 "masked": any(_enum(_effective(m, "blend_mode")) == "BLEND_MASKED" for m in used)}
        results += [(mesh.get_path_name(), *f) for f in check_mesh(facts)]

    for path, mat in sorted(materials.items()):
        base = mat.get_base_material()
        attributes = _get(base, "use_material_attributes")
        facts = {"name": mat.get_name(), "orphan": _orphan(mat),
                 "blend": _enum(_effective(mat, "blend_mode")), "two_sided": _effective(mat, "two_sided"),
                 "shading": _enum(_effective(mat, "shading_model")),
                 "wpo": None if attributes else bool(lib.get_material_property_input_node(
                     base, unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)),
                 "max_wpo": _effective(mat, "max_world_position_offset_displacement")}
        results += [(path, *f) for f in check_material(facts)]
        if facts["orphan"]:
            continue
        for t in _textures(mat, base):
            if t:
                textures[t.get_path_name()] = t
        if facts["blend"] == "BLEND_MASKED" and not attributes:
            found = _opacity_textures(mat, base)
            if found is None:
                results.append((path, "SKIP", "opacity texture could not be traced, check its alpha coverage by hand"))
            for t in found or []:
                textures[t.get_path_name()] = t
                opacity.add(t.get_path_name())

    for path, tex in sorted(textures.items()):
        if not isinstance(tex, unreal.Texture2D):
            continue
        facts = {"name": tex.get_name(), "srgb": _get(tex, "srgb"),
                 "compression": _enum(_get(tex, "compression_settings")), "opacity": path in opacity,
                 "coverage": _get(tex, "do_scale_mips_for_alpha_coverage")}
        results += [(path, *f) for f in check_texture(facts)]
    return meshes, results


def report(folder, meshes, results):
    count = lambda level: sum(r[1] == level for r in results)
    lines = ["Foliage audit: %s" % folder,
             "%d meshes, %d warnings, %d notes, %d checks skipped" % (meshes, count("WARN"), count("INFO"), count("SKIP"))]
    for level in ("WARN", "INFO", "SKIP"):
        groups = {}
        for path, lv, text in results:
            if lv == level:
                groups.setdefault(text, []).append(path.split(".")[0])
        for text, paths in groups.items():
            lines += ["", "%s  %s (%d)" % (level, text, len(paths))] + ["      " + p for p in paths]
    return "\n".join(lines)


def run(folder):
    import os
    import unreal
    if not unreal.EditorAssetLibrary.does_directory_exist(folder):
        raise ValueError("Content folder not found: %s" % folder)
    text = report(folder, *audit(folder))
    out = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "foliage_audit.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    unreal.log(text)
    unreal.log("Report saved to " + out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: foliage_audit.py /Game/Path/To/Trees")
    run(sys.argv[1])
