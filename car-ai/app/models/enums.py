from enum import Enum
from typing import List


class InspectionStatus(str, Enum):
    RECEIVED = "received"
    PROCESSING = "processing"
    COMPLETE = "complete"
    FAILED = "failed"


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


class Severity(str, Enum):
    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"
    NONE = "none"


class ViewTag(str, Enum):
    FRONT_LEFT = "front_left"
    FRONT_RIGHT = "front_right"
    SIDE_LEFT = "side_left"
    SIDE_RIGHT = "side_right"
    REAR = "rear"


class PanelLocation(str, Enum):
    FRONT_BUMPER = "front_bumper"
    REAR_BUMPER = "rear_bumper"
    HOOD = "hood"
    ROOF = "roof"
    TRUNK = "trunk"
    DOOR_FRONT_LEFT = "door_front_left"
    DOOR_FRONT_RIGHT = "door_front_right"
    DOOR_REAR_LEFT = "door_rear_left"
    DOOR_REAR_RIGHT = "door_rear_right"
    FENDER_FL = "fender_fl"
    FENDER_FR = "fender_fr"
    FENDER_RL = "fender_rl"
    FENDER_RR = "fender_rr"
    SILL_ROCKER = "sill_rocker"
    WINDSHIELD = "windshield"
    WINDOW_FL = "window_fl"
    WINDOW_FR = "window_fr"
    WINDOW_RL = "window_rl"
    WINDOW_RR = "window_rr"
    CAMERA_MODULE = "camera_module"
    OTHER = "other"


REQUIRED_VIEWS: List[str] = [view.value for view in ViewTag]
DEFECT_CLASSES: List[str] = [defect.value for defect in DefectClass]