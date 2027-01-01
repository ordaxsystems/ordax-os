#!/usr/bin/env python3
"""A small game of our own in Godot's package format. make_pack.py OUT.pck METHOD

METHOD is the renderer it asks for: forward_plus (Vulkan) or gl_compatibility.
"""
import hashlib
from pathlib import Path
import struct
import sys

PROJECT = """config_version=5
[application]
config/name="Uma prova, com virgula"
run/main_scene="res://main.tscn"
[display]
window/size/viewport_width=640
window/size/viewport_height=360
[rendering]
renderer/rendering_method="%s"
"""
SCENE = """[gd_scene load_steps=2 format=3]
[ext_resource type="Script" path="res://main.gd" id="1"]
[node name="Main" type="Node3D"]
script = ExtResource("1")
"""
# A green cube; what the game sees of the computer goes to its own folder.
SCRIPT = """extends Node3D
var frames := 0
func _ready():
	var camera := Camera3D.new()
	camera.position.z = 3
	add_child(camera)
	var green := StandardMaterial3D.new()
	green.albedo_color = Color(0, 1, 0)
	green.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	var cube := MeshInstance3D.new()
	cube.mesh = BoxMesh.new()
	cube.material_override = green
	add_child(cube)
func _process(_delta):
	frames += 1
	if frames == 60:
		var starts := FileAccess.get_file_as_string("user://starts.txt").to_int() + 1
		FileAccess.open("user://starts.txt", FileAccess.WRITE).store_string(str(starts))
		print("PROVA method=%s display=%s sound=%s window=%s starts=%d editor=%s writable=%s choice=%s" % [
			RenderingServer.get_current_rendering_method(), DisplayServer.get_name(), AudioServer.get_driver_name(),
			DisplayServer.window_get_size(), starts, OS.has_feature("editor"),
			FileAccess.open("/app/test", FileAccess.WRITE) != null, ProjectSettings.get_setting("prova/escolha", "none")])
	if frames == 900:
		get_tree().quit()
"""


def pack(files: dict[str, bytes], version: tuple[int, int] = (4, 8)) -> bytes:
    head = b"GDPC" + struct.pack("<5IQ", 2, *version, 0, 0, 0) + bytes(64) + struct.pack("<I", len(files))
    size = len(head) + sum(4 + len(name) + -len(name) % 4 + 36 for name in files)
    index, body = b"", b""
    for name, data in files.items():
        path = name.encode() + bytes(-len(name) % 4)
        index += struct.pack("<I", len(path)) + path + struct.pack("<2Q", size + len(body), len(data)) \
            + hashlib.md5(data).digest() + bytes(4)
        body += data
    return head + index + body


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(pack({"res://project.godot": (PROJECT % sys.argv[2]).encode(),
                                        "res://main.tscn": SCENE.encode(), "res://main.gd": SCRIPT.encode()}))
