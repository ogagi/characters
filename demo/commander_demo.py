"""Build the commander demo or render its saved Sequencer timeline."""

import math
import os
import time
import wave
from pathlib import Path

import unreal as ue

PROJECT = Path(__file__).resolve().parents[1]
DEMO = "/Game/Demo/Actor500"
MAP = f"{DEMO}/L_CommanderDemo"
SEQUENCE = f"{DEMO}/LS_CommanderDemo"
COMMANDER = "/Game/MetaHumans/SpaceshipCommander"
ASSETS = ue.EditorAssetLibrary
TOOLS = ue.AssetToolsHelpers.get_asset_tools()
V = ue.Vector
FPS = 24


def require(value, message):
    if not value:
        raise RuntimeError(message)
    return value


def make_asset(name, cls, factory):
    return ASSETS.load_asset(f"{DEMO}/{name}") if ASSETS.does_asset_exist(f"{DEMO}/{name}") else require(
        TOOLS.create_asset(name, DEMO, cls, factory), f"Could not create {name}."
    )


def save(asset):
    require(ASSETS.save_loaded_asset(asset, False), f"Could not save {asset.get_name()}.")


def import_asset(filename, name, options=None):
    path = f"{DEMO}/{name}"
    if ASSETS.does_asset_exist(path):
        return ASSETS.load_asset(path)
    task = ue.AssetImportTask()
    task.filename = str(PROJECT / "demo" / filename)
    task.destination_path = DEMO
    task.destination_name = name
    task.automated = True
    task.save = True
    if options:
        task.options = options
    TOOLS.import_asset_tasks([task])
    require(task.imported_object_paths, f"Could not import {filename}.")
    return require(ASSETS.load_asset(task.imported_object_paths[0]), f"Could not load {filename}.")


def solve_dialogue():
    sound = import_asset("commander-actor500.wav", "commander_actor")
    capture = make_asset("CD_Actor", ue.FootageCaptureData, ue.FootageCaptureDataFactory())
    video = make_asset("IMS_Actor", ue.ImgMediaSource, ue.ImgMediaSourceFactoryNew())
    video.set_sequence_path("./Movies/CommanderTake500")
    video.set_editor_property("frame_rate_override", ue.FrameRate(30,1))
    capture.set_editor_property("image_sequences", [video])
    capture.set_editor_property("metadata", capture.metadata)
    capture.metadata.frame_rate = 30
    save(video)
    save(capture)
    performance = make_asset("MHP_Actor", ue.MetaHumanPerformance, ue.MetaHumanPerformanceFactoryNew())
    performance.set_editor_property("input_type", ue.DataInputType.MONO_FOOTAGE)
    performance.set_editor_property("footage_capture_data", capture)
    face = require(ASSETS.load_asset(f"{COMMANDER}/Face/SKM_MHC_SpaceshipCommander_FaceMesh"), "Missing face.")
    performance.set_editor_property("visualization_object", face)
    cached = ASSETS.load_asset(f"{DEMO}/AS_Actor") if ASSETS.does_asset_exist(f"{DEMO}/AS_Actor") else None
    if cached:
        serious_path = f"{DEMO}/AS_ActorSerious"
        serious = ASSETS.load_asset(serious_path) if ASSETS.does_asset_exist(serious_path) else require(
            ASSETS.duplicate_asset(f"{DEMO}/AS_Actor", serious_path), "Could not copy the solved performance.")
        for side in ("L", "R"):
            name = f"CTRL_expressions_mouthCornerPull{side}"
            times, values = ue.AnimationLibrary.get_float_keys(cached, name)
            if times:
                edited = [v * (1 - .9 * min(1., max(0., (t - 15.6) / 1.0))) for t, v in zip(times, values)]
                ue.AnimationLibrary.add_float_curve_keys(serious, name, times, edited)
                _, checked = ue.AnimationLibrary.get_float_keys(serious, name)
                ue.log(f"COMMANDER_SERIOUS {name} {len(checked)} keys")
        save(serious)
        return sound, serious, min(math.ceil(serious.get_play_length() * FPS), 424)
    performance.set_blocking_processing(True)
    result = performance.start_pipeline()
    require(result == ue.StartPipelineErrorType.NONE, f"Mono video solve failed: {result}")
    export = ue.MetaHumanPerformanceExportAnimationSettings()
    export.show_export_dialog = False
    export.asset_name = "AS_Actor"
    export.package_path = DEMO
    export.target_skeleton_or_skeletal_mesh = face
    export.enable_head_movement = True
    animation = require(ue.MetaHumanPerformanceExportUtils.export_animation_sequence(performance, export), "Mono video export failed")
    save(performance)
    save(animation)
    return sound, animation, math.ceil(animation.get_play_length() * FPS)


def facing(face):
    head = face.get_socket_location("head")
    left = face.get_socket_location("FACIAL_L_Eye")
    right = face.get_socket_location("FACIAL_R_Eye")
    eyes = (left + right) * 0.5
    forward = eyes - head
    forward.z = 0
    if forward.length() < 1:
        raise RuntimeError(f"Could not orient the camera from head {head}, eyes {left}, {right}.")
    forward = forward * (1.0 / forward.length())
    return eyes, forward, V(-forward.y, forward.x, 0)


def animation_track(binding, animation, end_frame):
    section = binding.add_track(ue.MovieSceneSkeletalAnimationTrack).add_section()
    params = section.params
    params.animation = animation
    params.force_custom_mode = True
    section.params = params
    section.set_range(0, end_frame)


def reference_face(actor, face):
    mat = ue.MaterialEditingLibrary
    skin_texture = import_asset("look/HeatherVNeck.png", "T_CommanderSkin_Heather")
    skin_slot = face.get_material_index("head_LOD1_shader_shader")
    require(skin_slot >= 0, "Could not identify the close-up skin material slot.")
    skin = require(ASSETS.load_asset(f"{COMMANDER}/Face/Materials/MI_Face_Skin_Baked_LOD1"),
                   "Missing the original close-up skin material.")
    mat.set_material_instance_texture_parameter_value(skin, "Basecolor Baked", skin_texture)
    require(mat.get_material_instance_texture_parameter_value(skin, "Basecolor Baked") == skin_texture,
            "Could not bind the painted skin texture.")
    save(skin)
    face.set_material(skin_slot, skin)
    ue.log(f"COMMANDER_SKIN_SLOT {skin_slot}")
    for groom in actor.get_components_by_class(ue.GroomComponent):
        materials = groom.get_materials()
        if groom.get_name() in ("Beard", "Mustache") or any(
            material and "Soulpatch" in material.get_name() for material in materials
        ):
            groom.set_visibility(False)
            continue
        for slot, source in enumerate(materials):
            if not source or "Hair_S_Messy" not in source.get_name():
                continue
            if isinstance(source, ue.MaterialInstanceDynamic):
                source = source.get_editor_property("parent")
            hair = make_asset(f"MI_SilverHair_{slot}", ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew())
            mat.set_material_instance_parent(hair, source)
            mat.set_material_instance_scalar_parameter_value(hair, "WhiteAmount", .55)
            require(abs(mat.get_material_instance_scalar_parameter_value(hair, "WhiteAmount") - .55) < .001,
                    "Could not bind the silver hair setting.")
            save(hair)
            groom.set_material(slot, hair)
            ue.log(f"COMMANDER_SILVER_HAIR {slot} {source.get_name()}")


def build_scene():
    sound, speech, end_frame = solve_dialogue()
    levels = ue.get_editor_subsystem(ue.LevelEditorSubsystem)
    actors = ue.get_editor_subsystem(ue.EditorActorSubsystem)
    if ASSETS.does_asset_exist(MAP):
        require(levels.load_level(MAP), "Could not open the existing demo level.")
        for actor in actors.get_all_level_actors():
            if actor.get_actor_label().startswith("Demo "):
                actors.destroy_actor(actor)
    else:
        require(levels.new_level(MAP), "Could not create the demo map.")

    def spawn(cls, label, pos, rot=ue.Rotator()):
        actor = require(actors.spawn_actor_from_class(cls, pos, rot), f"Could not spawn {label}.")
        actor.set_actor_label(f"Demo {label}")
        return actor

    bp = require(ASSETS.load_blueprint_class(f"{COMMANDER}/BP_SpaceshipCommander"), "Missing commander Blueprint.")
    actor = spawn(bp, "Commander", V())
    components = actor.get_components_by_class(ue.SkeletalMeshComponent)
    face = require(next((component for component in components if str(component.get_name()) == "Face"), None),
                   f"Could not identify Face among {[c.get_name() for c in components]}.")
    eyes, front, side = facing(face)
    reference_face(actor, face)
    ue.log(f"COMMANDER_HEAD eyes={eyes} forward={front}")
    mat = ue.MaterialEditingLibrary
    hidden = make_asset("M_HiddenGarment", ue.Material, ue.MaterialFactoryNew())
    hidden.set_editor_property("blend_mode", ue.BlendMode.BLEND_MASKED)
    if not mat.get_material_property_input_node(hidden, ue.MaterialProperty.MP_OPACITY_MASK):
        zero = mat.create_material_expression(hidden, ue.MaterialExpressionConstant, -160, 0)
        mat.connect_material_property(zero, "", ue.MaterialProperty.MP_OPACITY_MASK)
        mat.set_material_usage(hidden, ue.MaterialUsage.MATUSAGE_SKELETAL_MESH)
        mat.recompile_material(hidden)
        save(hidden)
    for component in actor.get_components_by_class(ue.SkeletalMeshComponent):
        if not component:
            continue
        for index, material in enumerate(component.get_materials()):
            if material and str(material.get_name()).endswith("_Shirt"):
                component.set_material(index, hidden)

    def rect(name, position, target, intensity, color, width, height):
        light = spawn(ue.RectLight, name, position, ue.MathLibrary.find_look_at_rotation(position, target))
        component = light.get_component_by_class(ue.RectLightComponent)
        component.set_intensity(intensity)
        component.set_light_color(ue.LinearColor(*color, 1))
        component.set_source_width(width)
        component.set_source_height(height)

    rect("Warm key", eyes + front * 110 - side * 62 + V(0, 0, 52), eyes, 1030, (1, .87, .75), 99, 112)
    rect("Cool fill", eyes + front * 120 + side * 79 + V(0, 0, 18), eyes, 485, (.79, .86, 1), 120, 124)
    rect("Edge light", eyes - front * 59 + side * 78 + V(0, 0, 50), eyes, 850, (.72, .74, 1), 70, 85)

    background = make_asset("M_DemoBackdrop", ue.Material, ue.MaterialFactoryNew())
    if not ue.MaterialEditingLibrary.get_material_property_input_node(background, ue.MaterialProperty.MP_BASE_COLOR):
        mat = ue.MaterialEditingLibrary
        tint = mat.create_material_expression(background, ue.MaterialExpressionConstant3Vector, -400, 0)
        tint.constant = ue.LinearColor(.055, .059, .064, 1)
        mat.connect_material_property(tint, "", ue.MaterialProperty.MP_BASE_COLOR)
        roughness = mat.create_material_expression(background, ue.MaterialExpressionConstant, -400, 200)
        roughness.r = .9
        mat.connect_material_property(roughness, "", ue.MaterialProperty.MP_ROUGHNESS)
        mat.recompile_material(background)
        save(background)
    wall_pos = eyes - front * 230
    wall_rot = ue.MathLibrary.find_look_at_rotation(wall_pos, eyes)
    wall = spawn(ue.StaticMeshActor, "Backdrop", wall_pos, wall_rot)
    mesh = wall.static_mesh_component
    mesh.set_static_mesh(ASSETS.load_asset("/Engine/BasicShapes/Cube"))
    mesh.set_material(0, background)
    wall.set_actor_scale3d(V(.1, 12, 12))
    rect("Backdrop wash", eyes - front * 110 - side * 80 + V(0, 0, 35), wall_pos, 750,
         (.84, .88, 1), 95, 120)

    exposure = spawn(ue.PostProcessVolume, "Exposure", V())
    exposure.unbound = True
    settings = exposure.settings
    settings.set_editor_property("override_auto_exposure_method", True)
    settings.auto_exposure_method = ue.AutoExposureMethod.AEM_MANUAL
    settings.set_editor_property("override_auto_exposure_apply_physical_camera_exposure", True)
    settings.auto_exposure_apply_physical_camera_exposure = False
    settings.set_editor_property("override_auto_exposure_bias", True)
    settings.auto_exposure_bias = -6.95
    exposure.settings = settings

    seq = make_asset("LS_CommanderDemo", ue.LevelSequence, ue.LevelSequenceFactoryNew())
    # A retry replaces only bindings and tracks owned by this demo.
    for binding in seq.get_bindings():
        binding.remove()
    for track in seq.get_tracks():
        seq.remove_track(track)
    seq.set_display_rate(ue.FrameRate(FPS, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(end_frame)
    actor_binding = seq.add_possessable(actor)
    face_binding = seq.add_possessable(face)
    face_binding.set_parent(actor_binding)
    animation_track(face_binding, speech, end_frame)
    editor = ue.get_editor_subsystem(ue.UnrealEditorSubsystem)
    bound = ue.SequencerTools.get_bound_objects(editor.get_editor_world(), seq, [face_binding], seq.get_playback_range())
    ue.log(f"COMMANDER_BOUND_FACE {bound}")
    curves = ue.AnimationLibrary.get_animation_curve_names(speech, ue.RawCurveTrackTypes.RCT_FLOAT)
    for name in curves:
        if any(token in str(name).lower() for token in ("jawopen", "eyeblink")):
            _, values = ue.AnimationLibrary.get_float_keys(speech, name)
            ue.log(f"COMMANDER_CURVE {name} max={max(values, default=0):.3f}")
    audio = seq.add_track(ue.MovieSceneAudioTrack).add_section()
    audio.set_sound(sound)
    audio.set_range(0, end_frame)

    guide = [
        (0, eyes + front * 185 - side * 10 + V(0, 0, -1), eyes + V(0, 0, -3.4)),
        (256, eyes + front * 185 - side * 10 + V(0, 0, -1), eyes + V(0, 0, -3.4)),
        (end_frame - 1, eyes + front * 170 - side * 8 + V(0, 0, -1), eyes + V(0, 0, -3)),
    ]
    opening_angle = ue.MathLibrary.find_look_at_rotation(guide[0][1], guide[0][2])
    camera = spawn(ue.CineCameraActor, "Camera", guide[0][1], opening_angle)
    lens = camera.get_cine_camera_component()
    lens.current_focal_length = 94.0
    focus_settings = lens.focus_settings
    focus_settings.focus_method = ue.CameraFocusMethod.DISABLE
    lens.focus_settings = focus_settings
    filmback = lens.filmback
    filmback.sensor_width = 13.5
    filmback.sensor_height = 20.25
    lens.filmback = filmback
    camera_binding = seq.add_possessable(camera)
    transform = camera_binding.add_track(ue.MovieScene3DTransformTrack).add_section()
    transform.set_range(0, end_frame)
    channels = transform.get_all_channels()
    for frame_number, position, focus in guide:
        angle = ue.MathLibrary.find_look_at_rotation(position, focus)
        for channel, value in zip(channels, (position.x, position.y, position.z, angle.roll, angle.pitch, angle.yaw)):
            channel.add_key(ue.FrameNumber(frame_number), value, interpolation=ue.MovieSceneKeyInterpolation.AUTO)
    cut = seq.add_track(ue.MovieSceneCameraCutTrack).add_section()
    cut.set_camera_binding_id(seq.get_binding_id(camera_binding))
    cut.set_range(0, end_frame)
    editor.set_level_viewport_camera_info(guide[0][1], opening_angle)
    save(seq)
    require(levels.save_current_level(), "Could not save the demo map.")
    ue.log(f"COMMANDER_SCENE_OK {end_frame} frames")


def render(mode):
    global executor, render_tick
    sequence = require(ASSETS.load_asset(SEQUENCE), "Build the demo before rendering.")
    subsystem = ue.get_editor_subsystem(ue.MoviePipelineQueueSubsystem)
    queue = subsystem.get_queue()
    queue.delete_all_jobs()
    job = queue.allocate_new_job(ue.MoviePipelineExecutorJob)
    job.job_name = "Spaceship Commander"
    job.map = ue.SoftObjectPath(f"{MAP}.L_CommanderDemo")
    job.sequence = ue.SoftObjectPath(sequence.get_path_name())
    config = job.get_configuration()
    output = config.find_or_add_setting_by_class(ue.MoviePipelineOutputSetting)
    out = PROJECT / "Saved/CommanderDemo" / f"{mode}-{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    output.output_directory = ue.DirectoryPath(out.as_posix())
    output.file_name_format = "frame_{frame_number}"
    output.zero_pad_frame_numbers = 4
    output.output_resolution = ue.IntPoint(480, 720) if mode == "pilot" else ue.IntPoint(1080, 1620)
    if mode == "pilot":
        output.use_custom_playback_range = True
        output.custom_start_frame = 38
        output.custom_end_frame = 50
    config.find_or_add_setting_by_class(ue.MoviePipelineDeferredPassBase)
    config.find_or_add_setting_by_class(ue.MoviePipelineImageSequenceOutput_PNG)
    aa = config.find_or_add_setting_by_class(ue.MoviePipelineAntiAliasingSetting)
    aa.temporal_sample_count = 1 if mode == "pilot" else 4
    aa.engine_warm_up_count = 16
    aa.render_warm_up_count = 16
    executor = ue.MoviePipelinePIEExecutor(subsystem)
    executor.set_is_rendering_offscreen(True)

    expected = 12 if mode == "pilot" else sequence.get_playback_end() - sequence.get_playback_start()
    started_at = time.monotonic()

    def check_completion(_delta_seconds):
        if time.monotonic() - started_at < 2 or subsystem.is_rendering():
            return
        ue.unregister_slate_post_tick_callback(render_tick)
        files = list(out.glob("*.png"))
        success = len(files) == expected and all(file.stat().st_size > 0 for file in files)
        ue.log(f"COMMANDER_RENDER_DONE {mode} success={success} frames={len(files)} output={out}")
        (out / "status.txt").write_text("ok" if success else "failed", encoding="utf-8")
        ue.SystemLibrary.quit_editor()

    ue.EditorPythonScripting.set_keep_python_script_alive(True)
    subsystem.render_queue_with_executor_instance(executor)
    render_tick = ue.register_slate_post_tick_callback(check_completion)


phase = os.environ.get("COMMANDER_DEMO_PHASE", "build")
if phase == "build":
    build_scene()
elif phase in {"pilot", "final"}:
    render(phase)
else:
    raise ValueError(f"Unknown demo phase {phase!r}.")


















