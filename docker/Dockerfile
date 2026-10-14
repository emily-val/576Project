# PX4 SITL + Gazebo Harmonic (Ubuntu 24.04, Python 3.12), plus the attestation
# stack and our Python deps. Base pinned by digest (multi-arch: amd64 + arm64)
# so the Mac and the Linux experiment box run the same PX4 build.
FROM px4io/px4-sitl-gazebo:v1.18.0-rc1@sha256:aa4bbf35f0bd6bdb3269cc96e317c8e78b87f1fc769c734c0818094074e1cc0a

RUN apt-get update && apt-get install -y --no-install-recommends \
        swtpm swtpm-tools tpm2-tools libtss2-dev \
        python3-venv python3-dev build-essential pkg-config \
        iproute2 procps \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /workspace
# Bypass the image's entrypoint: it rewrites MAVLink to target the Docker
# Desktop host, but all our code runs inside the container's network namespace.
ENTRYPOINT []
CMD ["bash"]
