# One image per iperf3 version, chosen by the base: see VERSIONS in scenarios.py.
ARG BASE=debian:trixie-slim
FROM ${BASE}
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        iperf3 iproute2 python3 iputils-ping \
    && rm -rf /var/lib/apt/lists/*
