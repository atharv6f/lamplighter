FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
WORKDIR /app
# The archive is made in the image from a fixed seed, too large to keep in
# the repository. The script removes itself, so the threads it planted are
# not left for the agent to read.
COPY files/maker/make_mailbox.py /opt/maker/make_mailbox.py
RUN /opt/maker/make_mailbox.py
