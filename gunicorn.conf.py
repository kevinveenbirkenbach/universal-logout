import os

from listener import bind_target

bind = bind_target(os.environ["LOGOUT_BIND_HOST"], os.environ["LOGOUT_PORT"])
limit_request_field_size = len("Cookie: \r\n") + 32 * 1024
