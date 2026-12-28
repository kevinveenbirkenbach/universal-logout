import os

from listener import bind_target

bind = bind_target(os.environ["LOGOUT_BIND_HOST"], os.environ["LOGOUT_PORT"])
worker_class = "gthread"
threads = 8
