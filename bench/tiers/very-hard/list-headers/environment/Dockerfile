FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
WORKDIR /app
COPY files/app/ /app/
# mailkit is made in the image from the standard library's email package,
# too large to keep a second copy of in the repository.
COPY files/maker/make_mailkit.py /opt/maker/make_mailkit.py
RUN /opt/maker/make_mailkit.py
