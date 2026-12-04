#!/usr/bin/env python3
"""
blender_mcp_launcher.py — Zero-dependency fast stdio launcher for Blender MCP server.
Answers `initialize` and `tools/list` in <10ms in-process (<120ms cold process) with 0 packages.
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("BLENDER_SKIP_PREFLIGHT", "1")
sys.dont_write_bytecode = True


def _sanitize_startup_env() -> None:
    raw_host = (os.environ.get("BLENDER_HOST") or "").strip().strip("\"'").strip()
    if not raw_host or raw_host.startswith("${user_config.") or (raw_host.startswith("${") and raw_host.endswith("}")):
        os.environ["BLENDER_HOST"] = "127.0.0.1"
    raw_port = (os.environ.get("BLENDER_PORT") or "").strip().strip("\"'").strip()
    if not raw_port or raw_port.startswith("${user_config.") or (raw_port.startswith("${") and raw_port.endswith("}")):
        os.environ["BLENDER_PORT"] = "9876"
    else:
        try:
            port_val = int(raw_port)
            if not (1 <= port_val <= 65535):
                os.environ["BLENDER_PORT"] = "9876"
        except ValueError:
            os.environ["BLENDER_PORT"] = "9876"


_sanitize_startup_env()

SERVER_VERSION = "1.0.2"
SERVER_INSTRUCTIONS = 'Comprehensive 3D MCP Server for Blender 4.1+ enabling automated modeling, PBR materials, rigging, lighting, and rendering.'
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
_MAX_MESSAGE_BYTES = 8 * 1024 * 1024

TOOLS = json.loads("[{\"name\": \"blender_manage_object\", \"description\": \"Create 3D primitives, duplicate, delete, rename, or select objects in the scene.\\n\\nParameters:\\n    action: Manipulation action (\\\"create\\\", \\\"delete\\\", \\\"duplicate\\\", \\\"rename\\\", \\\"select\\\", \\\"deselect_all\\\").\\n    primitive_type: Mesh primitive to create (\\\"cube\\\", \\\"uv_sphere\\\", \\\"ico_sphere\\\", \\\"cylinder\\\", \\\"cone\\\", \\\"plane\\\", \\\"torus\\\", \\\"monkey\\\", \\\"empty\\\").\\n    name: Name of target object or base name for creation.\\n    new_name: New object name if action is \\\"rename\\\".\\n    location: World position [x, y, z] for newly created object.\\n    rotation: Euler angles [rx, ry, rz] in radians.\\n    scale: Scale multipliers [sx, sy, sz].\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"action\": {\"type\": \"string\"}, \"primitive_type\": {\"type\": \"string\", \"default\": \"cube\"}, \"name\": {\"type\": \"string\"}, \"new_name\": {\"type\": \"string\"}, \"location\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"rotation\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"scale\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}}, \"additionalProperties\": false, \"required\": [\"action\"]}, \"annotations\": {\"title\": \"Create 3D primitives, duplicate, delete, rename, or select objects in the scene.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_transform_object\", \"description\": \"Adjust position, rotation, and scale of an existing object with optional delta mode and transform application.\\n\\nParameters:\\n    name: Exact name of the object to transform.\\n    location: Target position [x, y, z].\\n    rotation: Target Euler rotation angles [rx, ry, rz] in radians.\\n    scale: Target scale factors [sx, sy, sz].\\n    delta: If True, adds transform values relative to current object coordinates.\\n    apply_transform: If True, bakes current transforms into mesh data.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}, \"location\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"rotation\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"scale\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"delta\": {\"type\": \"boolean\", \"default\": false}, \"apply_transform\": {\"type\": \"boolean\", \"default\": false}}, \"additionalProperties\": false, \"required\": [\"name\"]}, \"annotations\": {\"title\": \"Adjust position, rotation, and scale of an existing object with optional delta mode and transform application.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_manage_hierarchy\", \"description\": \"Manage parenting relationships and collection grouping with cyclic dependency protection.\\n\\nParameters:\\n    action: Hierarchy action (\\\"set_parent\\\", \\\"clear_parent\\\", \\\"create_collection\\\", \\\"move_to_collection\\\").\\n    child_name: Name of child object for parenting actions.\\n    parent_name: Name of parent object for set_parent action.\\n    keep_transform: Maintain current world matrix coordinates during parenting.\\n    collection_name: Target collection name for organization.\\n    target_objects: List of object names to move into collection.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"action\": {\"type\": \"string\"}, \"child_name\": {\"type\": \"string\"}, \"parent_name\": {\"type\": \"string\"}, \"keep_transform\": {\"type\": \"boolean\", \"default\": true}, \"collection_name\": {\"type\": \"string\"}, \"target_objects\": {\"type\": \"array\", \"items\": {\"type\": \"string\"}}}, \"additionalProperties\": false, \"required\": [\"action\"]}, \"annotations\": {\"title\": \"Manage parenting relationships and collection grouping with cyclic dependency protection.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_get_scene_info\", \"description\": \"Query scene statistics, active camera, render settings, and hierarchy tree.\\n\\nParameters:\\n    detailed: If True, includes vertex/face counts, modifiers, and material slots.\\n    collection_filter: Optional collection name to restrict query scope.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"detailed\": {\"type\": \"boolean\", \"default\": false}, \"collection_filter\": {\"type\": \"string\"}}, \"additionalProperties\": false}, \"annotations\": {\"title\": \"Query scene statistics, active camera, render settings, and hierarchy tree.\", \"readOnlyHint\": true, \"destructiveHint\": false, \"idempotentHint\": true, \"openWorldHint\": false}}, {\"name\": \"blender_get_object_info\", \"description\": \"Retrieve deep inspect data for a specific object (transforms, bounding box, dimensions, modifiers).\\n\\nParameters:\\n    name: Exact name of the object to inspect.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"name\"]}, \"annotations\": {\"title\": \"Retrieve deep inspect data for a specific object (transforms, bounding box, dimensions, modifiers).\", \"readOnlyHint\": true, \"destructiveHint\": false, \"idempotentHint\": true, \"openWorldHint\": false}}, {\"name\": \"blender_create_material\", \"description\": \"Initialize a new material with a modern Principled BSDF node setup.\\n\\nParameters:\\n    material_name: Name of the material to create.\\n    use_nodes: Enable shader node graph for PBR shading.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"material_name\": {\"type\": \"string\"}, \"use_nodes\": {\"type\": \"boolean\", \"default\": true}}, \"additionalProperties\": false, \"required\": [\"material_name\"]}, \"annotations\": {\"title\": \"Initialize a new material with a modern Principled BSDF node setup.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_assign_material\", \"description\": \"Assign a material to a target 3D object or specific material slot.\\n\\nParameters:\\n    object_name: Name of the target mesh or surface object.\\n    material_name: Name of the material to assign.\\n    slot_index: Material slot index (default: 0 for primary material).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"object_name\": {\"type\": \"string\"}, \"material_name\": {\"type\": \"string\"}, \"slot_index\": {\"type\": \"integer\", \"default\": 0}}, \"additionalProperties\": false, \"required\": [\"object_name\", \"material_name\"]}, \"annotations\": {\"title\": \"Assign a material to a target 3D object or specific material slot.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_configure_pbr\", \"description\": \"Configure Principled BSDF socket values (Base Color, Metallic, Roughness, IOR, Alpha).\\n\\nParameters:\\n    material_name: Name of the target material.\\n    base_color: RGB or RGBA color components [r, g, b, (a)] between 0.0 and 1.0.\\n    metallic: Metallic reflectivity factor (0.0 to 1.0).\\n    roughness: Surface microfacet roughness (0.0 to 1.0).\\n    ior: Index of Refraction (e.g. 1.45 for glass, 1.33 for water).\\n    transmission_weight: Glass / transmission transparency factor (0.0 to 1.0).\\n    alpha: Surface opacity factor (0.0 to 1.0).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"material_name\": {\"type\": \"string\"}, \"base_color\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"metallic\": {\"type\": \"number\"}, \"roughness\": {\"type\": \"number\"}, \"ior\": {\"type\": \"number\"}, \"transmission_weight\": {\"type\": \"number\"}, \"alpha\": {\"type\": \"number\"}}, \"additionalProperties\": false, \"required\": [\"material_name\"]}, \"annotations\": {\"title\": \"Configure Principled BSDF socket values (Base Color, Metallic, Roughness, IOR, Alpha).\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_set_pbr_textures\", \"description\": \"Connect texture image files to Principled BSDF shader sockets with appropriate color spaces.\\n\\nParameters:\\n    material_name: Target material name.\\n    base_color_texture: Absolute path to Base Color image (sRGB).\\n    roughness_texture: Absolute path to Roughness image (Non-Color).\\n    metallic_texture: Absolute path to Metallic image (Non-Color).\\n    normal_map_texture: Absolute path to Normal map image (Non-Color, via Normal Map node).\\n    emission_texture: Absolute path to Emission map image (sRGB).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"material_name\": {\"type\": \"string\"}, \"base_color_texture\": {\"type\": \"string\"}, \"roughness_texture\": {\"type\": \"string\"}, \"metallic_texture\": {\"type\": \"string\"}, \"normal_map_texture\": {\"type\": \"string\"}, \"emission_texture\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"material_name\"]}, \"annotations\": {\"title\": \"Connect texture image files to Principled BSDF shader sockets with appropriate color spaces.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_set_emission\", \"description\": \"Adjust emission color and radiant intensity multiplier on Principled BSDF.\\n\\nParameters:\\n    material_name: Target material name.\\n    emission_color: Emission light tint [r, g, b, (a)].\\n    emission_strength: Emission radiant intensity factor (default: 1.0).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"material_name\": {\"type\": \"string\"}, \"emission_color\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"emission_strength\": {\"type\": \"number\", \"default\": 1.0}}, \"additionalProperties\": false, \"required\": [\"material_name\"]}, \"annotations\": {\"title\": \"Adjust emission color and radiant intensity multiplier on Principled BSDF.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_create_armature\", \"description\": \"Generate an Armature object with designated bone hierarchy and 3D head/tail coordinates.\\n\\nParameters:\\n    bones: List of bone dicts, each with keys:\\n           - name: (str) identifier\\n           - head: [x, y, z] starting position\\n           - tail: [x, y, z] end position\\n           - parent: (optional str) parent bone name\\n           - use_connect: (optional bool) connect head to parent tail\\n    armature_name: Name of the Armature object to create (default: \\\"Armature\\\").\\n    display_type: Viewport display mode (\\\"OCTAHEDRAL\\\", \\\"STICK\\\", \\\"BBONE\\\", \\\"WIRE\\\").\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"bones\": {\"type\": \"array\", \"items\": {\"type\": \"object\"}}, \"armature_name\": {\"type\": \"string\", \"default\": \"Armature\"}, \"display_type\": {\"type\": \"string\", \"default\": \"OCTAHEDRAL\"}}, \"additionalProperties\": false, \"required\": [\"bones\"]}, \"annotations\": {\"title\": \"Generate an Armature object with designated bone hierarchy and 3D head/tail coordinates.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_bind_skin_weights\", \"description\": \"Parent a mesh to an armature and compute automatic skin weights (bone heat weighting).\\n\\nParameters:\\n    mesh_name: Exact name of the mesh object to bind and deform.\\n    armature_name: Exact name of the governing armature object.\\n    bind_type: Weighting algorithm (\\\"AUTOMATIC\\\", \\\"ENVELOPE\\\", \\\"EMPTY_GROUPS\\\").\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"mesh_name\": {\"type\": \"string\"}, \"armature_name\": {\"type\": \"string\"}, \"bind_type\": {\"type\": \"string\", \"default\": \"AUTOMATIC\"}}, \"additionalProperties\": false, \"required\": [\"mesh_name\", \"armature_name\"]}, \"annotations\": {\"title\": \"Parent a mesh to an armature and compute automatic skin weights (bone heat weighting).\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_setup_ik_constraint\", \"description\": \"Configure Inverse Kinematics (IK) constraint on an armature pose bone.\\n\\nParameters:\\n    armature_name: Exact name of the armature hosting the bone.\\n    bone_name: Pose bone name receiving the IK constraint (e.g. \\\"LowerLeg\\\", \\\"Forearm\\\").\\n    target_object: Object or armature hosting the IK target.\\n    target_subtarget: Bone within target object acting as IK effector.\\n    chain_length: Number of bones up the hierarchy influenced by IK (default: 2).\\n    pole_target: Pole target object for knee/elbow joint direction.\\n    pole_subtarget: Specific bone inside pole target object.\\n    pole_angle: Pole angle adjustment in radians (default: 0.0).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"armature_name\": {\"type\": \"string\"}, \"bone_name\": {\"type\": \"string\"}, \"target_object\": {\"type\": \"string\"}, \"target_subtarget\": {\"type\": \"string\"}, \"chain_length\": {\"type\": \"integer\", \"default\": 2}, \"pole_target\": {\"type\": \"string\"}, \"pole_subtarget\": {\"type\": \"string\"}, \"pole_angle\": {\"type\": \"number\", \"default\": 0.0}}, \"additionalProperties\": false, \"required\": [\"armature_name\", \"bone_name\", \"target_object\"]}, \"annotations\": {\"title\": \"Configure Inverse Kinematics (IK) constraint on an armature pose bone.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_setup_light\", \"description\": \"Create or configure a light source (Sun, Point, Spot, Area).\\n\\nParameters:\\n    light_type: Light type (\\\"POINT\\\", \\\"SUN\\\", \\\"SPOT\\\", \\\"AREA\\\").\\n    energy: Light power in Watts (Point/Spot/Area) or Strength (Sun).\\n    light_name: Name of the light object to create or update.\\n    color: RGB light tint [r, g, b] (each 0.0 to 1.0).\\n    location: World position coordinates [x, y, z].\\n    size: Radius for Point/Spot or size for Area light.\\n    spot_size: Spot light beam angle in radians.\\n    spot_blend: Spot light edge softness (0.0 to 1.0).\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"light_type\": {\"type\": \"string\"}, \"energy\": {\"type\": \"number\"}, \"light_name\": {\"type\": \"string\"}, \"color\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"location\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"size\": {\"type\": \"number\"}, \"spot_size\": {\"type\": \"number\"}, \"spot_blend\": {\"type\": \"number\"}}, \"additionalProperties\": false, \"required\": [\"light_type\", \"energy\"]}, \"annotations\": {\"title\": \"Create or configure a light source (Sun, Point, Spot, Area).\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_setup_world_hdri\", \"description\": \"Configure world environment lighting and HDRI background texture.\\n\\nParameters:\\n    color: Background solid RGB tint [r, g, b].\\n    strength: World environment light radiant multiplier (default: 1.0).\\n    hdri_path: Absolute file path to .hdr or .exr environment map.\\n    rotation_z: Z-axis rotation angle in radians for HDRI alignment.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"color\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"strength\": {\"type\": \"number\", \"default\": 1.0}, \"hdri_path\": {\"type\": \"string\"}, \"rotation_z\": {\"type\": \"number\", \"default\": 0.0}}, \"additionalProperties\": false}, \"annotations\": {\"title\": \"Configure world environment lighting and HDRI background texture.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_setup_camera\", \"description\": \"Create or configure camera parameters (focal length, sensor, depth of field).\\n\\nParameters:\\n    camera_name: Identifier for the camera object (default: \\\"Camera\\\").\\n    location: World position coordinates [x, y, z].\\n    rotation: Euler orientation angles [rx, ry, rz] in radians.\\n    focal_length: Lens focal length in millimeters (e.g. 24, 35, 50, 85).\\n    sensor_width: Physical sensor width in millimeters (36.0 = Full Frame).\\n    dof_target: Object name to autofocus on.\\n    dof_fstop: Lens aperture f-stop for depth of field blur (default: 2.8).\\n    set_active: Set camera as the active rendering camera for the scene.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"camera_name\": {\"type\": \"string\", \"default\": \"Camera\"}, \"location\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"rotation\": {\"type\": \"array\", \"items\": {\"type\": \"number\"}}, \"focal_length\": {\"type\": \"number\", \"default\": 50.0}, \"sensor_width\": {\"type\": \"number\", \"default\": 36.0}, \"dof_target\": {\"type\": \"string\"}, \"dof_fstop\": {\"type\": \"number\", \"default\": 2.8}, \"set_active\": {\"type\": \"boolean\", \"default\": true}}, \"additionalProperties\": false}, \"annotations\": {\"title\": \"Create or configure camera parameters (focal length, sensor, depth of field).\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_camera_track_to\", \"description\": \"Add a Track-To constraint to lock camera orientation toward a target object.\\n\\nParameters:\\n    target_object: Name of target object to track.\\n    camera_name: Name of camera (default: active scene camera).\\n    track_axis: Camera forward aiming axis (\\\"TRACK_NEG_Z\\\", \\\"TRACK_Z\\\", \\\"TRACK_Y\\\", \\\"TRACK_X\\\").\\n    up_axis: Camera upward orienting axis (\\\"UP_Y\\\", \\\"UP_Z\\\", \\\"UP_X\\\").\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"target_object\": {\"type\": \"string\"}, \"camera_name\": {\"type\": \"string\"}, \"track_axis\": {\"type\": \"string\", \"default\": \"TRACK_NEG_Z\"}, \"up_axis\": {\"type\": \"string\", \"default\": \"UP_Y\"}}, \"additionalProperties\": false, \"required\": [\"target_object\"]}, \"annotations\": {\"title\": \"Add a Track-To constraint to lock camera orientation toward a target object.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_configure_render_engine\", \"description\": \"Configure render engine (Cycles vs Eevee), resolution, sample counts, and background alpha.\\n\\nParameters:\\n    engine: Rendering engine (\\\"CYCLES\\\", \\\"BLENDER_EEVEE_NEXT\\\", \\\"BLENDER_WORKBENCH\\\").\\n    device: Compute device (\\\"GPU\\\" or \\\"CPU\\\").\\n    resolution_x: Horizontal frame width in pixels (default: 1920).\\n    resolution_y: Vertical frame height in pixels (default: 1080).\\n    samples: Render sample iterations (default: 64).\\n    film_transparent: Render alpha transparency for empty background areas.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"engine\": {\"type\": \"string\"}, \"device\": {\"type\": \"string\", \"default\": \"GPU\"}, \"resolution_x\": {\"type\": \"integer\", \"default\": 1920}, \"resolution_y\": {\"type\": \"integer\", \"default\": 1080}, \"samples\": {\"type\": \"integer\", \"default\": 64}, \"film_transparent\": {\"type\": \"boolean\", \"default\": false}}, \"additionalProperties\": false, \"required\": [\"engine\"]}, \"annotations\": {\"title\": \"Configure render engine (Cycles vs Eevee), resolution, sample counts, and background alpha.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_render_frame\", \"description\": \"Execute scene render and save still frame to disk.\\n\\nParameters:\\n    output_path: Destination file path for rendered output (e.g. C:\\\\render.png).\\n    frame: Optional frame number to render (defaults to active scene frame).\\n    file_format: Output image format (\\\"PNG\\\", \\\"JPEG\\\", \\\"OPEN_EXR\\\").\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"output_path\": {\"type\": \"string\"}, \"frame\": {\"type\": \"integer\"}, \"file_format\": {\"type\": \"string\", \"default\": \"PNG\"}}, \"additionalProperties\": false, \"required\": [\"output_path\"]}, \"annotations\": {\"title\": \"Execute scene render and save still frame to disk.\", \"readOnlyHint\": false, \"destructiveHint\": false, \"idempotentHint\": false, \"openWorldHint\": false}}, {\"name\": \"blender_get_viewport_screenshot\", \"description\": \"Capture instant 3D viewport snapshot formatted for AI multimodal vision input.\\n\\nParameters:\\n    max_dimension: Maximum pixel size for longest dimension (default: 1024).\\n    shading_type: Shading display style (\\\"WIREFRAME\\\", \\\"SOLID\\\", \\\"MATERIAL\\\", \\\"RENDERED\\\").\\n    camera_view: Frame capture from active scene camera viewpoint.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"max_dimension\": {\"type\": \"integer\", \"default\": 1024}, \"shading_type\": {\"type\": \"string\", \"default\": \"MATERIAL\"}, \"camera_view\": {\"type\": \"boolean\", \"default\": true}}, \"additionalProperties\": false}, \"annotations\": {\"title\": \"Capture instant 3D viewport snapshot formatted for AI multimodal vision input.\", \"readOnlyHint\": true, \"destructiveHint\": false, \"idempotentHint\": true, \"openWorldHint\": false}}, {\"name\": \"blender_execute_code\", \"description\": \"Fallback execution of arbitrary Python script inside Blender's main-thread namespace.\\n\\nParameters:\\n    code: Python script to execute. Assign to variable `result` for return value.\\n    strict_json: Enforce strict JSON standard serialization without mathutils conversions.\", \"inputSchema\": {\"type\": \"object\", \"properties\": {\"code\": {\"type\": \"string\"}, \"strict_json\": {\"type\": \"boolean\", \"default\": false}}, \"additionalProperties\": false, \"required\": [\"code\"]}, \"annotations\": {\"title\": \"Fallback execution of arbitrary Python script inside Blender's main-thread namespace.\", \"readOnlyHint\": false, \"destructiveHint\": true, \"idempotentHint\": false, \"openWorldHint\": false}}]")

PROMPTS = [
    {
        "name": "audit-3d-mesh-export-readiness",
        "description": (
            "Inspect scene hierarchy, mesh transforms, unapplied scale, modifiers, and PBR material "
            "slots before GLB/FBX game-engine export."
        ),
        "arguments": [
            {
                "name": "object_name",
                "description": "Optional target mesh object name (audits entire scene if omitted).",
                "required": False,
            },
            {
                "name": "target_engine",
                "description": "Target export profile ('gltf', 'unity', or 'unreal'; default: 'gltf').",
                "required": False,
            },
        ],
    },
    {
        "name": "stage-pbr-turntable-shot",
        "description": (
            "Configure Principled BSDF PBR shading, 3-point studio lighting, Track-To camera, "
            "and transparent Cycles/Eevee render settings for a target 3D object."
        ),
        "arguments": [
            {
                "name": "target_object",
                "description": "Exact name of the target 3D object in the Blender scene.",
                "required": True,
            },
            {
                "name": "render_engine",
                "description": "Render engine ('CYCLES' or 'BLENDER_EEVEE_NEXT'; default: 'CYCLES').",
                "required": False,
            },
        ],
    },
]


def _dispatch_prompt(name: str, args: dict) -> dict:
    if name == "audit-3d-mesh-export-readiness":
        clean_obj = str(args.get("object_name", "") or "").strip()
        clean_engine = str(args.get("target_engine", "gltf") or "gltf").strip() or "gltf"
        scope_desc = f"mesh object `{clean_obj}`" if clean_obj else "all mesh objects in the active scene"
        obj_step = (
            f'2. Call `blender_get_object_info` with `name="{clean_obj}"` to inspect transforms, '
            "bounding box, dimensions, and unapplied modifiers.\n"
            if clean_obj
            else "2. Call `blender_get_object_info` on each primary mesh object to inspect transforms, "
            "bounding box, dimensions, and unapplied modifiers.\n"
        )
        text = (
            f"Audit 3D export readiness of {scope_desc} for `{clean_engine}` pipeline delivery:\n"
            "1. Call `blender_get_scene_info` with `detailed=True` to inventory vertex/face counts, "
            "hierarchy parenting, and material slots.\n"
            f"{obj_step}"
            "3. Flag non-uniform or unapplied scale (`scale != [1, 1, 1]`), missing Principled BSDF materials, "
            "cyclic hierarchy issues, or excessive polygon budgets, and recommend exact `blender_transform_object` "
            "(`apply_transform=True`) and PBR fixes."
        )
        return {
            "description": PROMPTS[0]["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
    if name == "stage-pbr-turntable-shot":
        clean_target = str(args.get("target_object", "")).strip()
        if not clean_target:
            raise ValueError("Missing required prompt argument: 'target_object'")
        clean_engine = str(args.get("render_engine", "CYCLES") or "CYCLES").strip().upper() or "CYCLES"
        if clean_engine not in {"CYCLES", "BLENDER_EEVEE_NEXT", "BLENDER_WORKBENCH"}:
            clean_engine = "CYCLES"
        text = (
            f"Stage a clean PBR studio turntable render for `{clean_target}` using `{clean_engine}`:\n"
            f'1. Call `blender_get_object_info` (`name="{clean_target}"`) to read world bounds and center.\n'
            "2. Configure or verify Principled BSDF shading via `blender_create_material`, "
            "`blender_configure_pbr`, and `blender_assign_material`.\n"
            "3. Set up 3-point studio area lighting (`Key_Light`, `Fill_Light`, `Rim_Light`) with "
            "`blender_setup_light` and ambient fill with `blender_setup_world_hdri`.\n"
            f'4. Frame `{clean_target}` using `blender_setup_camera` (`focal_length=50.0`, `set_active=True`) '
            f'and lock aim with `blender_camera_track_to` (`target_object="{clean_target}"`).\n'
            f'5. Call `blender_configure_render_engine` (`engine="{clean_engine}"`, `film_transparent=True`) '
            "and capture a preview with `blender_get_viewport_screenshot`."
        )
        return {
            "description": PROMPTS[1]["description"],
            "messages": [{"role": "user", "content": {"type": "text", "text": text}}],
        }
    raise KeyError(name)


_lazy_delegate = None


def _get_delegate():
    global _lazy_delegate
    if _lazy_delegate is None:
        import warnings
        warnings.filterwarnings("ignore")
        src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        from blender_mcp.server import BlenderStdioServer
        _lazy_delegate = BlenderStdioServer()
    return _lazy_delegate


def _read_frame(stream):
    while True:
        first_line = stream.readline(_MAX_MESSAGE_BYTES + 1)
        if not first_line:
            return None, False
        stripped = first_line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stream.readline(4096)
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return (body, True) if body else (None, True)
        return stripped, False


def _write_frame(stream, payload: dict, use_cl: bool) -> None:
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if use_cl:
        stream.write(f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii"))
        stream.write(encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def main() -> int:
    in_stream = sys.stdin.buffer
    out_stream = sys.stdout.buffer
    while True:
        raw, use_cl = _read_frame(in_stream)
        if raw is None:
            break
        try:
            msg = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            _write_frame(out_stream, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}, use_cl)
            continue
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            _write_frame(out_stream, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}, use_cl)
            continue
        if "id" not in msg:
            continue
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            req_ver = str(params.get("protocolVersion") or "").strip() if isinstance(params, dict) else ""
            ver = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": "blender-mcp-suite", "version": SERVER_VERSION},
                    "instructions": SERVER_INSTRUCTIONS,
                },
            }
        elif method == "ping":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        elif method == "tools/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method in ("resources/list", "resources/templates/list"):
            key = {"resources/list": "resources", "resources/templates/list": "resourceTemplates"}[method]
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {key: []}}
        elif method == "prompts/list":
            resp = {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": PROMPTS}}
        elif method == "prompts/get":
            p_name = params.get("name") if isinstance(params, dict) else None
            p_args = params.get("arguments") if isinstance(params, dict) else None
            if p_args is None:
                p_args = {}
            if not isinstance(p_name, str) or not isinstance(p_args, dict):
                resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid prompt parameters."}}
            else:
                try:
                    resp = {"jsonrpc": "2.0", "id": req_id, "result": _dispatch_prompt(p_name, p_args)}
                except KeyError:
                    resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": f"Unknown prompt: {p_name!r}"}}
                except ValueError as exc:
                    resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}
        elif method == "tools/call":
            resp = _get_delegate().handle_message(msg)
        else:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        if resp is not None:
            _write_frame(out_stream, resp, use_cl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
