from enum import Enum


class DefectClass(str, Enum):
    DENT = "dent"
    SCRATCH = "scratch"
    STONE_CHIP = "stone_chip"
    DOOR_DAMAGE = "door_damage"
    GLASS_CRACK = "glass_crack"
    HOLE = "hole"
    SCUFF_PAINT_TRANSFER = "scuff_paint_transfer"
    PAINT_CHIP = "paint_chip"
    DING = "ding"
    CLEARCOAT_PEEL = "clearcoat_peel"
    SILL_ROCKER_DAMAGE = "sill_rocker_damage"
    CREASE = "crease"
    FADING = "fading"
    HAIL_POCKMARKS = "hail_pockmarks"
    OXIDATION = "oxidation"
    REVERSE_CAMERA_CRACK = "reverse_camera_crack"


class ViewTag(str, Enum):
    FRONT_LEFT = "front_left"
    FRONT_RIGHT = "front_right"
    SIDE_LEFT = "side_left"
    SIDE_RIGHT = "side_right"
    REAR = "rear"


class Severity(str, Enum):
    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"


class Panel(str, Enum):
    DOOR_FRONT_LEFT = "door_front_left"
    DOOR_REAR_LEFT = "door_rear_left"
    FENDER_FRONT_LEFT = "fender_front_left"
    FENDER_FRONT_RIGHT = "fender_front_right"
    BUMPER_FRONT = "bumper_front"
    BUMPER_REAR = "bumper_rear"
    HOOD = "hood"
    TRUNK = "trunk"
    QUARTER_PANEL_LEFT = "quarter_panel_left"
    QUARTER_PANEL_RIGHT = "quarter_panel_right"
    DOOR_FRONT_RIGHT = "door_front_right"
    DOOR_REAR_RIGHT = "door_rear_right"
    ROCKER_LEFT = "rocker_left"
    ROCKER_RIGHT = "rocker_right"
    ROOF = "roof"
    GLASS_FRONT = "glass_front"
    GLASS_REAR = "glass_rear"
    GLASS_LEFT = "glass_left"
    GLASS_RIGHT = "glass_right"
    CAMERA_REAR = "camera_rear"


class StorageMode(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"