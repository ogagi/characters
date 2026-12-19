"""Generate or assemble a MetaHuman Character from the Unreal Editor."""

import json
import os
import re
from pathlib import Path

AUTHORING = "/Game/Characters"
ASSEMBLED = "/Game/MetaHumans"
PRESETS = "/MetaHumanCharacter/Optional/Presets"
COMMON = f"{ASSEMBLED}/Common"
QUALITIES = {"low", "medium", "high", "cine"}
PROJECT = Path(__file__).resolve().parent.parent


def load_spec(path):
    spec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError("The character spec must be a JSON object.")
    required = {"name", "description", "preset", "assembly"}
    supported = required | {
        "face_width_scale", "eyes_tint", "under_eye_lightness", "hair_groom", "hair_whiteness",
        "face_texture_resolution",
    }
    if required - spec.keys() or spec.keys() - supported:
        raise ValueError(f"Missing fields: {required - spec.keys()}. Unknown fields: {spec.keys() - supported}.")
    if not isinstance(spec["name"], str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", spec["name"]):
        raise ValueError("name must start with an ASCII letter and contain up to 64 letters, digits or underscores.")
    for field in ("description", "preset"):
        if not isinstance(spec[field], str) or not spec[field].strip():
            raise ValueError(f"{field} must be a nonempty string.")
    if not isinstance(spec["assembly"], str) or spec["assembly"] not in QUALITIES:
        raise ValueError("assembly must be low, medium, high, or cine.")
    if "eyes_tint" in spec:
        tint = spec["eyes_tint"]
        if not isinstance(tint, list) or len(tint) != 3:
            raise ValueError("eyes_tint requires three linear RGB components.")
        for value in tint:
            validate_unit(value, "eyes_tint")
    for field in ("under_eye_lightness", "hair_whiteness"):
        if field in spec:
            validate_unit(spec[field], field)
    if "hair_groom" in spec and (not isinstance(spec["hair_groom"], str) or not spec["hair_groom"].startswith("/")):
        raise ValueError("hair_groom must be an Unreal wardrobe asset path.")
    if "face_width_scale" in spec:
        width = spec["face_width_scale"]
        if type(width) not in (int, float) or not 0.9 <= width <= 1.1:
            raise ValueError("face_width_scale must be between 0.9 and 1.1.")
    if "face_texture_resolution" in spec and spec["face_texture_resolution"] not in (2048, 4096):
        raise ValueError("face_texture_resolution must be 2048 or 4096.")
    return spec


def validate_unit(value, field):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError(f"{field} must contain numeric values between 0 and 1.")


def find_preset(unreal, preset):
    assets = unreal.EditorAssetLibrary
    if preset.startswith("/"):
        path = preset
    else:
        entries = assets.list_assets(PRESETS, recursive=True, include_folder=False)
        matches = [entry for entry in entries if entry.rsplit(".", 1)[-1].casefold() == preset.casefold()]
        if len(matches) != 1:
            options = ", ".join(sorted(entry.rsplit(".", 1)[-1] for entry in entries))
            raise RuntimeError(f"Expected one preset named {preset!r}. Installed preset entries: {options or 'none'}.")
        path, = matches
    asset = assets.load_asset(path)
    if not isinstance(asset, unreal.MetaHumanCharacter):
        raise RuntimeError(f"Expected a MetaHuman Character at {path}.")
    return asset


def apply_appearance(unreal, subsystem, character, spec):
    if spec.get("face_width_scale", 1.0) != 1.0:
        landmarks = subsystem.get_face_landmarks(character=character)
        if not landmarks:
            raise RuntimeError("The character has no editable face landmarks.")
        # X is the lateral axis of the MetaHuman face model.
        lateral = [landmark.x for landmark in landmarks]
        center = (min(lateral) + max(lateral)) * 0.5
        scale_delta = spec["face_width_scale"] - 1.0
        deltas = [unreal.Vector((x - center) * scale_delta, 0.0, 0.0) for x in lateral]
        subsystem.translate_face_landmarks(character, list(range(len(landmarks))), deltas)
        subsystem.commit_face_state(character)

    if "eyes_tint" in spec:
        eyes = character.get_editor_property("eyes_settings")
        for side in ("eye_left", "eye_right"):
            eye = eyes.get_editor_property(side)
            iris = eye.iris
            iris.global_tint = unreal.LinearColor(*spec["eyes_tint"], 1.0)
            eye.iris = iris
            eyes.set_editor_property(side, eye)
        subsystem.commit_eyes_settings(character, eyes)

    if "under_eye_lightness" in spec:
        skin = character.get_editor_property("skin_settings")
        accents = skin.accents
        under_eye = accents.under_eye
        under_eye.lightness = spec["under_eye_lightness"]
        accents.under_eye = under_eye
        skin.accents = accents
        subsystem.commit_skin_settings(character, skin)

    if "hair_groom" in spec or "hair_whiteness" in spec:
        apply_hair(unreal, subsystem, character, spec.get("hair_groom"), spec.get("hair_whiteness"))


def apply_hair(unreal, subsystem, character, groom_path, whiteness):
    collection = subsystem.get_preview_collection(character)
    instance = collection.default_instance
    if groom_path:
        groom = unreal.load_asset(groom_path)
        if not isinstance(groom, unreal.MetaHumanWardrobeItem):
            raise RuntimeError(f"Expected a groom wardrobe item at '{groom_path}'.")
        key = collection.try_add_item_from_wardrobe_item("Hair", groom)
        if key is None or key == unreal.MetaHumanPaletteItemKey():
            raise RuntimeError(f"Could not add wardrobe item '{groom_path}'.")
        instance.set_single_slot_selection("Hair", key)
        subsystem.on_edit_preview_collection(character)
    if whiteness is None:
        return

    subsystem.assemble_for_preview(character=character)
    for entry in instance.get_slot_selection_data():
        selection = entry.selection
        if str(selection.slot_name) != "Hair":
            continue
        if selection.selected_item == unreal.MetaHumanPaletteItemKey():
            break
        path = unreal.MetaHumanPaletteItemPath(item_key=selection.selected_item)
        for parameter in instance.get_instance_parameters(item_path=path):
            if str(parameter.name) == "Whiteness":
                parameter.set_float(value=whiteness)
                subsystem.on_edit_preview_collection(character)
                return
    unreal.log_warning("The preset has no editable hair whiteness. Select a compatible groom in Creator.")


def assemble(unreal, subsystem, character, spec):
    request_textures = not subsystem.can_build_meta_human(character)
    if "face_texture_resolution" in spec:
        resolution = (
            unreal.RequestTextureResolution.RES4K if spec["face_texture_resolution"] == 4096
            else unreal.RequestTextureResolution.RES2K
        )
        skin = character.get_editor_property("skin_settings")
        sizes = skin.desired_texture_sources_resolutions
        face_maps = ("face_albedo", "face_normal", "face_cavity", "face_animated_maps")
        if any(getattr(sizes, field) != resolution for field in face_maps):
            for field in face_maps:
                setattr(sizes, field, resolution)
            skin.desired_texture_sources_resolutions = sizes
            subsystem.commit_skin_settings(character, skin)
            request_textures = True

    if not subsystem.can_build_meta_human(character):
        rig = unreal.MetaHumanCharacterAutoRiggingRequestParams(
            blocking=True,
            report_progress=False,
            rig_type=unreal.MetaHumanRigType.JOINTS_AND_BLEND_SHAPES,
        )
        subsystem.request_auto_rigging(character, rig)
        request_textures = True
    if request_textures:
        textures = unreal.MetaHumanCharacterTextureRequestParams(blocking=True, report_progress=False)
        subsystem.request_texture_sources(character, textures)
        if not unreal.EditorAssetLibrary.save_loaded_asset(character):
            raise RuntimeError(f"Could not save rig and texture changes for {character.get_path_name()}.")
    if not subsystem.can_build_meta_human(character, True):
        raise RuntimeError("MetaHuman is not ready to assemble. Check the Unreal log for texture and rig errors.")

    params = unreal.MetaHumanCharacterEditorBuildParameters()
    params.name_override = spec["name"]
    params.absolute_build_path = ASSEMBLED
    params.common_folder_path = COMMON
    if spec["assembly"] == "cine":
        params.pipeline_type = unreal.MetaHumanDefaultPipelineType.CINEMATIC
    else:
        params.pipeline_type = unreal.MetaHumanDefaultPipelineType.OPTIMIZED
        params.pipeline_quality = getattr(unreal.MetaHumanQualityLevel, spec["assembly"].upper())
    try:
        subsystem.build_meta_human(character, params)
    except RuntimeError as error:
        recover_ue58_reroute_links(unreal, error, spec["name"])


def recover_ue58_reroute_links(unreal, error, character_name):
    # UE 5.8 can remove a stock reroute during assembly without reconnecting its pins.
    # Only repair the known stock connections after verifying their source graphs.
    connections = {
        "CR_MetaHuman_HeadMovement_IK_Proc": ("Multiply.Result.Z", "RerouteNode_1.Value", "Add.C"),
        "Face_ControlBoard_CtrlRig": ("MathFloatAdd_6_1.Result", "RerouteNode_19_1.Value", "SetControlVector2D_1_1.Vector.X"),
    }
    known_errors = {}
    for rig_name, (output, reroute, destination) in connections.items():
        path = f"{COMMON}/Face/{rig_name}"
        known_errors[f"Cannot break link {output} -> {reroute} in package {path}"] = rig_name
        known_errors[f"Cannot break link {reroute} -> {destination} in package {path}"] = rig_name
    messages = [line.partition("Cannot break link ")[2] for line in str(error).splitlines() if line.strip()]
    messages = [f"Cannot break link {message}" for message in messages]
    if not messages or any(message not in known_errors for message in messages):
        raise error

    assets = unreal.EditorAssetLibrary
    if not assets.load_blueprint_class(f"{ASSEMBLED}/{character_name}/BP_{character_name}"):
        raise error

    for rig_name in sorted({known_errors[message] for message in messages}):
        output, reroute, destination = connections[rig_name]
        source = assets.load_asset(f"/MetaHumanCharacter/Face/{rig_name}")
        target = assets.load_asset(f"{COMMON}/Face/{rig_name}")
        source_model = rig_model_for_pins(source, output, destination)
        target_model = rig_model_for_pins(target, output, destination)
        if (
            not source_model.find_pin(reroute)
            or incoming_links(source_model, destination) != [reroute]
            or incoming_links(source_model, reroute) != [output]
        ):
            raise RuntimeError(f"Unexpected stock graph for '{rig_name}'.") from error
        existing_links = incoming_links(target_model, destination)
        if existing_links in ([output], [reroute]) and (
            existing_links == [output] or incoming_links(target_model, reroute) == [output]
        ):
            continue
        if existing_links or not target.get_controller(target_model).add_link(output, destination, False):
            raise RuntimeError(f"Could not restore the generated connection in '{rig_name}'.") from error
        target.recompile_vm()
        if incoming_links(target_model, destination) != [output] or not assets.save_loaded_asset(target, False):
            raise RuntimeError(f"Could not verify and save the generated connection in '{rig_name}'.") from error
        unreal.log_warning(f"Restored a stock Control Rig connection in {target.get_path_name()}.")


def rig_model_for_pins(rig, first, last):
    if rig is None:
        raise RuntimeError("Expected a Control Rig Blueprint.")
    models = [graph for graph in rig.get_all_models() if graph.find_pin(first) and graph.find_pin(last)]
    if len(models) != 1:
        raise RuntimeError(f"Expected one Control Rig graph with {first} and {last} in {rig.get_path_name()}.")
    return models[0]


def incoming_links(model, pin):
    return [source.get_pin_path() for source in model.find_pin(pin).get_linked_source_pins()]


def run_editor(unreal, spec, stage):
    assets = unreal.EditorAssetLibrary
    name = spec["name"]
    character_path = f"{AUTHORING}/MHC_{name}"
    blueprint_folder = f"{ASSEMBLED}/{name}"
    blueprint_path = f"{blueprint_folder}/BP_{name}"
    if stage != "author" and assets.does_directory_have_assets(blueprint_folder, recursive=True):
        raise RuntimeError(f"'{blueprint_folder}' already contains assets. Use a new character name for another build.")

    if stage == "assemble":
        character = assets.load_asset(character_path)
        if not isinstance(character, unreal.MetaHumanCharacter):
            raise RuntimeError(f"Author '{character_path}' before assembling.")
    else:
        if assets.does_asset_exist(character_path):
            raise RuntimeError(f"'{character_path}' already exists. Use the assemble stage or choose a new name.")
        preset = find_preset(unreal, spec["preset"])
        character = assets.duplicate_asset(preset.get_path_name(), character_path)
        if character is None:
            raise RuntimeError(f"Could not duplicate '{preset.get_path_name()}' into '{character_path}'.")

    subsystem = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not subsystem.try_add_object_to_edit(character):
        raise RuntimeError(f"Unable to edit '{character_path}'. Close its Creator tab and try again.")
    try:
        if stage != "assemble":
            apply_appearance(unreal, subsystem, character, spec)
            if not assets.save_loaded_asset(character, only_if_is_dirty=False):
                raise RuntimeError(f"Could not save '{character_path}'.")
            unreal.log(f"Authored {character_path}")
        if stage != "author":
            assemble(unreal, subsystem, character, spec)
            if not assets.does_asset_exist(blueprint_path) or not assets.save_directory(
                blueprint_folder, only_if_is_dirty=False, recursive=True
            ):
                raise RuntimeError(f"No verified Blueprint saved at '{blueprint_path}'. Check the Unreal log.")
            if not assets.save_directory(COMMON, only_if_is_dirty=True, recursive=True):
                raise RuntimeError(f"Could not save shared MetaHuman assets under '{COMMON}'.")
            if not assets.save_loaded_asset(character):
                raise RuntimeError(f"Could not save rigged character '{character_path}'.")
            unreal.log(f"Assembled {blueprint_path}")
    finally:
        subsystem.remove_object_to_edit(character)


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 3 and sys.argv[1] == "--validate":
        print(f"Valid character spec for {load_spec(Path(sys.argv[2]))['name']}")
    else:
        import unreal

        stage = os.environ.get("CHARACTER_GENERATOR_STAGE", "author")
        if stage not in {"author", "assemble", "all"}:
            raise ValueError(f"Unrecognized stage {stage!r}.")
        spec = load_spec(Path(os.environ.get("CHARACTER_GENERATOR_SPEC", PROJECT / "characters/commander.json")))
        run_editor(unreal, spec, stage)
        unreal.log("CharacterGenerator finished successfully")
