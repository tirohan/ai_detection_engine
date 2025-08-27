import uuid
from typing import str as String


def generate_request_id() -> String:
    return str(uuid.uuid4())