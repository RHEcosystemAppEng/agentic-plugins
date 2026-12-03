# Minimal image for the skills-evaluation Konflux component.
#
# This repository does not ship a runtime application/service. This image
# exists solely to give Konflux something to build, scan, and push so that a
# Snapshot can be created on push/PR (Snapshots require a real pushed image).
# It is a point-in-time copy of the repository contents at the built commit.
FROM registry.access.redhat.com/ubi9/ubi-minimal:latest

LABEL description="Point-in-time snapshot of the agentic-plugins repository contents. No runtime application is included."

COPY . /repo
